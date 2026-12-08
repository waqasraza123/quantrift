from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from app.core.errors import AppError
from app.modules.ai_research.schemas import Contract
from app.modules.paper_lab.accounting import WARNINGS, amount
from app.modules.paper_lab.models import (
    HistoricalValuation,
    HypotheticalDecision,
    PaperCandleReference,
    PaperDecisionReview,
    PaperSimulationRun,
    SimulatedTransaction,
    VirtualLedgerEntry,
    VirtualPortfolio,
)
from app.modules.paper_lab.schemas import Account, RunConfiguration, Valuation
from app.modules.paper_lab.service import PaperLabService


class PortfolioRead(Contract):
    id: UUID
    name: str
    starting_balance: Decimal
    currency: str
    archived: bool
    created_at: datetime
    simulated: bool = True


class RunRead(Contract):
    id: UUID
    portfolio_id: UUID
    previous_run_id: UUID | None
    status: str
    replay_at: datetime
    target_at: datetime | None
    prepared_count: int
    observation_count: int
    dataset_identity: str
    configuration: RunConfiguration
    account: Account
    valuation: Valuation | None
    performance: dict[str, object] | None
    error_code: str | None
    error_message: str | None
    series: list[dict[str, object]]
    completed_at: datetime | None
    warnings: tuple[str, ...] = WARNINGS
    simulated: bool = True


class DecisionRead(Contract):
    id: UUID
    run_id: UUID
    symbol_id: UUID
    ordinal: int
    decision_at: datetime
    eligible_at: datetime
    side: str
    quantity: Decimal
    reasoning: str
    status: str
    error_code: str | None
    snapshot_id: UUID | None
    assessment_id: UUID | None
    experiment_id: UUID | None
    paper_plan_id: UUID | None
    journal_entry_id: UUID
    correction_of: UUID | None
    evidence: dict[str, object]


class TransactionRead(Contract):
    id: UUID
    run_id: UUID
    decision_id: UUID
    accounting_at: datetime
    candle_id: UUID
    quantity: Decimal
    simulated_price: Decimal
    gross_value: Decimal
    fee: Decimal
    fixed_cost: Decimal
    price_adjustment: Decimal
    total_cost: Decimal
    cash_delta: Decimal
    realized: Decimal | None
    details: dict[str, object]
    simulated: bool = True


class LedgerRead(Contract):
    id: UUID
    transaction_id: UUID | None
    ordinal: int
    accounting_at: datetime
    kind: str
    cash_delta: Decimal
    quantity_delta: Decimal
    balance: Decimal


class ReviewRead(Contract):
    id: UUID
    decision_id: UUID
    available_at: datetime
    outcome_id: UUID | None
    later_snapshot_id: UUID | None
    journal_review_id: UUID
    result: dict[str, object]


def portfolio_read(row: VirtualPortfolio) -> PortfolioRead:
    return PortfolioRead(
        id=row.id,
        name=row.name,
        starting_balance=row.starting_balance,
        currency=row.currency,
        archived=row.archived_at is not None,
        created_at=row.created_at,
    )


def decision_read(row: HypotheticalDecision) -> DecisionRead:
    return DecisionRead(
        **{key: getattr(row, key) for key in DecisionRead.model_fields if key != "evidence"},
        evidence=row.evidence_json,
    )


def transaction_read(row: SimulatedTransaction) -> TransactionRead:
    return TransactionRead(
        **{
            key: getattr(row, key)
            for key in TransactionRead.model_fields
            if key not in {"details", "simulated"}
        },
        details=row.details_json,
    )


def review_read(row: PaperDecisionReview) -> ReviewRead:
    return ReviewRead(
        id=row.id,
        decision_id=row.decision_id,
        available_at=row.available_at,
        outcome_id=row.outcome_id,
        later_snapshot_id=row.later_snapshot_id,
        journal_review_id=row.journal_review_id,
        result=row.result_json,
    )


async def run_read(
    service: PaperLabService, row: PaperSimulationRun, *, include_curve: bool = True
) -> RunRead:
    config = RunConfiguration.model_validate(row.configuration_json)
    valuation = await service.session.scalar(
        select(HistoricalValuation)
        .where(
            HistoricalValuation.run_id == row.id,
            HistoricalValuation.workspace_id == service.workspace_id,
            HistoricalValuation.at <= row.replay_at,
            HistoricalValuation.complete.is_(True),
        )
        .order_by(HistoricalValuation.at.desc())
        .limit(1)
    )
    metrics = (
        dict(row.performance_json) if row.status == "completed" and row.performance_json else None
    )
    if metrics is not None and not include_curve:
        metrics["curve"] = []
        metrics["curveProjection"] = "not_loaded_in_history_list"
    return RunRead(
        id=row.id,
        portfolio_id=row.portfolio_id,
        previous_run_id=row.previous_run_id,
        status=row.status,
        replay_at=row.replay_at,
        target_at=row.target_at,
        prepared_count=row.prepared_count,
        observation_count=config.steps + 1,
        dataset_identity=row.dataset_hash,
        configuration=config,
        account=Account.model_validate(row.account_json),
        valuation=Valuation.model_validate(valuation.result_json) if valuation else None,
        performance=metrics,
        error_code=row.error_code,
        error_message=row.error_message,
        series=row.series_json,
        completed_at=row.completed_at,
    )


async def compare_runs(
    service: PaperLabService, run: PaperSimulationRun, baseline_id: UUID | None
) -> dict[str, object]:
    if run.status != "completed" or run.performance_json is None:
        raise AppError(
            409,
            "paper_comparison_incomplete",
            "Historical comparisons require completed simulations.",
        )
    result = run.performance_json
    config = RunConfiguration.model_validate(run.configuration_json)
    if baseline_id is None:
        return {
            "baseline": "unchanged_virtual_cash",
            "startingEquity": str(config.starting_balance),
            "baselineEndingEquity": str(config.starting_balance),
            "baselineNetReturnPercent": "0",
            "simulationNetReturnPercent": result.get("netReturnPercent"),
            "differencePercentagePoints": result.get("netReturnPercent"),
            "limitations": [
                "Cash assumes constant USDT-denominated virtual units without interest, depeg, inflation or counterparty effects."
            ],
        }
    baseline = await service.run(baseline_id)
    if (
        baseline.status != "completed"
        or baseline.performance_json is None
        or baseline.dataset_hash != run.dataset_hash
        or baseline.configuration_json != run.configuration_json
    ):
        raise AppError(
            409,
            "paper_incompatible_baseline",
            "Baselines must share exact starting funds, period, cadence, costs, sources, dataset references and accounting configuration.",
        )
    a, b = result.get("netReturnPercent"), baseline.performance_json.get("netReturnPercent")
    return {
        "baseline": str(baseline.id),
        "simulationNetReturnPercent": a,
        "baselineNetReturnPercent": b,
        "differencePercentagePoints": str(amount(Decimal(str(a)) - Decimal(str(b))))
        if a is not None and b is not None
        else None,
        "limitations": [
            "Descriptive comparison of user-defined hypothetical decisions; no ranking, strategy optimization or future-performance inference."
        ],
    }


async def export_page(
    service: PaperLabService, run: PaperSimulationRun, section: str, offset: int, limit: int
) -> dict[str, object]:
    if run.status != "completed":
        raise AppError(
            409, "paper_export_state", "Reproducible export requires a completed simulation."
        )
    models = {
        "dataset": PaperCandleReference,
        "decisions": HypotheticalDecision,
        "transactions": SimulatedTransaction,
        "ledger": VirtualLedgerEntry,
        "valuations": HistoricalValuation,
        "reviews": PaperDecisionReview,
    }
    model = models.get(section)
    if model is None:
        raise AppError(422, "paper_export_section", "Unsupported bounded export section.")
    rows = (
        await service.session.scalars(
            select(model)
            .where(model.run_id == run.id, model.workspace_id == service.workspace_id)
            .order_by(model.created_at, model.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    converters = {
        "decisions": decision_read,
        "transactions": transaction_read,
        "reviews": review_read,
    }
    items = [
        converters[section](row).model_dump(mode="json", by_alias=True)
        if section in converters
        else {column.name: getattr(row, column.name) for column in row.__table__.columns}
        for row in rows
    ]
    return {
        "contract": "paper_simulation_export_v1",
        "simulationId": str(run.id),
        "datasetIdentity": run.dataset_hash,
        "configuration": run.configuration_json,
        "performance": run.performance_json,
        "section": section,
        "items": items,
        "nextOffset": offset + limit if len(rows) == limit else None,
        "warnings": list(WARNINGS),
    }
