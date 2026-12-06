from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.candle_ingestion_performance.bulk_repository import CandleBulkRepository
from app.modules.candle_ingestion_performance.models import CandleIngestionMode
from app.modules.candle_ingestion_performance.progress import CandleIngestionProgressTracker
from app.modules.candle_ingestion_performance.schemas import (
    CandleIngestionCandidate,
    CandleIngestionRowReference,
)
from app.modules.candles.schemas import CandleUpsertStatus, NormalizedCandleInput


async def persist_monitored_candle(
    session: AsyncSession, candle: NormalizedCandleInput,
) -> CandleUpsertStatus:
    await session.execute(text('select pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                          {'key': f'{candle.source_id}:{candle.symbol_id}:{candle.timeframe.value}'})
    tracker = await CandleIngestionProgressTracker.start(
        session, candle.workspace_id, CandleIngestionMode.BULK_DIRECT,
        batch_size=1, progress_every_rows=1, copy_path_enabled=False,
        source_id=candle.source_id, symbol_id=candle.symbol_id, timeframe=candle.timeframe.value,
    )
    outcome = await CandleBulkRepository(session).apply_candidates(
        [CandleIngestionCandidate(candle, CandleIngestionRowReference(None, {}))], tracker.run.id,
    )
    outcome.counters.rows_received = 1
    await tracker.record(outcome.counters)
    await tracker.finish()
    if outcome.counters.rows_conflicted:
        return CandleUpsertStatus.CONFLICTING_FINAL
    if outcome.counters.rows_inserted:
        return CandleUpsertStatus.INSERTED
    if outcome.counters.rows_updated:
        return CandleUpsertStatus.FINALIZED if candle.is_final else CandleUpsertStatus.UPDATED_PARTIAL
    return CandleUpsertStatus.DUPLICATE_FINAL if candle.is_final else CandleUpsertStatus.IGNORED_LATE_PARTIAL
