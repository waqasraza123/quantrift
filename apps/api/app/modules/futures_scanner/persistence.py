import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid5

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.candle_ingestion_performance.bulk_repository import CandleBulkRepository
from app.modules.candle_ingestion_performance.models import CandleIngestionMode
from app.modules.candle_ingestion_performance.progress import CandleIngestionProgressTracker
from app.modules.candle_ingestion_performance.schemas import (
    CandleIngestionCandidate,
    CandleIngestionRowReference,
)
from app.modules.candles.normalizer import RawCandlePayload, normalize_candle_payload
from app.modules.candles.repository import CandleRepository
from app.modules.candles.schemas import CandleOriginType
from app.modules.candles.timeframes import Timeframe
from app.modules.candles.validator import validate_candle
from app.modules.data_sources.models import DataSource
from app.modules.futures_scanner.models import FuturesScanRun
from app.modules.futures_scanner.schemas import FuturesBar, ScanResult, SeriesReference
from app.modules.symbols.models import Symbol

InputSeries = dict[str, dict[str, list[FuturesBar]]]
EVIDENCE_BATCH_SIZE = 1500


def fingerprint(bars: list[FuturesBar]) -> str:
    def exact_decimal(value: Decimal) -> str:
        if value == 0:
            return "0"
        rendered = format(value, "f")
        return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered

    values = [
        [
            bar.open_time_ms,
            bar.close_time_ms,
            *[
                exact_decimal(value)
                for value in (bar.open, bar.high, bar.low, bar.close, bar.volume)
            ],
        ]
        for bar in bars
    ]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


async def save_scan(
    session: AsyncSession,
    workspace_id: UUID,
    result: ScanResult,
    series: InputSeries,
) -> ScanResult:
    source_id = uuid5(workspace_id, "quantrift:binance:usdt-perpetual-futures")
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {
            "key": f"futures-scanner:{workspace_id}",
        },
    )
    source = await session.scalar(
        select(DataSource).where(
            DataSource.id == source_id,
            DataSource.workspace_id == workspace_id,
        )
    )
    if source is None:
        source = DataSource(
            id=source_id,
            workspace_id=workspace_id,
            name="Binance USDT Perpetual Futures",
            source_type="api_polling",
            provider="binance_futures_public_rest",
            status="active",
            config_json={"market": "binance_usdt_perpetual_futures"},
        )
        session.add(source)
        await session.flush()
    if (
        source.status != "active"
        or source.source_type != "api_polling"
        or source.provider != "binance_futures_public_rest"
        or source.config_json.get("market") != result.market
    ):
        raise AppError(
            409,
            "futures_source_unavailable",
            "The Futures candle source is inactive or incompatible.",
        )
    markets = {
        candidate.symbol: candidate.base_asset
        for horizon in result.results
        for candidate in (*horizon.longs, *horizon.shorts)
    }
    symbols: dict[str, Symbol] = {}
    if series:
        rows = [
            {
                "symbol": f"{symbol}.P",
                "display_name": f"{symbol} Perpetual Futures",
                "market_type": "crypto",
                "base_asset": markets.get(symbol, symbol.removesuffix("USDT")),
                "quote_asset": "USDT",
                "price_precision": 10,
                "quantity_precision": 10,
                "is_active": True,
            }
            for symbol in sorted(series)
        ]
        await session.execute(
            insert(Symbol).values(rows).on_conflict_do_nothing(index_elements=[Symbol.symbol])
        )
        loaded = await session.scalars(
            select(Symbol).where(Symbol.symbol.in_([row["symbol"] for row in rows]))
        )
        symbols = {symbol.symbol.removesuffix(".P"): symbol for symbol in loaded}
    for provider_symbol in series:
        symbol = symbols.get(provider_symbol)
        if symbol is None or symbol.market_type != "crypto" or symbol.quote_asset != "USDT":
            raise AppError(
                409, "futures_symbol_conflict", "A Futures symbol has incompatible metadata."
            )
    references: list[SeriesReference] = []
    candidates: list[CandleIngestionCandidate] = []
    for provider_symbol, frames in sorted(series.items()):
        symbol = symbols[provider_symbol]
        for timeframe, bars in sorted(frames.items()):
            references.append(
                SeriesReference(
                    symbol=provider_symbol,
                    symbol_id=symbol.id,
                    timeframe=timeframe,
                    start_time=datetime.fromtimestamp(bars[0].open_time_ms / 1000, tz=UTC),
                    end_time=datetime.fromtimestamp(bars[-1].open_time_ms / 1000, tz=UTC),
                    candle_count=len(bars),
                    fingerprint=fingerprint(bars),
                )
            )
            for bar in bars:
                normalized = normalize_candle_payload(
                    RawCandlePayload(
                        timestamp=datetime.fromtimestamp(bar.open_time_ms / 1000, tz=UTC),
                        open=bar.open,
                        high=bar.high,
                        low=bar.low,
                        close=bar.close,
                        volume=bar.volume,
                    ),
                    workspace_id,
                    symbol.id,
                    source_id,
                    Timeframe(timeframe),
                    True,
                    CandleOriginType.API_POLLING,
                )
                if not validate_candle(normalized, symbol, source).is_valid:
                    raise AppError(
                        422,
                        "invalid_futures_candle",
                        "Futures candles failed the shared storage validation.",
                    )
                candidates.append(
                    CandleIngestionCandidate(normalized, CandleIngestionRowReference(None, {}))
                )
    tracker = await CandleIngestionProgressTracker.start(
        session,
        workspace_id,
        CandleIngestionMode.BULK_DIRECT,
        batch_size=EVIDENCE_BATCH_SIZE,
        progress_every_rows=len(candidates) + 1,
        copy_path_enabled=False,
        source_id=source_id,
    )
    repository = CandleBulkRepository(session)
    for offset in range(0, len(candidates), EVIDENCE_BATCH_SIZE):
        batch = candidates[offset : offset + EVIDENCE_BATCH_SIZE]
        outcome = await repository.apply_candidates(batch, tracker.run.id)
        if outcome.counters.rows_conflicted:
            raise AppError(
                409,
                "futures_candle_conflict",
                "Stored final Futures candles conflict with the provider. No shortlist was saved.",
            )
        outcome.counters.rows_received = len(batch)
        await tracker.record(outcome.counters)
    await tracker.finish()
    finished = utc_now()
    if result.expires_at <= finished:
        raise AppError(
            503,
            "futures_snapshot_expired",
            "Quotes expired before evidence could be saved. Please retry.",
        )
    stored = result.model_copy(
        update={"source_id": source_id, "input_series": references, "completed_at": finished}
    )
    session.add(
        FuturesScanRun(
            id=UUID(result.scan_id),
            workspace_id=workspace_id,
            source_id=source_id,
            result_json=stored.model_dump(mode="json"),
        )
    )
    await session.flush()
    return stored


async def read_scan(session: AsyncSession, workspace_id: UUID, run_id: UUID) -> ScanResult:
    run = await session.scalar(
        select(FuturesScanRun).where(
            FuturesScanRun.id == run_id,
            FuturesScanRun.workspace_id == workspace_id,
        )
    )
    if run is None:
        raise AppError(404, "futures_scan_not_found", "Futures scan not found.")
    return ScanResult.model_validate(run.result_json)


async def read_input_bars(
    session: AsyncSession,
    workspace_id: UUID,
    run_id: UUID,
    symbol: str,
    timeframe: str,
) -> list[FuturesBar]:
    run = await read_scan(session, workspace_id, run_id)
    reference = next(
        (
            item
            for item in run.input_series
            if item.symbol == symbol and item.timeframe == timeframe
        ),
        None,
    )
    if reference is None or run.source_id is None:
        raise AppError(404, "futures_series_not_found", "This series was not used in the scan.")
    rows = await CandleRepository(session).fetch_window(
        workspace_id,
        reference.symbol_id,
        timeframe,
        reference.start_time,
        reference.end_time,
        source_id=run.source_id,
        include_partial=False,
    )
    if any(row.volume is None for row in rows):
        raise AppError(409, "futures_input_changed", "Stored scan volume data is missing.")
    interval = {"5m": 300_000, "1h": 3_600_000, "4h": 14_400_000}[timeframe]
    bars = [
        FuturesBar(
            open_time_ms=int(row.timestamp.timestamp() * 1000),
            close_time_ms=int(row.timestamp.timestamp() * 1000) + interval - 1,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume if row.volume is not None else Decimal(0),
        )
        for row in rows
    ]
    if len(bars) != reference.candle_count or fingerprint(bars) != reference.fingerprint:
        raise AppError(
            409,
            "futures_input_changed",
            "Stored scan inputs are missing or changed; original evidence is unavailable.",
        )
    return bars
