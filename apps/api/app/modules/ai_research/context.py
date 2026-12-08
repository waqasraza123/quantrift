from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.validation import models
from app.modules.candles.timeframes import (
    Timeframe,
    timeframe_duration,
    timestamp_aligns_with_timeframe,
)
from app.modules.ai_research.artifacts import artifact_object, artifact_rows
from app.modules.ai_research.schemas import (
    AssessmentRequest,
    EvidenceRecord,
    ContextSelection,
    EvidenceArtifactType,
    HistoricalEvidenceStatus,
    HistoricalFinding,
    ResearchContext,
    ResearchMode,
)
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.features import (
    cohort_matches,
    dimension_values,
    snapshot_features,
)
from app.modules.backtest_experiments.research.schemas import (
    FEATURES_VERSION,
    STATISTICS_VERSION,
    ResearchCaseSearch,
    ResearchExperimentCreate,
)
from app.modules.backtest_experiments.research.session_rules import timezone_fingerprints
from app.modules.historical_cases.research import research_cases
from app.modules.data_sources.models import DataSource
from app.modules.market_research.models import MarketResearchOutcome, MarketResearchSnapshot
from app.modules.market_research.schemas import CandleReference, ResearchSnapshot
from app.modules.symbols.models import Symbol

LIMITATIONS = (
    "Historical research only; interpretations are explanatory possibilities, not forecasts or instructions.",
    "OHLCV cannot establish hidden liquidity, participant identity, intent, or causation.",
    "Historical frequencies are not calibrated future probabilities. Selection bias and serial dependence remain possible.",
    "Wilson intervals are nominal independence-based estimates. Suppressed bounds remain unavailable. Bootstrap inference is not implemented.",
)


def bounded_snapshot_context(
    row: MarketResearchSnapshot,
    snapshot: ResearchSnapshot,
    request: AssessmentRequest,
    exchange: str,
    market_type: str,
    max_bytes: int,
    selection: ContextSelection = ContextSelection(),
) -> ResearchContext:
    cutoff = request.evidence_cutoff or snapshot.observation_at
    cutoff = cutoff.astimezone(UTC)
    if request.mode == ResearchMode.AS_OF and cutoff != snapshot.observation_at:
        raise AppError(
            422,
            "invalid_evidence_cutoff",
            "As-of cutoff must equal the snapshot observation timestamp.",
        )
    if cutoff < snapshot.observation_at or cutoff > utc_now():
        raise AppError(
            422,
            "invalid_evidence_cutoff",
            "Evidence cutoff must follow the observation and cannot be in the future.",
        )
    if (snapshot.workspace_id, snapshot.symbol_id, snapshot.source_id, snapshot.observation_at) != (
        row.workspace_id,
        row.symbol_id,
        row.source_id,
        row.observation_at,
    ):
        raise AppError(
            409,
            "invalid_research_snapshot",
            "Stored snapshot scope does not match its immutable record.",
        )

    for item in models(snapshot):
        for field in (
            "available_at",
            "confirmed_at",
            "first_observable_at",
            "invalidated_at",
            "occurred_at",
            "timestamp",
            "expires_at",
        ):
            stamp = getattr(item, field, None)
            if isinstance(stamp, datetime) and (
                stamp.utcoffset() is None
                or (field != "expires_at" and stamp > snapshot.observation_at)
            ):
                raise AppError(
                    409,
                    "future_snapshot_evidence",
                    "Snapshot contains a future or timezone-naive measurement, pivot or candle reference.",
                )
        if isinstance(item, CandleReference):
            timeframe = Timeframe(item.timeframe)
            if (
                not timestamp_aligns_with_timeframe(item.timestamp, timeframe)
                or item.available_at != item.timestamp + timeframe_duration(timeframe)
                or item.available_at > snapshot.observation_at
            ):
                raise AppError(
                    409,
                    "future_snapshot_evidence",
                    "Referenced candles must be finalized at their actual native timeframe boundary before the observation.",
                )

    records: list[EvidenceRecord] = []
    omitted = False

    def add(
        identifier: str,
        path: str,
        label: str,
        payload: dict[str, object],
        available_at: datetime,
        kind: EvidenceArtifactType = "snapshot",
    ) -> None:
        if available_at > snapshot.observation_at:
            raise AppError(
                409,
                "future_snapshot_evidence",
                "Snapshot contains evidence unavailable at its observation timestamp.",
            )
        records.append(
            EvidenceRecord(
                id=identifier,
                artifact_type=kind,
                artifact_id=row.id,
                path=path,
                workspace_id=row.workspace_id,
                symbol_id=row.symbol_id,
                source_id=row.source_id,
                available_at=available_at,
                phase="contemporaneous",
                label=label,
                payload=payload,
            )
        )

    for frame_name in ("higher", "lower"):
        frame = getattr(snapshot, frame_name)
        duration = timeframe_duration(Timeframe(frame.timeframe))
        for stamp in (frame.quality.last_closed_candle, frame.quality.expected_last_closed_candle):
            if stamp is not None and (
                stamp.utcoffset() is None or stamp + duration > snapshot.observation_at
            ):
                raise AppError(
                    409,
                    "future_snapshot_evidence",
                    "Frame quality includes an unavailable native candle boundary.",
                )
        payload = frame.model_dump(
            mode="json", exclude={"structure", "patterns", "evidence", "hypotheses"}
        )
        swings = [
            s
            for s in frame.structure.swings
            if s.status == "confirmed"
            and s.confirmed_at is not None
            and s.confirmed_at <= snapshot.observation_at
        ]
        omitted |= len(swings) > selection.max_swings_per_frame
        payload["hypotheses"] = [
            item.model_dump(mode="json")
            for item in frame.hypotheses[: selection.max_hypotheses_per_frame]
        ]
        payload["structure"] = frame.structure.model_dump(mode="json", exclude={"swings"}) | {
            "swings": [s.model_dump(mode="json") for s in swings[-selection.max_swings_per_frame :]]
        }
        for swing in swings:
            if swing.candle.available_at > snapshot.observation_at or (
                swing.confirmation_candle is not None
                and swing.confirmation_candle.available_at > snapshot.observation_at
            ):
                raise AppError(
                    409,
                    "future_snapshot_evidence",
                    "Swing confirmation is beyond the observation cutoff.",
                )
        for measurement in (frame.rsi, frame.macd, frame.ppo, frame.volume, frame.deviations):
            if (
                measurement.timestamp is not None
                and measurement.timestamp + duration > snapshot.observation_at
            ):
                raise AppError(
                    409, "future_snapshot_evidence", "Measurement is beyond the observation cutoff."
                )
        add(
            f"snapshot:{row.id}:{frame_name}",
            f"{frame_name}",
            f"{frame_name} timeframe calculated observations",
            payload,
            snapshot.observation_at,
        )
        patterns = [
            p
            for p in frame.patterns
            if p.first_observable_at <= snapshot.observation_at
            and (p.confirmed_at is None or p.confirmed_at <= snapshot.observation_at)
            and (p.invalidated_at is None or p.invalidated_at <= snapshot.observation_at)
        ]
        omitted |= (
            len(patterns) > selection.max_patterns_per_frame
            or len(frame.evidence) > selection.max_facts_per_frame
        )
        for pattern in patterns[-selection.max_patterns_per_frame :]:
            add(
                f"pattern:{row.id}:{pattern.id}",
                f"{frame_name}.patterns.{pattern.id}",
                pattern.kind,
                pattern.model_dump(mode="json"),
                pattern.first_observable_at,
                "pattern",
            )
        contradictions = [fact for fact in frame.evidence if fact.kind == "contradiction"]
        if len(contradictions) > selection.max_facts_per_frame:
            raise AppError(
                422,
                "research_contradiction_limit",
                "Context selection cannot omit the retained contradictory facts; increase the bounded fact allowance.",
            )
        ordinary = [fact for fact in frame.evidence if fact.kind != "contradiction"]
        remaining = selection.max_facts_per_frame - len(contradictions)
        selected_facts = [*contradictions, *(ordinary[-remaining:] if remaining else [])]
        for fact in selected_facts:
            omitted = omitted or len(fact.references) > selection.max_candle_references_per_fact
            if any(ref.available_at > snapshot.observation_at for ref in fact.references):
                raise AppError(
                    409,
                    "future_snapshot_evidence",
                    "Evidence candle closes after the observation cutoff.",
                )
            add(
                f"evidence:{row.id}:{fact.id}",
                f"{frame_name}.evidence.{fact.id}",
                fact.name,
                fact.model_dump(mode="json", exclude={"references"})
                | {
                    "references": [
                        reference.model_dump(mode="json")
                        for reference in fact.references[
                            -selection.max_candle_references_per_fact :
                        ]
                    ],
                    "reference_count": len(fact.references),
                    "reference_indices": list(
                        range(
                            max(0, len(fact.references) - selection.max_candle_references_per_fact),
                            len(fact.references),
                        )
                    ),
                },
                fact.available_at,
                "snapshot_evidence",
            )
    context = ResearchContext(
        workspace_id=row.workspace_id,
        snapshot_id=row.id,
        symbol_id=row.symbol_id,
        source_id=row.source_id,
        symbol=snapshot.symbol,
        exchange=exchange,
        market_type=market_type,
        observation_at=snapshot.observation_at,
        evidence_cutoff=cutoff,
        mode=request.mode,
        higher_timeframe=snapshot.higher_timeframe,
        lower_timeframe=snapshot.lower_timeframe,
        quality={"higher": snapshot.higher.quality.status, "lower": snapshot.lower.quality.status},
        snapshot_engine_version=snapshot.engine_version,
        snapshot_configuration_version=snapshot.configuration_version,
        evidence=tuple({item.id: item for item in records}.values()),
        historical_findings=(),
        limitations=LIMITATIONS
        + snapshot.warnings
        + (
            (
                "Context includes only the latest bounded swings, patterns and evidence; omitted observations remain in the original snapshot.",
            )
            if omitted
            else ()
        ),
    )
    ensure_context_size(context, max_bytes)
    return context


def ensure_context_size(context: ResearchContext, max_bytes: int) -> None:
    if len(context.model_dump_json().encode("utf-8")) > max_bytes:
        raise AppError(
            422,
            "research_context_too_large",
            "Selected evidence exceeds the configured bounded context size; select fewer experiments.",
        )


def research_eligibility(
    run: BacktestExperimentRun, snapshot: ResearchSnapshot, context: ResearchContext
) -> tuple[HistoricalEvidenceStatus, ResearchExperimentCreate | None]:
    if (
        run.workspace_id != context.workspace_id
        or run.status not in {"completed", "completed_with_warnings"}
        or run.research_identity is None
    ):
        return "INCOMPATIBLE_RESEARCH", None
    try:
        request = ResearchExperimentCreate.model_validate(run.filters_json["request"])
        if (
            run.filters_json.get("statisticsVersion") != STATISTICS_VERSION
            or run.filters_json.get("featureVersion") != FEATURES_VERSION
            or run.filters_json.get("outcomeVersion") != request.outcome_definition.identity
            or run.filters_json.get("timezoneRuleFingerprints")
            != timezone_fingerprints(tuple(item.timezone for item in request.sessions))
        ):
            return "INCOMPATIBLE_RESEARCH", None
        series = artifact_rows(run.filters_json["series"])
        matching = [
            item
            for item in series
            if item["symbolId"] == str(snapshot.symbol_id)
            and item["sourceId"] == str(snapshot.source_id)
            and item["exchange"] == context.exchange
            and item["marketType"] == context.market_type
        ]
        if (
            not matching
            or request.research_configuration != snapshot.configuration
            or run.filters_json["engineVersion"] != snapshot.engine_version
        ):
            return "INCOMPATIBLE_RESEARCH", None
        if len(series) != 1 and "symbol" not in request.cohort_dimensions:
            return "INCOMPATIBLE_RESEARCH", None
        features = snapshot_features(snapshot, matching[0], request)
        regime_match = all(
            dimension in request.cohort_dimensions
            or any(
                rule.dimension == dimension and set(rule.values) == {str(features[dimension])}
                for rule in request.cohort_filters
            )
            for dimension in ("trend", "volatility")
        )
        if not regime_match or not cohort_matches(features, request):
            return "INCOMPATIBLE_RESEARCH", None
        state = run.research_state_json or {}
        completed_at = datetime.fromisoformat(str(state["completedAt"]).replace("Z", "+00:00"))
        if (
            completed_at > context.evidence_cutoff
            or request.data_cutoff_at > context.evidence_cutoff
        ):
            return "TEMPORALLY_UNAVAILABLE", None
    except (KeyError, TypeError, ValueError, AppError):
        return "INCOMPATIBLE_RESEARCH", None
    return "AVAILABLE", request


class ResearchContextBuilder:
    def __init__(self, session: AsyncSession, max_bytes: int, settings: Settings) -> None:
        self.session, self.max_bytes, self.settings = session, max_bytes, settings
        self.selection = ContextSelection.model_validate_json(
            settings.ai_research_context_selection_json
        )

    async def build(self, request: AssessmentRequest) -> ResearchContext:
        row = await self.session.scalar(
            select(MarketResearchSnapshot).where(
                MarketResearchSnapshot.id == request.snapshot_id,
                MarketResearchSnapshot.workspace_id == request.workspace_id,
            )
        )
        if row is None:
            raise AppError(
                404,
                "research_snapshot_not_found",
                "Research snapshot was not found in this workspace.",
            )
        source = await self.session.scalar(
            select(DataSource).where(
                DataSource.id == row.source_id, DataSource.workspace_id == request.workspace_id
            )
        )
        symbol = await self.session.get(Symbol, row.symbol_id)
        if source is None or symbol is None:
            raise AppError(
                409, "research_source_unavailable", "Snapshot source or symbol is unavailable."
            )
        try:
            snapshot = ResearchSnapshot.model_validate(row.snapshot_json)
            context = bounded_snapshot_context(
                row,
                snapshot,
                request,
                source.provider,
                symbol.market_type,
                self.max_bytes,
                self.selection,
            )
        except (ValueError, TypeError):
            raise AppError(
                409,
                "invalid_research_snapshot",
                "Stored research snapshot does not satisfy its versioned temporal and data contracts.",
            ) from None
        if len(request.experiment_ids) > self.selection.max_experiments:
            raise AppError(
                422,
                "research_experiment_limit",
                "Selected experiments exceed the configured context bound.",
            )
        if any(value != "READY" for value in context.quality.values()):
            context = context.model_copy(
                update={
                    "historical_findings": tuple(
                        HistoricalFinding(
                            experiment_id=identifier,
                            status="INSUFFICIENT_SAMPLE",
                            limitations=(
                                "Historical timeframe quality is incomplete; compatible research retrieval and AI execution are withheld.",
                            ),
                        )
                        for identifier in (request.experiment_ids or (None,))
                    )
                }
            )
            ensure_context_size(context, self.max_bytes)
            return context
        records: list[EvidenceRecord] = list(context.evidence)
        findings: list[HistoricalFinding] = []
        statement = select(BacktestExperimentRun).where(
            BacktestExperimentRun.workspace_id == request.workspace_id,
            BacktestExperimentRun.research_identity.is_not(None),
        )
        if request.experiment_ids:
            statement = statement.where(BacktestExperimentRun.id.in_(request.experiment_ids))
        else:
            statement = statement.where(
                BacktestExperimentRun.filters_json["series"].contains(
                    [{"symbolId": str(row.symbol_id), "sourceId": str(row.source_id)}]
                ),
                BacktestExperimentRun.status.in_(["completed", "completed_with_warnings"]),
            )
        runs = (
            await self.session.scalars(
                statement.order_by(
                    BacktestExperimentRun.created_at.desc(), BacktestExperimentRun.id
                ).limit(self.selection.max_experiments)
            )
        ).all()
        found = {run.id for run in runs}
        for identifier in request.experiment_ids:
            if identifier not in found:
                findings.append(
                    HistoricalFinding(
                        experiment_id=identifier,
                        status="RESEARCH_NOT_FOUND",
                        limitations=("No accessible research experiment was found.",),
                    )
                )
        for run in runs:
            status, experiment_request = research_eligibility(run, snapshot, context)
            if status != "AVAILABLE" or experiment_request is None:
                findings.append(
                    HistoricalFinding(
                        experiment_id=run.id,
                        status=status,
                        limitations=(
                            "Historical population, configuration, completion time and full data cutoff must be compatible.",
                        ),
                    )
                )
                continue
            state = run.research_state_json or {}
            research_available_at = max(
                experiment_request.data_cutoff_at,
                datetime.fromisoformat(str(state["completedAt"]).replace("Z", "+00:00")),
            )
            result = artifact_object(state.get("results", {}))
            metadata = next(
                item
                for item in artifact_rows(run.filters_json["series"])
                if item["symbolId"] == str(snapshot.symbol_id)
                and item["sourceId"] == str(snapshot.source_id)
            )
            dimensions = dimension_values(
                snapshot_features(snapshot, metadata, experiment_request),
                experiment_request.cohort_dimensions,
            )
            all_cohorts = artifact_rows(result.get("cohorts", []))
            cohorts = [c for c in all_cohorts if c.get("dimensions") == dimensions]
            if not cohorts:
                findings.append(
                    HistoricalFinding(
                        experiment_id=run.id,
                        status="INSUFFICIENT_SAMPLE",
                        limitations=("No matching persisted cohort is available.",),
                    )
                )
                continue
            refs = []
            for index, cohort in enumerate(cohorts[: self.selection.max_horizons]):
                identifier = f"experiment:{run.id}:cohort:{index}"
                payload = {
                    "datasetIdentity": run.filters_json["datasetIdentity"],
                    "outcomeVersion": run.filters_json["outcomeVersion"],
                    "datasetCutoffAt": experiment_request.data_cutoff_at.isoformat(),
                    "researchCompletedAt": str(state["completedAt"]),
                    "cohort": cohort,
                    "baselineComparisons": [
                        b
                        for b in artifact_rows(result.get("baselineComparisons", []))
                        if b.get("dimensions") == dimensions
                        and b.get("horizonMinutes") == cohort.get("horizonMinutes")
                    ][: self.selection.max_baseline_strata],
                    "warnings": result.get("warnings", []),
                }
                records.append(
                    EvidenceRecord(
                        id=identifier,
                        artifact_type="experiment",
                        artifact_id=run.id,
                        path=f"results.cohorts.{all_cohorts.index(cohort)}",
                        workspace_id=row.workspace_id,
                        symbol_id=row.symbol_id,
                        source_id=row.source_id,
                        available_at=research_available_at,
                        phase="contemporaneous"
                        if research_available_at <= snapshot.observation_at
                        else "subsequent",
                        label="Persisted historical cohort, baseline and chronological comparisons",
                        payload=payload,
                    )
                )
                refs.append(identifier)
            cases: dict[str, object] = {"cases": []}
            if self.selection.max_cases_per_experiment:
                cases = await research_cases(
                    self.session,
                    self.settings,
                    row.workspace_id,
                    run,
                    ResearchCaseSearch(
                        snapshot_id=row.id, limit=self.selection.max_cases_per_experiment
                    ),
                )
            for case in artifact_rows(cases.get("cases", [])):
                case_at = datetime.fromisoformat(str(case["observationAt"]).replace("Z", "+00:00"))
                payload = {
                    key: case[key]
                    for key in (
                        "observationId",
                        "snapshotId",
                        "symbol",
                        "observationAt",
                        "patterns",
                        "features",
                        "similarity",
                        "matchedReasons",
                        "differingReasons",
                        "quality",
                    )
                }
                payload["limitations"] = cases.get("warnings", [])
                payload["similarityVersion"] = cases["similarityVersion"]
                payload["candidateLimit"] = cases["candidateLimit"]
                payload["candidateCount"] = cases["candidateCount"]
                records.append(
                    EvidenceRecord(
                        id=f"case:{run.id}:{case['observationId']}",
                        artifact_type="historical_case",
                        artifact_id=UUID(str(case["observationId"])),
                        path="features_json",
                        workspace_id=row.workspace_id,
                        symbol_id=row.symbol_id,
                        source_id=row.source_id,
                        available_at=max(case_at, research_available_at),
                        phase="contemporaneous"
                        if max(case_at, research_available_at) <= snapshot.observation_at
                        else "subsequent",
                        label="Prior feature-comparable historical case, without subsequent outcomes",
                        payload=payload,
                    )
                )
            findings.append(
                HistoricalFinding(
                    experiment_id=run.id,
                    status="AVAILABLE"
                    if any(c.get("evidenceStatus") == "DESCRIPTIVE_SAMPLE" for c in cohorts)
                    else "INSUFFICIENT_SAMPLE",
                    evidence_ids=tuple(refs),
                    limitations=LIMITATIONS[2:]
                    + (
                        ("Only a bounded subset of matching horizons is included.",)
                        if len(cohorts) > self.selection.max_horizons
                        else ()
                    ),
                )
            )
        if not findings:
            findings.append(
                HistoricalFinding(
                    experiment_id=None,
                    status="RESEARCH_NOT_FOUND",
                    limitations=(
                        "No compatible completed historical experiment was selected or discovered. No experiment is started automatically.",
                    ),
                )
            )
        if request.mode == ResearchMode.RETROSPECTIVE:
            outcomes = (
                await self.session.scalars(
                    select(MarketResearchOutcome)
                    .where(
                        MarketResearchOutcome.workspace_id == request.workspace_id,
                        MarketResearchOutcome.snapshot_id == row.id,
                        MarketResearchOutcome.evaluated_at <= context.evidence_cutoff,
                    )
                    .order_by(MarketResearchOutcome.horizon_candles, MarketResearchOutcome.id)
                    .limit(self.selection.max_horizons)
                )
            ).all()
            for outcome in outcomes:
                records.append(
                    EvidenceRecord(
                        id=f"outcome:{outcome.id}",
                        artifact_type="outcome",
                        artifact_id=outcome.id,
                        path="result_json",
                        workspace_id=row.workspace_id,
                        symbol_id=row.symbol_id,
                        source_id=row.source_id,
                        available_at=outcome.evaluated_at,
                        phase="subsequent",
                        label="Separately recorded subsequent historical outcome",
                        payload={
                            "evaluationVersion": outcome.evaluation_version,
                            "horizonCandles": outcome.horizon_candles,
                            "result": outcome.result_json,
                        },
                    )
                )
        context = context.model_copy(
            update={"evidence": tuple(records), "historical_findings": tuple(findings)}
        )
        ensure_context_size(context, self.max_bytes)
        return context
