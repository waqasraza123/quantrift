from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.market_research.routes import workspace_access
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.paper_lab.data import window
from app.modules.paper_lab.models import (
    HistoricalValuation,
    HypotheticalDecision,
    PaperDecisionReview,
    PaperSimulationRun,
    SimulatedTransaction,
    VirtualLedgerEntry,
    VirtualPortfolio,
)
from app.modules.paper_lab.reading import (
    DecisionRead,
    LedgerRead,
    PortfolioRead,
    ReviewRead,
    RunRead,
    TransactionRead,
    compare_runs,
    decision_read,
    export_page,
    portfolio_read,
    review_read,
    run_read,
    transaction_read,
)
from app.modules.paper_lab.research import record_decision, review_decision
from app.modules.paper_lab.schemas import (
    Command,
    DecisionCreate,
    PortfolioCreate,
    ReviewCreate,
    RunConfiguration,
    RunCreate,
    Valuation,
)
from app.modules.paper_lab.service import PaperLabService
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(
    prefix="/paper-lab",
    tags=["historical-paper-lab"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]
Write = Depends(require_permission(Permission.PAPER_LAB_WRITE))
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]


def manager(
    request: Request, session: AsyncSession, identity: IdentityContext, workspace_id: UUID
) -> PaperLabService:
    workspace_access(identity, workspace_id)
    if identity.user is None:
        raise AppError(
            401,
            "paper_owner_required",
            "Sign in with a workspace user to access virtual portfolios.",
        )
    return PaperLabService(session, request.app.state.settings, workspace_id, identity.user.id)


@router.get("/availability")
async def availability(request: Request, identity: Identity) -> dict[str, object]:
    return {
        "enabled": request.app.state.settings.paper_lab_enabled and identity.user is not None,
        "canWrite": identity.has_permission(Permission.PAPER_LAB_WRITE),
        "simulated": True,
        "fillConvention": "next_finalized_close",
        "maximumObservations": request.app.state.settings.paper_lab_max_observations,
    }


@router.post("/portfolios", response_model=PortfolioRead, status_code=201, dependencies=[Write])
async def create_portfolio(
    payload: PortfolioCreate,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> PortfolioRead:
    row = await manager(request, session, identity, workspace_id).create_portfolio(payload)
    await session.commit()
    return portfolio_read(row)


@router.get("/portfolios", response_model=list[PortfolioRead])
async def portfolios(
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[PortfolioRead]:
    service = manager(request, session, identity, workspace_id)
    await service.authorize()
    rows = (
        await session.scalars(
            select(VirtualPortfolio)
            .where(
                VirtualPortfolio.workspace_id == workspace_id,
                VirtualPortfolio.user_id == service.user_id,
            )
            .order_by(VirtualPortfolio.created_at.desc(), VirtualPortfolio.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [portfolio_read(row) for row in rows]


@router.get("/portfolios/{portfolio_id}", response_model=PortfolioRead)
async def portfolio(
    portfolio_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> PortfolioRead:
    return portfolio_read(
        await manager(request, session, identity, workspace_id).portfolio(portfolio_id)
    )


@router.post(
    "/portfolios/{portfolio_id}/archive", response_model=PortfolioRead, dependencies=[Write]
)
async def archive(
    portfolio_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> PortfolioRead:
    service = manager(request, session, identity, workspace_id)
    await service.lock()
    row = await service.portfolio(portfolio_id)
    active = await session.scalar(
        select(PaperSimulationRun.id)
        .where(
            PaperSimulationRun.portfolio_id == row.id,
            PaperSimulationRun.status.in_(["preparing", "running"]),
        )
        .limit(1)
    )
    if active:
        raise AppError(
            409,
            "paper_archive_busy",
            "Pause or cancel active historical jobs before archiving this virtual portfolio.",
        )
    row.archived_at = row.archived_at or utc_now()
    await session.commit()
    return portfolio_read(row)


@router.post(
    "/portfolios/{portfolio_id}/runs", response_model=RunRead, status_code=202, dependencies=[Write]
)
async def create_run(
    portfolio_id: UUID,
    workspace_id: UUID,
    payload: RunCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> RunRead:
    service = manager(request, session, identity, workspace_id)
    row = await service.create_run(portfolio_id, payload)
    await session.commit()
    return await run_read(service, row)


@router.get("/portfolios/{portfolio_id}/runs", response_model=list[RunRead])
async def runs(
    portfolio_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 20,
    offset: Offset = 0,
) -> list[RunRead]:
    service = manager(request, session, identity, workspace_id)
    await service.portfolio(portfolio_id)
    rows = (
        await session.scalars(
            select(PaperSimulationRun)
            .where(
                PaperSimulationRun.portfolio_id == portfolio_id,
                PaperSimulationRun.workspace_id == workspace_id,
            )
            .order_by(PaperSimulationRun.created_at.desc(), PaperSimulationRun.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [await run_read(service, row, include_curve=False) for row in rows]


@router.get("/runs/{run_id}", response_model=RunRead)
async def run(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> RunRead:
    service = manager(request, session, identity, workspace_id)
    return await run_read(service, await service.run(run_id))


@router.post("/runs/{run_id}/commands", status_code=202, dependencies=[Write])
async def command(
    run_id: UUID,
    workspace_id: UUID,
    payload: Command,
    request: Request,
    session: Session,
    identity: Identity,
) -> dict[str, object]:
    row = await manager(request, session, identity, workspace_id).command(run_id, payload)
    await session.commit()
    return row.result_json


@router.post(
    "/runs/{run_id}/decisions", response_model=DecisionRead, status_code=201, dependencies=[Write]
)
async def decide(
    run_id: UUID,
    workspace_id: UUID,
    payload: DecisionCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> DecisionRead:
    row = await record_decision(manager(request, session, identity, workspace_id), run_id, payload)
    await session.commit()
    return decision_read(row)


@router.get("/runs/{run_id}/decisions", response_model=list[DecisionRead])
async def decisions(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[DecisionRead]:
    row = await manager(request, session, identity, workspace_id).run(run_id)
    rows = (
        await session.scalars(
            select(HypotheticalDecision)
            .where(
                HypotheticalDecision.run_id == row.id,
                HypotheticalDecision.workspace_id == workspace_id,
                HypotheticalDecision.decision_at <= row.replay_at,
            )
            .order_by(HypotheticalDecision.ordinal)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [decision_read(item) for item in rows]


@router.get("/runs/{run_id}/transactions", response_model=list[TransactionRead])
async def transactions(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[TransactionRead]:
    row = await manager(request, session, identity, workspace_id).run(run_id)
    rows = (
        await session.scalars(
            select(SimulatedTransaction)
            .where(
                SimulatedTransaction.run_id == row.id,
                SimulatedTransaction.workspace_id == workspace_id,
                SimulatedTransaction.accounting_at <= row.replay_at,
            )
            .order_by(SimulatedTransaction.accounting_at, SimulatedTransaction.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [transaction_read(item) for item in rows]


@router.get("/runs/{run_id}/ledger", response_model=list[LedgerRead])
async def ledger(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[LedgerRead]:
    row = await manager(request, session, identity, workspace_id).run(run_id)
    rows = (
        await session.scalars(
            select(VirtualLedgerEntry)
            .where(
                VirtualLedgerEntry.run_id == row.id,
                VirtualLedgerEntry.workspace_id == workspace_id,
                VirtualLedgerEntry.accounting_at <= row.replay_at,
            )
            .order_by(VirtualLedgerEntry.ordinal)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [
        LedgerRead(**{key: getattr(item, key) for key in LedgerRead.model_fields}) for item in rows
    ]


@router.get("/runs/{run_id}/valuations", response_model=list[Valuation])
async def valuations(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 100,
    offset: Offset = 0,
) -> list[Valuation]:
    row = await manager(request, session, identity, workspace_id).run(run_id)
    rows = (
        await session.scalars(
            select(HistoricalValuation)
            .where(
                HistoricalValuation.run_id == row.id,
                HistoricalValuation.workspace_id == workspace_id,
                HistoricalValuation.at <= row.replay_at,
            )
            .order_by(HistoricalValuation.at, HistoricalValuation.complete)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [Valuation.model_validate(item.result_json) for item in rows]


@router.get("/runs/{run_id}/context")
async def context(
    run_id: UUID,
    symbol_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> dict[str, object]:
    service = manager(request, session, identity, workspace_id)
    row = await service.run(run_id)
    config = RunConfiguration.model_validate(row.configuration_json)
    series = next((item for item in config.series if item.symbol_id == symbol_id), None)
    if series is None or row.prepared_count != config.steps + 1:
        raise AppError(
            409,
            "paper_context_missing",
            "Select a prepared historical simulation and configured symbol.",
        )
    duration = timeframe_duration(config.timeframe)
    first = max(config.start_at - duration, row.replay_at - duration * 100)
    indexed = await window(session, row, config, first, row.replay_at - duration, pinned=True)
    candles = [
        {
            "id": str(candle.id),
            "timestamp": candle.timestamp.isoformat(),
            "availableAt": (candle.timestamp + duration).isoformat(),
            "open": str(candle.open),
            "high": str(candle.high),
            "low": str(candle.low),
            "close": str(candle.close),
            "volume": str(candle.volume) if candle.volume is not None else None,
            "isFinal": True,
        }
        for (symbol, _), candle in sorted(indexed.items(), key=lambda item: item[0][1])
        if symbol == symbol_id
    ]
    snapshots = (
        await session.scalars(
            select(MarketResearchSnapshot)
            .where(
                MarketResearchSnapshot.workspace_id == workspace_id,
                MarketResearchSnapshot.symbol_id == symbol_id,
                MarketResearchSnapshot.source_id == series.source_id,
                MarketResearchSnapshot.observation_at == row.replay_at,
            )
            .order_by(MarketResearchSnapshot.id)
            .limit(5)
        )
    ).all()
    return {
        "clock": row.replay_at.isoformat(),
        "candles": candles,
        "snapshotIds": [str(item.id) for item in snapshots],
        "sourceId": str(series.source_id),
        "simulated": True,
    }


@router.get("/runs/{run_id}/snapshot/{snapshot_id}")
async def snapshot(
    run_id: UUID,
    snapshot_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> ResearchSnapshot:
    service = manager(request, session, identity, workspace_id)
    row = await service.run(run_id)
    config = RunConfiguration.model_validate(row.configuration_json)
    from app.modules.research_copilot.context import SnapshotContextLoader

    _, item, _ = await SnapshotContextLoader(session, service.settings, workspace_id).load(
        snapshot_id, "as_of", row.replay_at
    )
    if not any(
        series.symbol_id == item.symbol_id and series.source_id == item.source_id
        for series in config.series
    ):
        raise AppError(
            404,
            "paper_snapshot_scope",
            "Historical snapshot does not belong to this simulation dataset.",
        )
    return item


@router.get("/runs/{run_id}/performance")
async def performance_summary(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> dict[str, object]:
    row = await manager(request, session, identity, workspace_id).run(run_id)
    if row.status != "completed" or row.performance_json is None:
        raise AppError(
            409,
            "paper_performance_incomplete",
            "Only completed historical simulation results are finalized performance.",
        )
    return row.performance_json


@router.get("/runs/{run_id}/comparison")
async def comparison(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    baseline_id: UUID | None = None,
) -> dict[str, object]:
    service = manager(request, session, identity, workspace_id)
    return await compare_runs(service, await service.run(run_id), baseline_id)


@router.post(
    "/runs/{run_id}/decisions/{decision_id}/reviews",
    response_model=ReviewRead,
    status_code=201,
    dependencies=[Write],
)
async def review(
    run_id: UUID,
    decision_id: UUID,
    workspace_id: UUID,
    payload: ReviewCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> ReviewRead:
    row = await review_decision(
        manager(request, session, identity, workspace_id), run_id, decision_id, payload
    )
    await session.commit()
    return review_read(row)


@router.get("/runs/{run_id}/reviews", response_model=list[ReviewRead])
async def reviews(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[ReviewRead]:
    service = manager(request, session, identity, workspace_id)
    row = await service.run(run_id)
    if row.status != "completed":
        raise AppError(
            409,
            "paper_review_incomplete",
            "Review is separate hindsight content for completed simulations.",
        )
    rows = (
        await session.scalars(
            select(PaperDecisionReview)
            .where(
                PaperDecisionReview.run_id == row.id,
                PaperDecisionReview.workspace_id == workspace_id,
            )
            .order_by(PaperDecisionReview.created_at, PaperDecisionReview.id)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [review_read(item) for item in rows]


@router.get("/runs/{run_id}/export")
async def export(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    section: Literal[
        "dataset", "decisions", "transactions", "ledger", "valuations", "reviews"
    ] = "decisions",
    limit: Limit = 100,
    offset: Offset = 0,
) -> JSONResponse:
    service = manager(request, session, identity, workspace_id)
    result = await export_page(
        service,
        await service.run(run_id),
        section,
        offset,
        min(limit, service.settings.paper_lab_export_page_size),
    )
    return JSONResponse(jsonable_encoder(result, custom_encoder={Decimal: str}))
