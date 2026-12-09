import hashlib
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.analysis.models import AnalysisAuditLog, AnalysisRun
from app.modules.candle_ingestion_performance.models import CandleIngestionConflict
from app.modules.candles.models import Candle
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import Timeframe, normalize_timestamp, timeframe_duration
from app.modules.data_sources.models import DataSource
from app.modules.live.models import LiveFeedEvent
from app.modules.market_monitoring.quality import latest_closed
from app.modules.market_research.configuration import ENGINE_VERSION, ResearchConfiguration
from app.modules.market_research.engine import MarketResearchEngine
from app.modules.market_research.evidence import observation_id
from app.modules.market_research.fingerprint import research_input_hash
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.market_research.repository import MarketResearchRepository
from app.modules.market_research.schemas import (
    ResearchSnapshot,
    ResearchSnapshotCreate,
    ResearchSnapshotRead,
)
from app.modules.symbols.models import Symbol
from app.modules.indicators.native.evidence import NativeObservationEvidence


class MarketResearchService:
    def __init__(
        self, session: AsyncSession, settings: Settings, engine: MarketResearchEngine | None = None
    ) -> None:
        self.session = session
        self.settings = settings
        self.engine = engine or MarketResearchEngine()
        self.repository = MarketResearchRepository(session)
        self.candles = CandleRepository(session)

    def require_enabled(self) -> None:
        if not self.settings.market_research_enabled:
            raise AppError(
                409, "market_research_disabled", "Historical market research is disabled"
            )

    def defaults(self) -> ResearchConfiguration:
        return ResearchConfiguration.model_validate(
            self.settings.market_research_default_configuration_json
        )

    async def create(
        self,
        payload: ResearchSnapshotCreate,
        analysis_run_id: UUID | None = None,
        native_evidence: NativeObservationEvidence | None = None,
    ) -> ResearchSnapshotRead:
        if native_evidence is None:
            self.require_enabled()
        elif (
            not self.settings.native_indicator_studio_enabled
            or native_evidence.observation_at != payload.observation_at
        ):
            raise AppError(
                409,
                "native_evidence_disabled",
                "Native historical observation context is disabled or incompatible.",
            )
        if payload.observation_at > utc_now():
            raise AppError(
                422, "future_research_timestamp", "Research timestamp must not be in the future"
            )
        source = await self.session.get(DataSource, payload.source_id)
        symbol = await self.session.get(Symbol, payload.symbol_id)
        if source is None or source.workspace_id != payload.workspace_id:
            raise AppError(
                404, "research_source_not_found", "Data source not found in this workspace"
            )
        if symbol is None:
            raise AppError(404, "symbol_not_found", "Symbol not found")
        config_hash = hashlib.sha256(
            (
                payload.configuration.model_dump_json()
                + (
                    (native_evidence.calculation_identity + native_evidence.selection_identity)
                    if native_evidence
                    else ""
                )
            ).encode()
        ).hexdigest()
        identity = observation_id(
            str(payload.workspace_id),
            str(payload.symbol_id),
            str(payload.source_id),
            payload.observation_at.isoformat(),
            config_hash,
            ENGINE_VERSION,
        )
        await self.session.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": identity}
        )
        rows, conflicts, taker_buy = await self.load_inputs(payload)
        existing = await self.repository.by_identity(payload.workspace_id, identity)
        if existing is not None:
            stored = ResearchSnapshot.model_validate(existing.snapshot_json)
            if stored.input_hash != research_input_hash(rows, conflicts, taker_buy):
                raise AppError(
                    409,
                    "research_inputs_changed",
                    "Stored research is immutable; use a new configuration revision "
                    "to study corrected inputs",
                )
            return self.read(existing)
        snapshot = self.engine.build(
            workspace_id=payload.workspace_id,
            symbol_id=payload.symbol_id,
            symbol=symbol.symbol,
            source_id=payload.source_id,
            observation_at=payload.observation_at,
            candles=rows,
            configuration=payload.configuration,
            conflicts=conflicts,
            taker_buy=taker_buy,
        )
        record = MarketResearchSnapshot(
            workspace_id=payload.workspace_id,
            symbol_id=payload.symbol_id,
            source_id=payload.source_id,
            analysis_run_id=analysis_run_id,
            observation_at=payload.observation_at,
            engine_version=ENGINE_VERSION,
            configuration_hash=config_hash,
            identity_key=identity,
            snapshot_json=snapshot.model_copy(
                update={"native_indicator_evidence": native_evidence}
            ).model_dump(mode="json", by_alias=True),
        )
        self.session.add(record)
        await self.session.flush()
        return self.read(record)

    async def load_inputs(
        self,
        payload: ResearchSnapshotCreate,
    ) -> tuple[list[Candle], dict[str, tuple[UUID, ...]], dict[UUID, Decimal]]:
        symbol = await self.session.get(Symbol, payload.symbol_id)
        candles: list[Candle] = []
        conflicts: dict[str, tuple[UUID, ...]] = {}
        taker_buy: dict[UUID, Decimal] = {}
        for timeframe in (
            payload.configuration.higher_timeframe,
            payload.configuration.lower_timeframe,
        ):
            end = latest_closed(payload.observation_at, timeframe.value)
            start = end - timeframe_duration(timeframe) * (payload.configuration.candle_window - 1)
            rows = await self.candles.fetch_window(
                payload.workspace_id,
                payload.symbol_id,
                timeframe.value,
                start,
                end,
                payload.source_id,
            )
            candles.extend(rows)
            conflicts[timeframe.value] = tuple(
                (
                    await self.session.scalars(
                        select(CandleIngestionConflict.id)
                        .where(
                            CandleIngestionConflict.workspace_id == payload.workspace_id,
                            CandleIngestionConflict.symbol_id == payload.symbol_id,
                            CandleIngestionConflict.source_id == payload.source_id,
                            CandleIngestionConflict.timeframe == timeframe.value,
                            CandleIngestionConflict.timestamp.between(start, end),
                            CandleIngestionConflict.conflict_type == "final_conflict",
                        )
                        .order_by(CandleIngestionConflict.id)
                        .limit(payload.configuration.max_observations)
                    )
                ).all()
            )
            if rows and rows[-1].live_feed_event_id:
                event = await self.session.scalar(
                    select(LiveFeedEvent).where(
                        LiveFeedEvent.id == rows[-1].live_feed_event_id,
                        LiveFeedEvent.workspace_id == payload.workspace_id,
                        LiveFeedEvent.source_id == payload.source_id,
                        LiveFeedEvent.provider == "binance",
                        LiveFeedEvent.processing_status == "processed",
                    )
                )
                kline = event.payload_json.get("k") if event else None
                if (
                    isinstance(kline, dict)
                    and isinstance(kline.get("V"), str)
                    and symbol is not None
                    and kline.get("s") == symbol.symbol
                    and kline.get("i") == timeframe.value
                    and kline.get("x") is True
                    and kline.get("t") == int(rows[-1].timestamp.timestamp() * 1000)
                ):
                    try:
                        value = Decimal(kline["V"])
                        if (
                            value.is_finite()
                            and rows[-1].volume is not None
                            and 0 <= value <= rows[-1].volume
                        ):
                            taker_buy[rows[-1].id] = value
                    except InvalidOperation:
                        pass
        return candles, conflicts, taker_buy

    async def for_analysis(
        self,
        workspace_id: UUID,
        analysis_run_id: UUID,
        configuration: ResearchConfiguration | None,
    ) -> ResearchSnapshotRead:
        run = await self.session.scalar(
            select(AnalysisRun).where(
                AnalysisRun.workspace_id == workspace_id,
                AnalysisRun.id == analysis_run_id,
            )
        )
        if run is None:
            raise AppError(404, "analysis_run_not_found", "Analysis run not found")
        if run.status != "completed" or run.source_id is None or run.include_partial_live_candle:
            raise AppError(
                422,
                "research_analysis_not_final",
                "Research requires a completed analysis of final candles with an explicit source",
            )
        config = configuration or self.defaults()
        if config.lower_timeframe.value != run.timeframe:
            raise AppError(
                422, "research_timeframe_mismatch", "Lower timeframe must match the analysis run"
            )
        result = await self.create(
            ResearchSnapshotCreate(
                workspace_id=workspace_id,
                symbol_id=run.symbol_id,
                source_id=run.source_id,
                observation_at=normalize_timestamp(run.end_time)
                + timeframe_duration(Timeframe(run.timeframe)),
                configuration=config,
            ),
            analysis_run_id,
        )
        linked = await self.session.scalar(
            select(AnalysisAuditLog.id)
            .where(
                AnalysisAuditLog.analysis_run_id == analysis_run_id,
                AnalysisAuditLog.event_type == "market_research_snapshot_linked",
                AnalysisAuditLog.metadata_json["researchSnapshotId"].as_string() == str(result.id),
            )
            .limit(1)
        )
        if linked is None:
            self.session.add(
                AnalysisAuditLog(
                    analysis_run_id=analysis_run_id,
                    event_type="market_research_snapshot_linked",
                    message=(
                        "Immutable historical research snapshot linked "
                        "without changing analysis or signals"
                    ),
                    metadata_json={
                        "researchSnapshotId": str(result.id),
                        "engineVersion": ENGINE_VERSION,
                        "observationAt": result.snapshot.observation_at.isoformat(),
                    },
                )
            )
            await self.session.flush()
        return result

    async def analysis_snapshots(
        self, workspace_id: UUID, analysis_run_id: UUID
    ) -> list[ResearchSnapshotRead]:
        run = await self.session.scalar(
            select(AnalysisRun).where(
                AnalysisRun.workspace_id == workspace_id,
                AnalysisRun.id == analysis_run_id,
            )
        )
        if run is None:
            raise AppError(404, "analysis_run_not_found", "Analysis run not found")
        links = (
            await self.session.scalars(
                select(AnalysisAuditLog)
                .where(
                    AnalysisAuditLog.analysis_run_id == analysis_run_id,
                    AnalysisAuditLog.event_type == "market_research_snapshot_linked",
                )
                .order_by(AnalysisAuditLog.created_at.desc())
                .limit(25)
            )
        ).all()
        results: list[ResearchSnapshotRead] = []
        for link in links:
            metadata = link.metadata_json or {}
            try:
                snapshot_id = UUID(str(metadata.get("researchSnapshotId", "")))
            except ValueError:
                continue
            record = await self.repository.get(workspace_id, snapshot_id)
            if record is not None:
                results.append(self.read(record))
        return results

    @staticmethod
    def read(record: MarketResearchSnapshot) -> ResearchSnapshotRead:
        return ResearchSnapshotRead(
            id=record.id,
            analysis_run_id=record.analysis_run_id,
            snapshot=ResearchSnapshot.model_validate(record.snapshot_json),
            created_at=record.created_at,
        )
