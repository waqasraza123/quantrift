from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.modules.candle_ingestion_performance.bulk_repository import CandleBulkRepository
from app.modules.candle_ingestion_performance.models import CandleIngestionMode
from app.modules.candle_ingestion_performance.progress import CandleIngestionProgressTracker
from app.modules.candle_ingestion_performance.schemas import (
    CandleIngestionCandidate,
    CandleIngestionRowReference,
)
from app.modules.candles.repository import CandleRepository
from app.modules.candles.schemas import CandleOriginType, NormalizedCandleInput
from app.modules.candles.timeframes import Timeframe
from app.modules.candles.validator import validate_candle
from app.modules.data_sources.models import DataSource
from app.modules.live.models import LiveFeedEvent, LiveFeedSubscription
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.symbols.models import Symbol


async def handoff_history(
    session: AsyncSession, config: MarketMonitoringConfig, subscription: LiveFeedSubscription,
    start: datetime, end: datetime,
) -> tuple[int, bool]:
    source = await session.get(DataSource, config.live_source_id)
    symbol = await session.get(Symbol, subscription.symbol_id)
    if source is None or symbol is None:
        raise ValueError('Monitoring symbol or source missing')
    await session.execute(text('select pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                          {'key': f'{config.live_source_id}:{subscription.symbol_id}:{subscription.timeframe}'})
    rows = await CandleRepository(session).fetch_window(
        config.workspace_id, subscription.symbol_id, subscription.timeframe,
        start, end, config.polling_source_id,
    )
    if not rows:
        return 0, False
    event = LiveFeedEvent(
        workspace_id=config.workspace_id, source_id=config.live_source_id,
        subscription_id=subscription.id, provider='binance', event_type='snapshot',
        received_at=utc_now(), processing_status='received',
        payload_json={'handoff': 'validated_rest_history',
                      'pollingSourceId': str(config.polling_source_id),
                      'start': start.isoformat(), 'end': end.isoformat(),
                      'candleIds': [str(row.id) for row in rows]},
    )
    session.add(event)
    await session.flush()
    candidates = []
    for row in rows:
        candle = NormalizedCandleInput(
            workspace_id=config.workspace_id, source_id=config.live_source_id,
            symbol_id=subscription.symbol_id, timeframe=Timeframe(subscription.timeframe),
            timestamp=row.timestamp, open=row.open, high=row.high, low=row.low,
            close=row.close, volume=row.volume, is_final=True,
            origin_type=CandleOriginType.LIVE_FEED, origin_reference_id=event.id,
        )
        result = validate_candle(candle, symbol, source)
        if not result.is_valid:
            raise ValueError('REST history handoff failed candle validation')
        candidates.append(CandleIngestionCandidate(
            candle=candle, row_reference=CandleIngestionRowReference(row_number=None,
                                                                    raw_payload={"restCandleId": str(row.id)}),
        ))
    tracker = await CandleIngestionProgressTracker.start(
        session, config.workspace_id, CandleIngestionMode.PROVIDER_POLLING,
        batch_size=len(candidates), progress_every_rows=len(candidates), copy_path_enabled=False,
        source_id=config.live_source_id, symbol_id=subscription.symbol_id,
        timeframe=subscription.timeframe,
    )
    outcome = await CandleBulkRepository(session).apply_candidates(
        candidates=candidates, performance_run_id=tracker.run.id,
    )
    outcome.counters.rows_received = len(candidates)
    await tracker.record(outcome.counters)
    await tracker.finish()
    event.processing_status = 'failed' if outcome.counters.rows_conflicted else 'processed'
    if outcome.counters.rows_conflicted:
        event.error_message = 'Conflicting finalized REST/live history'
        await session.flush()
        return 0, True
    return outcome.counters.rows_inserted + outcome.counters.rows_updated, False
