from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.context import research_eligibility
from app.modules.ai_research.models import ResearchAssessment
from app.modules.ai_research.schemas import ResearchContext
from app.modules.ai_research.service import fingerprint
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.models import MarketResearchOutcome
from app.modules.paper_lab.models import (
    HypotheticalDecision,
    PaperDecisionReview,
    SimulatedTransaction,
)
from app.modules.paper_lab.schemas import DecisionCreate, ReviewCreate, RunConfiguration
from app.modules.paper_lab.service import PaperLabService
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.privacy import safe_user_text
from app.modules.trade_agent.models import TradeAgentPlan
from app.modules.trading_journal.models import JournalEntry, JournalEntryReview
from app.modules.trading_journal.repository import TradingJournalRepository


async def record_decision(
    service: PaperLabService, run_id: UUID, payload: DecisionCreate
) -> HypotheticalDecision:
    await service.lock()
    run = await service.run(run_id, lock=True)
    identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
    previous = await service.session.scalar(
        select(HypotheticalDecision).where(
            HypotheticalDecision.run_id == run.id,
            HypotheticalDecision.request_id == payload.request_id,
        )
    )
    if previous:
        if previous.identity_key != identity:
            raise AppError(
                409, "paper_request_conflict", "Decision request identity was already used."
            )
        return previous
    service.enabled()
    if run.next_decision >= service.settings.paper_lab_max_decisions:
        raise AppError(
            429, "paper_decision_limit", "The bounded hypothetical decision allowance was reached."
        )
    if (await service.portfolio(run.portfolio_id)).archived_at is not None:
        raise AppError(409, "paper_archived", "Archived portfolios cannot record new decisions.")
    config = RunConfiguration.model_validate(run.configuration_json)
    series = next((item for item in config.series if item.symbol_id == payload.symbol_id), None)
    if (
        run.status != "paused"
        or run.prepared_count != config.steps + 1
        or payload.expected_clock != run.replay_at
        or run.replay_at >= config.end_at
        or series is None
    ):
        raise AppError(
            409,
            "paper_decision_clock",
            "Record a manual decision in a synchronized paused replay at its current historical clock.",
        )
    eligible = set()
    if payload.snapshot_id:
        _, snapshot, context = await SnapshotContextLoader(
            service.session, service.settings, service.workspace_id
        ).load(payload.snapshot_id, "as_of", run.replay_at)
        if (
            snapshot.observation_at != run.replay_at
            or snapshot.symbol_id != series.symbol_id
            or snapshot.source_id != series.source_id
            or snapshot.lower_timeframe != config.timeframe.value
            or any(value != "READY" for value in context.quality.values())
        ):
            raise AppError(
                409,
                "paper_research_context",
                "Decision research must be complete and match the exact current historical clock, symbol, source and lower timeframe.",
            )
        eligible.update(item.id for item in context.evidence)
        if payload.experiment_id:
            experiment = await service.session.scalar(
                select(BacktestExperimentRun).where(
                    BacktestExperimentRun.id == payload.experiment_id,
                    BacktestExperimentRun.workspace_id == service.workspace_id,
                )
            )
            if (
                experiment is None
                or experiment.status not in {"completed", "completed_with_warnings"}
                or research_eligibility(experiment, snapshot, context)[0] != "AVAILABLE"
            ):
                raise AppError(
                    409,
                    "paper_experiment_cutoff",
                    "Historical experiment is incompatible or unavailable at the decision cutoff.",
                )
        if payload.assessment_id:
            report = await service.session.scalar(
                select(ResearchAssessment).where(
                    ResearchAssessment.id == payload.assessment_id,
                    ResearchAssessment.workspace_id == service.workspace_id,
                    ResearchAssessment.snapshot_id == payload.snapshot_id,
                    ResearchAssessment.status == "completed",
                )
            )
            saved = ResearchContext.model_validate(report.context_json) if report else None
            if saved is None or saved.mode != "as_of" or saved.evidence_cutoff > run.replay_at:
                raise AppError(
                    409,
                    "paper_assessment_cutoff",
                    "Only a completed as-of assessment of the selected historical snapshot is eligible.",
                )
            eligible.update(
                item.id
                for item in saved.evidence
                if item.available_at <= run.replay_at and item.phase == "contemporaneous"
            )
    elif (
        payload.assessment_id
        or payload.experiment_id
        or payload.supporting_evidence
        or payload.contradictory_evidence
    ):
        raise AppError(
            422,
            "paper_snapshot_required",
            "Select the historical snapshot before linking research artifacts or evidence.",
        )
    if not set((*payload.supporting_evidence, *payload.contradictory_evidence)).issubset(eligible):
        raise AppError(
            422,
            "paper_evidence_scope",
            "Decision evidence must resolve to the selected eligible historical context.",
        )
    if payload.paper_plan_id:
        plan = await service.session.scalar(
            select(TradeAgentPlan).where(
                TradeAgentPlan.id == payload.paper_plan_id,
                TradeAgentPlan.workspace_id == service.workspace_id,
                TradeAgentPlan.symbol_id == payload.symbol_id,
            )
        )
        if plan is None or plan.created_at > run.replay_at:
            raise AppError(
                409,
                "paper_plan_cutoff",
                "The observational paper plan was unavailable at the selected historical time.",
            )
    if payload.journal_entry_id:
        linked = await service.session.get(JournalEntry, payload.journal_entry_id)
        if (
            linked is None
            or linked.workspace_id != service.workspace_id
            or linked.user_id != service.user_id
        ):
            raise AppError(
                404,
                "paper_journal_scope",
                "Existing journal reference is unavailable for this owner.",
            )
    if payload.correction_of:
        corrected = await service.session.scalar(
            select(HypotheticalDecision).where(
                HypotheticalDecision.id == payload.correction_of,
                HypotheticalDecision.run_id == run.id,
                HypotheticalDecision.workspace_id == service.workspace_id,
            )
        )
        if (
            corrected is None
            or corrected.status != "applied"
            or corrected.symbol_id != payload.symbol_id
            or corrected.quantity != payload.quantity
            or corrected.side == payload.side
        ):
            raise AppError(
                422,
                "paper_correction",
                "An explicit offset must reference an applied opposite decision of equal quantity in this simulation. Original accounting remains unchanged.",
            )
    identifier = uuid4()
    notes = safe_user_text(payload.reasoning, 4000)
    journal = await TradingJournalRepository(service.session).create_entry(
        JournalEntry(
            id=uuid4(),
            workspace_id=service.workspace_id,
            user_id=service.user_id,
            title="Historical simulated decision",
            status="saved",
            decision_type="paper_followed",
            user_notes=notes,
            tags_json=["paper_lab", "simulated"],
            metadata_json={
                "simulationId": str(run.id),
                "portfolioId": str(run.portfolio_id),
                "decisionId": str(identifier),
                "snapshotId": str(payload.snapshot_id) if payload.snapshot_id else None,
                "assessmentId": str(payload.assessment_id) if payload.assessment_id else None,
                "originalAt": run.replay_at.isoformat(),
                "simulated": True,
                "paperLab": True,
            },
        )
    )
    row = HypotheticalDecision(
        id=identifier,
        workspace_id=service.workspace_id,
        run_id=run.id,
        request_id=payload.request_id,
        identity_key=identity,
        ordinal=run.next_decision,
        symbol_id=payload.symbol_id,
        decision_at=run.replay_at,
        eligible_at=run.replay_at + timeframe_duration(config.timeframe),
        side=payload.side,
        quantity=payload.quantity,
        reasoning=notes,
        snapshot_id=payload.snapshot_id,
        assessment_id=payload.assessment_id,
        experiment_id=payload.experiment_id,
        paper_plan_id=payload.paper_plan_id,
        correction_of=payload.correction_of,
        journal_entry_id=journal.id,
        status="pending",
        evidence_json={
            "supporting": list(payload.supporting_evidence),
            "contradictory": list(payload.contradictory_evidence),
            "priorJournalEntryId": str(payload.journal_entry_id)
            if payload.journal_entry_id
            else None,
            "configurationHash": fingerprint(run.configuration_json),
        },
    )
    service.session.add(row)
    run.next_decision += 1
    await service.session.flush()
    return row


async def review_decision(
    service: PaperLabService, run_id: UUID, decision_id: UUID, payload: ReviewCreate
) -> PaperDecisionReview:
    await service.lock()
    run = await service.run(run_id, lock=True)
    decision = await service.session.scalar(
        select(HypotheticalDecision).where(
            HypotheticalDecision.id == decision_id,
            HypotheticalDecision.run_id == run.id,
            HypotheticalDecision.workspace_id == service.workspace_id,
        )
    )
    if (
        decision is None
        or run.status != "completed"
        or decision.status not in {"applied", "rejected"}
    ):
        raise AppError(
            409,
            "paper_review_state",
            "Retrospective review requires a completed simulation and a processed decision.",
        )
    identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
    previous = await service.session.scalar(
        select(PaperDecisionReview).where(
            PaperDecisionReview.run_id == run.id,
            PaperDecisionReview.request_id == payload.request_id,
        )
    )
    if previous:
        if previous.identity_key != identity or previous.decision_id != decision_id:
            raise AppError(
                409,
                "paper_request_conflict",
                "Review request identity was used for another reflection.",
            )
        return previous
    outcome = None
    if payload.outcome_id:
        outcome = await service.session.scalar(
            select(MarketResearchOutcome).where(
                MarketResearchOutcome.id == payload.outcome_id,
                MarketResearchOutcome.workspace_id == service.workspace_id,
                MarketResearchOutcome.snapshot_id == decision.snapshot_id,
            )
        )
        if outcome is None or outcome.evaluated_at > run.replay_at:
            raise AppError(
                409,
                "paper_outcome_cutoff",
                "The separate research outcome is unavailable by the completed replay boundary.",
            )
    later = None
    if payload.later_snapshot_id:
        _, later, _ = await SnapshotContextLoader(
            service.session, service.settings, service.workspace_id
        ).load(payload.later_snapshot_id, "as_of", run.replay_at)
        config = RunConfiguration.model_validate(run.configuration_json)
        source = next(
            item.source_id for item in config.series if item.symbol_id == decision.symbol_id
        )
        if (
            later.symbol_id != decision.symbol_id
            or later.source_id != source
            or later.observation_at <= decision.decision_at
        ):
            raise AppError(
                409,
                "paper_later_context",
                "Later structure must match the decision source/symbol and fall after the original decision.",
            )
    transaction = await service.session.scalar(
        select(SimulatedTransaction).where(SimulatedTransaction.decision_id == decision.id)
    )
    notes = safe_user_text(payload.reflection, 4000)
    lessons = [safe_user_text(item, 800) for item in payload.lessons]
    original = None
    if decision.snapshot_id:
        _, original, _ = await SnapshotContextLoader(
            service.session, service.settings, service.workspace_id
        ).load(decision.snapshot_id, "as_of", decision.decision_at)
    result = {
        "version": "paper_review_v1",
        "originalObservedFeatures": {
            name: {
                "structure": frame.structure.label,
                "trend": frame.trend,
                "momentum": frame.momentum_condition,
                "volume": frame.volume.model_dump(mode="json"),
                "deviations": frame.deviations.model_dump(mode="json"),
                "rsi": frame.rsi.model_dump(mode="json"),
                "macd": frame.macd.model_dump(mode="json"),
                "ppo": frame.ppo.model_dump(mode="json"),
                "hypotheses": [item.model_dump(mode="json") for item in frame.hypotheses],
                "warnings": list(original.warnings),
            }
            for name, frame in (("higher", original.higher), ("lower", original.lower))
        }
        if original
        else None,
        "recordedSubsequentOutcome": {
            "id": str(outcome.id),
            "version": outcome.evaluation_version,
            "measurements": outcome.result_json,
        }
        if outcome
        else None,
        "originalDecisionId": str(decision.id),
        "originalSnapshotId": str(decision.snapshot_id) if decision.snapshot_id else None,
        "originalReasoning": decision.reasoning,
        "originalContradictoryEvidence": decision.evidence_json.get("contradictory", []),
        "accountingTransactionId": str(transaction.id) if transaction else None,
        "realized": str(transaction.realized)
        if transaction and transaction.realized is not None
        else None,
        "observationStatus": payload.observation_status,
        "hypothesisStatus": payload.hypothesis_status,
        "classificationAuthority": "user_authored_reflection_not_deterministic_truth",
        "reflection": notes,
        "lessons": lessons,
        "laterPatternStatuses": {
            pattern.id: pattern.status
            for frame in (later.higher, later.lower)
            for pattern in frame.patterns
        }
        if later
        else {},
        "limitations": [
            "A favorable accounting result does not establish sound reasoning; a loss does not falsify the original observation.",
            "Hypothesis and factual review labels are user assertions, not inferred automatically from profitability.",
            "Missing subsequent evidence remains inconclusive; original notes and assessments are unchanged.",
        ],
    }
    journal = await TradingJournalRepository(service.session).create_review(
        JournalEntryReview(
            id=uuid4(),
            workspace_id=service.workspace_id,
            journal_entry_id=decision.journal_entry_id,
            reviewed_at=utc_now(),
            outcome_id=None,
            outcome_label=None,
            reflection_label="inconclusive",
            reflection_notes=notes,
            lessons_json=lessons,
            metadata_json={
                "simulationId": str(run.id),
                "decisionId": str(decision.id),
                "researchOutcomeId": str(payload.outcome_id) if payload.outcome_id else None,
                "reviewAuthority": "user",
                "simulated": True,
                "paperLab": True,
            },
        )
    )
    row = PaperDecisionReview(
        id=uuid4(),
        workspace_id=service.workspace_id,
        run_id=run.id,
        decision_id=decision.id,
        request_id=payload.request_id,
        identity_key=identity,
        available_at=utc_now(),
        outcome_id=payload.outcome_id,
        later_snapshot_id=payload.later_snapshot_id,
        result_json=result,
        journal_review_id=journal.id,
    )
    service.session.add(row)
    await service.session.flush()
    return row
