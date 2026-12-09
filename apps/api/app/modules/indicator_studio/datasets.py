import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.candle_ingestion_performance.models import CandleIngestionConflict
from app.modules.candles.models import Candle
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.data_sources.models import DataSource
from app.modules.indicator_studio.contracts import CalculationRequest, DatasetIdentity
from app.modules.indicators.native.rolling import decimal_string
from app.modules.market_monitoring.quality import latest_closed
from app.modules.market_research.quality import available_window
from app.modules.market_research.schemas import FrameQuality
from app.modules.symbols.models import Symbol


@dataclass(frozen=True)
class HistoricalFrame:
    identity: DatasetIdentity
    candles: list[Candle]
    quality: FrameQuality


def candle_fingerprint(candles: list[Candle]) -> str:
    rows = [
        [
            str(candle.id),
            candle.timestamp.isoformat(),
            candle.is_final,
            *[
                decimal_string(value) if value is not None else None
                for value in (candle.open, candle.high, candle.low, candle.close, candle.volume)
            ],
        ]
        for candle in candles
    ]
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


async def instrument(
    session: AsyncSession, workspace_id: UUID, symbol_id: UUID, source_id: UUID
) -> tuple[Symbol, DataSource]:
    source = await session.scalar(
        select(DataSource).where(
            DataSource.id == source_id, DataSource.workspace_id == workspace_id
        )
    )
    symbol = await session.get(Symbol, symbol_id)
    if source is None or symbol is None:
        raise AppError(
            404,
            "indicator_dataset_not_found",
            "The selected historical dataset is unavailable in this workspace.",
        )
    return symbol, source


def market_identity(source: DataSource, symbol: Symbol) -> str:
    market = source.config_json.get("market")
    if isinstance(market, str):
        return market
    if (
        source.provider in {"binance_public_rest", "binance"}
        and source.source_type in {"api_polling", "websocket_live"}
        and symbol.market_type == "crypto"
        and not symbol.symbol.endswith(".P")
    ):
        return "spot"
    return symbol.market_type


async def load_frame(
    session: AsyncSession,
    workspace_id: UUID,
    symbol: Symbol,
    source: DataSource,
    timeframe: Timeframe,
    observation: datetime,
    count: int,
) -> HistoricalFrame:
    end = latest_closed(observation, timeframe.value)
    start = end - timeframe_duration(timeframe) * (count - 1)
    rows = await CandleRepository(session).fetch_window(
        workspace_id, symbol.id, timeframe.value, start, end, source.id
    )
    conflicts = tuple(
        (
            await session.scalars(
                select(CandleIngestionConflict.id)
                .where(
                    CandleIngestionConflict.workspace_id == workspace_id,
                    CandleIngestionConflict.symbol_id == symbol.id,
                    CandleIngestionConflict.source_id == source.id,
                    CandleIngestionConflict.timeframe == timeframe.value,
                    CandleIngestionConflict.timestamp.between(start, end),
                    CandleIngestionConflict.conflict_type == "final_conflict",
                )
                .order_by(CandleIngestionConflict.id)
                .limit(64)
            )
        ).all()
    )
    rows, quality = available_window(
        rows, workspace_id, symbol.id, source.id, timeframe, observation, count, conflicts
    )
    identity = DatasetIdentity(
        workspace_id=workspace_id,
        symbol_id=symbol.id,
        source_id=source.id,
        symbol=symbol.symbol,
        exchange=source.provider,
        market=market_identity(source, symbol),
        timeframe=timeframe,
        observation_at=observation,
        start_at=rows[0].timestamp if rows else None,
        end_at=rows[-1].timestamp if rows else None,
        fingerprint=candle_fingerprint(rows),
        candle_count=len(rows),
    )
    return HistoricalFrame(identity, rows, quality)


def calculation_scope(frame: HistoricalFrame) -> str:
    return hashlib.sha256(
        (frame.identity.model_dump_json() + frame.quality.model_dump_json()).encode()
    ).hexdigest()


def validate_frame(frame: HistoricalFrame, request: CalculationRequest, *, primary: bool) -> None:
    identity = frame.identity
    if (identity.workspace_id, identity.symbol_id, identity.source_id, identity.observation_at) != (
        request.workspace_id,
        request.symbol_id,
        request.source_id,
        request.observation_at,
    ) or (primary and identity.timeframe != request.timeframe):
        raise AppError(
            422,
            "native_frame_scope",
            "Historical indicator frame does not match its authorized observation.",
        )
    if not primary and identity.timeframe not in request.configuration.comparison_timeframes:
        raise AppError(
            422, "native_frame_timeframe", "Historical comparison timeframe was not requested."
        )
    if len(frame.candles) > request.candle_limit + request.warmup_candles:
        raise AppError(
            422,
            "native_frame_size",
            "Historical indicator frame exceeds the requested input range.",
        )
    duration = timeframe_duration(identity.timeframe)
    if any(
        not candle.is_final
        or candle.timestamp.utcoffset() is None
        or (candle.workspace_id, candle.symbol_id, candle.source_id, candle.timeframe)
        != (request.workspace_id, request.symbol_id, request.source_id, identity.timeframe.value)
        or candle.timestamp + duration > request.observation_at
        for candle in frame.candles
    ):
        raise AppError(
            422,
            "native_frame_future",
            "Historical indicator inputs must be scoped, finalized and closed by the cutoff.",
        )
