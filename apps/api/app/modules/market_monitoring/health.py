from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.live.models import LiveFeedSubscription
from app.modules.provider_health.models import ProviderHealthSnapshot


async def record_monitoring_health(
    session: AsyncSession, subscription: LiveFeedSubscription, state: str,
    end: datetime, missing_count: int,
) -> None:
    marker = f'{state}:{end.isoformat()}:{missing_count}'
    if subscription.config_json.get('healthMarker') == marker:
        return
    snapshot = ProviderHealthSnapshot(
        workspace_id=subscription.workspace_id, source_id=subscription.source_id,
        provider='binance', symbol_id=subscription.symbol_id, timeframe=subscription.timeframe,
        status={'READY': 'healthy', 'STALE': 'stale', 'ERROR': 'failing',
                'DISABLED': 'unavailable'}.get(state, 'degraded'),
        freshness_label='fresh' if state == 'READY' else 'stale' if state == 'STALE' else 'delayed',
        latest_final_candle_time=end if state == 'READY' else subscription.last_final_candle_at,
        missing_candle_count=missing_count, consecutive_failure_count=0,
        summary=f'Binance monitoring {state}; {missing_count} missing finalized candles',
        metadata_json={'subscriptionId': str(subscription.id), 'monitoring': subscription.config_json},
    )
    session.add(snapshot)
    subscription.config_json = {**subscription.config_json, 'healthMarker': marker}
