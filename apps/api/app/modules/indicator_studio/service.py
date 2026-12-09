import asyncio
import hashlib
import json
from uuid import UUID
from threading import Event

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.indicator_studio.contracts import (
    CalculationRequest,
    CalculationResponse,
    HistoricalZone,
)
from app.modules.indicator_studio.datasets import (
    HistoricalFrame,
    candle_fingerprint,
    instrument,
    load_frame,
    market_identity,
)
from app.modules.indicator_studio.engine import calculate_observation
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicators.native.cache import CalculationCache
from app.modules.indicators.native.evidence import (
    NativeDatasetEvidence,
    NativeIndicatorEvidence,
    NativeObservationEvidence,
    NativeReading,
)
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.schemas import (
    ResearchSnapshot,
    ResearchSnapshotCreate,
    ResearchSnapshotRead,
)
from app.modules.market_research.service import MarketResearchService
from app.modules.market_monitoring.quality import latest_closed


class StudioRuntime:
    def __init__(self, settings: Settings) -> None:
        self.cache = CalculationCache(
            settings.native_indicator_cache_entries,
            settings.native_indicator_cache_bytes,
            settings.native_indicator_cache_ttl_seconds,
        )
        self.semaphore = asyncio.Semaphore(settings.native_indicator_concurrency)


class IndicatorStudioService:
    def __init__(self, session: AsyncSession, settings: Settings, runtime: StudioRuntime) -> None:
        self.session, self.settings, self.runtime = session, settings, runtime
        self.simulation_fingerprints: dict[UUID, str] = {}

    def require_enabled(self) -> None:
        if not self.settings.native_indicator_studio_enabled:
            raise AppError(
                409,
                "native_indicator_studio_disabled",
                "Native historical Indicator Studio is disabled.",
            )

    async def calculate(
        self, payload: CalculationRequest, user_id: UUID | None = None
    ) -> CalculationResponse:
        self.require_enabled()
        if payload.observation_at > utc_now():
            raise AppError(
                422,
                "native_future_observation",
                "Select an observation at or before the current time.",
            )
        if payload.discovery_observation_id is not None:
            from app.modules.research_scanner.service import (
                ResearchScannerService,
                calculation_request,
            )
            from app.modules.research_scanner.calculation import verify_recorded_inputs

            if user_id is None:
                raise AppError(
                    403, "discovery_owner_required", "A signed-in research owner is required."
                )
            scanner = ResearchScannerService(
                self.session, self.settings, payload.workspace_id, user_id
            )
            scanner.require_enabled()
            observation = await scanner.get_observation(payload.discovery_observation_id)
            run = await scanner.get_run(observation.run_id)
            if (payload.source_id, payload.symbol_id, payload.observation_at) != (
                observation.source_id,
                observation.symbol_id,
                run.observation_at,
            ):
                raise AppError(
                    409,
                    "discovery_context_changed",
                    "Leave the selected scanner observation explicitly before changing its historical context.",
                )
            original = calculation_request(
                run, observation.source_id, observation.symbol_id, observation.timeframe
            )
            await verify_recorded_inputs(self.session, observation.evidence_json, original)
        if payload.research_snapshot_id is not None:
            from app.modules.market_research.models import MarketResearchSnapshot

            selected = await self.session.scalar(
                select(MarketResearchSnapshot).where(
                    MarketResearchSnapshot.id == payload.research_snapshot_id,
                    MarketResearchSnapshot.workspace_id == payload.workspace_id,
                    MarketResearchSnapshot.symbol_id == payload.symbol_id,
                    MarketResearchSnapshot.source_id == payload.source_id,
                    MarketResearchSnapshot.observation_at == payload.observation_at,
                )
            )
            if selected is None:
                raise AppError(
                    404,
                    "native_snapshot_scope",
                    "Selected historical research context is unavailable.",
                )
            native = ResearchSnapshot.model_validate(
                selected.snapshot_json
            ).native_indicator_evidence
            if native is not None:
                await verify_evidence_inputs(self.session, payload.workspace_id, native)
        configuration = REGISTRY.validate_configuration(payload.configuration)
        if (
            len(configuration.indicators) > self.settings.native_indicator_max_instances
            or len(configuration.panes) > self.settings.native_indicator_max_panes
        ):
            raise AppError(
                422, "native_indicator_limit", "Reduce the configured indicators or panes."
            )
        if (
            payload.candle_limit + payload.warmup_candles
            > self.settings.native_indicator_history_limit
        ):
            raise AppError(
                422, "native_history_limit", "Reduce the display history or warmup range."
            )
        payload = payload.model_copy(update={"configuration": configuration})
        symbol, source = await instrument(
            self.session, payload.workspace_id, payload.symbol_id, payload.source_id
        )
        if payload.simulation_id is not None:
            available = await self.simulation_scope(payload, user_id)
            display = min(payload.candle_limit, available)
            payload = payload.model_copy(
                update={
                    "candle_limit": display,
                    "warmup_candles": min(payload.warmup_candles, max(0, available - display)),
                }
            )
        main = await load_frame(
            self.session,
            payload.workspace_id,
            symbol,
            source,
            payload.timeframe,
            payload.observation_at,
            payload.candle_limit + payload.warmup_candles,
        )
        if payload.simulation_id is not None:
            from app.modules.paper_lab.data import candle_identity

            if any(
                self.simulation_fingerprints.get(candle.id) != candle_identity(candle)
                for candle in main.candles
            ):
                raise AppError(
                    409,
                    "native_simulation_changed",
                    "Replay indicator inputs differ from the pinned dataset.",
                )
        comparisons: list[HistoricalFrame] = []
        for timeframe in configuration.comparison_timeframes:
            comparisons.append(
                main
                if timeframe == payload.timeframe
                else await load_frame(
                    self.session,
                    payload.workspace_id,
                    symbol,
                    source,
                    timeframe,
                    payload.observation_at,
                    min(
                        payload.candle_limit + payload.warmup_candles,
                        self.settings.native_indicator_history_limit,
                    ),
                )
            )
        if self.runtime.semaphore.locked():
            raise AppError(
                429,
                "native_calculation_busy",
                "Historical indicator calculations are busy. Try again shortly.",
            )
        async with self.runtime.semaphore:
            stop = Event()
            task = asyncio.create_task(
                asyncio.to_thread(
                    calculate_observation,
                    payload,
                    main,
                    tuple(comparisons),
                    REGISTRY,
                    self.runtime.cache,
                    self.settings.native_indicator_workload_limit,
                    self.settings.native_indicator_overlay_limit,
                    stop,
                )
            )
            try:
                async with asyncio.timeout(self.settings.native_indicator_deadline_seconds):
                    result = await asyncio.shield(task)
            except (asyncio.CancelledError, TimeoutError):
                stop.set()
                try:
                    await task
                except AppError:
                    pass
                raise
        if len(result.model_dump_json().encode()) > self.settings.native_indicator_response_bytes:
            raise AppError(
                413, "native_response_limit", "Reduce the candle range or indicator instances."
            )
        return result

    async def simulation_scope(self, payload: CalculationRequest, user_id: UUID | None) -> int:
        from app.modules.paper_lab.data import window, candle_identity
        from app.modules.paper_lab.models import PaperSimulationRun, VirtualPortfolio
        from app.modules.paper_lab.schemas import RunConfiguration

        row = await self.session.scalar(
            select(PaperSimulationRun)
            .join(VirtualPortfolio, PaperSimulationRun.portfolio_id == VirtualPortfolio.id)
            .where(
                PaperSimulationRun.id == payload.simulation_id,
                PaperSimulationRun.workspace_id == payload.workspace_id,
                VirtualPortfolio.user_id == user_id,
                VirtualPortfolio.workspace_id == payload.workspace_id,
            )
        )
        if row is None or user_id is None:
            raise AppError(
                404, "native_simulation_missing", "Historical simulation is unavailable."
            )
        config = RunConfiguration.model_validate(row.configuration_json)
        if (
            payload.timeframe != config.timeframe
            or payload.observation_at != row.replay_at
            or not any(
                item.symbol_id == payload.symbol_id and item.source_id == payload.source_id
                for item in config.series
            )
        ):
            raise AppError(
                409,
                "native_simulation_clock",
                "Indicator context must match the simulation's native dataset and historical clock.",
            )
        if payload.configuration.comparison_timeframes != (config.timeframe,):
            raise AppError(
                409,
                "native_simulation_timeframes",
                "Simulation overlays require pinned native timeframe data only.",
            )
        first = max(
            config.start_at - timeframe_duration(config.timeframe),
            row.replay_at
            - timeframe_duration(config.timeframe)
            * (payload.candle_limit + payload.warmup_candles),
        )
        pinned = await window(
            self.session,
            row,
            config,
            first,
            row.replay_at - timeframe_duration(config.timeframe),
            pinned=True,
        )
        self.simulation_fingerprints = {
            candle.id: candle_identity(candle) for candle in pinned.values()
        }
        return (row.replay_at - first) // timeframe_duration(config.timeframe)

    async def save_observation(
        self, payload: CalculationRequest, user_id: UUID | None
    ) -> ResearchSnapshotRead:
        if payload.simulation_id is not None:
            raise AppError(
                409,
                "native_simulation_snapshot",
                "Simulation overlays are read-only; save research outside the replay context.",
            )
        result = await self.calculate(payload, user_id)
        selected_zones: list[HistoricalZone] = []
        for instance in payload.configuration.indicators:
            if not instance.visible:
                continue
            group = next(
                (item for item in result.overlay_instances if item.instance_id == instance.id), None
            )
            if group is not None:
                for zone in group.zones:
                    if len(selected_zones) < 4 and all(
                        zone.upper < previous.lower or zone.lower > previous.upper
                        for previous in selected_zones
                    ):
                        selected_zones.append(zone)
        evidence = NativeObservationEvidence(
            observation_at=payload.observation_at,
            dataset_identity=result.dataset.fingerprint,
            calculation_identity=result.calculation_identity,
            selection_identity=hashlib.sha256(
                json.dumps(sorted(zone.id for zone in selected_zones)).encode()
            ).hexdigest(),
            configuration={
                "version": "indicator_studio_v1",
                "instances": [
                    {
                        "id": str(item.instance_id),
                        "indicator_id": item.indicator_id,
                        "calculation_version": item.calculation_version,
                        "parameters": item.parameters,
                    }
                    for item in result.indicators
                ],
                "timeframe": payload.timeframe.value,
                "comparison_regime_instance_id": str(
                    payload.configuration.comparison_regime_instance_id
                )
                if payload.configuration.comparison_regime_instance_id
                else None,
                "comparison_timeframes": [
                    item.value for item in payload.configuration.comparison_timeframes
                ],
                "candle_limit": payload.candle_limit,
                "warmup_candles": payload.warmup_candles,
            },
            datasets=tuple(
                NativeDatasetEvidence.model_validate(
                    {
                        **{
                            key: value
                            for key, value in dataset.model_dump().items()
                            if key in NativeDatasetEvidence.model_fields
                        },
                        "expected_candles": payload.candle_limit + payload.warmup_candles,
                    }
                )
                for dataset in {
                    item.timeframe: item for item in (result.dataset, *result.comparison_datasets)
                }.values()
            ),
            indicators=tuple(
                NativeIndicatorEvidence(
                    instance_id=item.instance_id,
                    indicator_id=item.indicator_id,
                    calculation_version=item.calculation_version,
                    parameters=item.parameters,
                    status=item.status,
                    readings=tuple(
                        NativeReading.model_validate(reading.model_dump())
                        for reading in item.readings
                    ),
                    explanation=item.explanation,
                    definition=REGISTRY.get(item.indicator_id).definition.model_dump(mode="json"),
                )
                for item in result.indicators
            ),
            regimes=tuple(item.model_dump(mode="json") for item in result.regimes),
            zones=tuple(item.model_dump(mode="json") for item in selected_zones),
            swings=tuple(item.model_dump(mode="json") for item in result.swings),
            patterns=tuple(item.model_dump(mode="json") for item in result.patterns),
            limitations=result.intelligence.limitations,
        )
        snapshot = await MarketResearchService(self.session, self.settings).create(
            ResearchSnapshotCreate(
                workspace_id=payload.workspace_id,
                symbol_id=payload.symbol_id,
                source_id=payload.source_id,
                observation_at=payload.observation_at,
                configuration=ResearchConfiguration(
                    higher_timeframe=Timeframe.FOUR_HOURS
                    if timeframe_duration(payload.timeframe)
                    < timeframe_duration(Timeframe.FOUR_HOURS)
                    else Timeframe.ONE_DAY,
                    lower_timeframe=payload.timeframe
                    if payload.timeframe != Timeframe.ONE_DAY
                    else Timeframe.FOUR_HOURS,
                    candle_window=300,
                ),
            ),
            native_evidence=evidence,
        )
        await verify_evidence_inputs(self.session, payload.workspace_id, evidence)
        return snapshot


async def verify_evidence_inputs(
    session: AsyncSession, workspace_id: UUID, evidence: NativeObservationEvidence
) -> None:
    from app.modules.candle_ingestion_performance.models import CandleIngestionConflict

    for dataset in evidence.datasets:
        if (
            dataset.workspace_id != workspace_id
            or dataset.observation_at != evidence.observation_at
        ):
            raise AppError(
                409,
                "native_evidence_scope",
                "Historical indicator evidence has incompatible scope.",
            )
        symbol, source = await instrument(
            session, workspace_id, dataset.symbol_id, dataset.source_id
        )
        market = market_identity(source, symbol)
        if (symbol.symbol, source.provider, market) != (
            dataset.symbol,
            dataset.exchange,
            dataset.market,
        ):
            raise AppError(
                409,
                "native_evidence_provenance",
                "The original historical source or market identity changed.",
            )
        expected_end = latest_closed(evidence.observation_at, dataset.timeframe.value)
        expected_start = expected_end - timeframe_duration(dataset.timeframe) * (
            dataset.expected_candles - 1
        )
        if (
            dataset.end_at is not None
            and dataset.end_at + timeframe_duration(dataset.timeframe) > evidence.observation_at
        ):
            raise AppError(
                409,
                "native_evidence_future",
                "Historical indicator inputs exceed their observation cutoff.",
            )
        rows = await CandleRepository(session).fetch_window(
            workspace_id,
            dataset.symbol_id,
            dataset.timeframe.value,
            expected_start,
            expected_end,
            dataset.source_id,
        )
        conflict = await session.scalar(
            select(CandleIngestionConflict.id)
            .where(
                CandleIngestionConflict.workspace_id == workspace_id,
                CandleIngestionConflict.symbol_id == dataset.symbol_id,
                CandleIngestionConflict.source_id == dataset.source_id,
                CandleIngestionConflict.timeframe == dataset.timeframe.value,
                CandleIngestionConflict.timestamp.between(expected_start, expected_end),
                CandleIngestionConflict.conflict_type == "final_conflict",
            )
            .limit(1)
        )
        if (
            conflict is not None
            or len(rows) != dataset.candle_count
            or candle_fingerprint(rows) != dataset.fingerprint
        ):
            raise AppError(
                409,
                "native_evidence_changed",
                "Original indicator input data changed or is missing; evidence is withheld.",
            )
