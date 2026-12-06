from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.candles.models import Candle
from app.modules.live.models import LiveFeedSubscription
from app.modules.market_monitoring.coordinator import MonitoringCoordinator
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.market_monitoring.schemas import MonitoringRead, MonitoringSettings
from app.modules.market_monitoring.service import MonitoringService
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(prefix='/workspaces/{workspace_id}/market-monitoring', tags=['market-monitoring'])


def validate_workspace(identity: IdentityContext, workspace_id: UUID) -> None:
    if not identity.can_access_workspace(workspace_id):
        raise AppError(403, 'workspace_access_denied', 'Workspace access denied')


@router.put('', response_model=MonitoringRead,
            dependencies=[Depends(require_permission(Permission.SCANS_WRITE))])
async def configure_monitoring(
    workspace_id: UUID, payload: MonitoringSettings, request: Request,
    session: Annotated[AsyncSession, Depends(database_session)],
    identity: Annotated[IdentityContext, Depends(get_current_identity)],
) -> MonitoringRead:
    validate_workspace(identity, workspace_id)
    row = await MonitoringService(session, request.app.state.settings).configure(workspace_id, payload)
    return MonitoringRead.model_validate(row)


@router.get('')
async def monitoring_health(
    workspace_id: UUID, request: Request,
    session: Annotated[AsyncSession, Depends(database_session)],
    identity: Annotated[IdentityContext, Depends(get_current_identity)],
    limit: Annotated[int, Query(ge=1, le=400)] = 400,
    offset: Annotated[int, Query(ge=0)] = 0,
    include_disabled: bool = False,
) -> dict[str, Any]:
    validate_workspace(identity, workspace_id)
    config = await session.scalar(select(MarketMonitoringConfig).where(
        MarketMonitoringConfig.workspace_id == workspace_id,
    ))
    if config is None:
        return {'state': 'DISABLED', 'markets': []}
    settings = request.app.state.settings
    selection = MonitoringSettings.model_validate(config.settings_json)
    enabled = selection.enabled and settings.binance_monitoring_enabled
    statement = select(LiveFeedSubscription).where(
        LiveFeedSubscription.workspace_id == workspace_id,
        LiveFeedSubscription.source_id == config.live_source_id,
    )
    if enabled and not include_disabled:
        statement = statement.where(LiveFeedSubscription.status.not_in(['paused', 'stopped']))
    subscriptions = (await session.scalars(statement.order_by(
        LiveFeedSubscription.created_at, LiveFeedSubscription.id,
    ).limit(limit).offset(offset))).all()
    markets = []
    for subscription in subscriptions:
        state, end, missing = await MonitoringCoordinator(session, settings).inspect(
            config, subscription, selection, utc_now(),
        )
        disabled = not enabled or subscription.status in {'paused', 'stopped'}
        if disabled:
            state = 'DISABLED'
        elif state == 'READY' and subscription.config_json.get('state') in {'ERROR', 'SYNCING', 'RECOVERING'}:
            state = str(subscription.config_json['state'])
        latest_stored = await session.scalar(select(Candle.timestamp).where(
            Candle.workspace_id == workspace_id, Candle.source_id == subscription.source_id,
            Candle.symbol_id == subscription.symbol_id, Candle.timeframe == subscription.timeframe,
            Candle.is_final.is_(True), Candle.timestamp <= end,
        ).order_by(Candle.timestamp.desc()).limit(1))
        markets.append({
            'subscriptionId': str(subscription.id), 'symbolId': str(subscription.symbol_id),
            'symbol': subscription.config_json.get('providerSymbol'),
            'timeframe': subscription.timeframe, 'sourceId': str(subscription.source_id),
            'state': state, 'expectedFinal': end, 'missingCandleCount': len(missing),
            'lastReceivedEvent': subscription.last_message_at,
            'lastFinalizedCandle': latest_stored,
            'lastWebsocketFinal': subscription.last_final_candle_at,
            'subscriptionStatus': subscription.status, 'workerId': subscription.worker_id,
            'leaseExpiresAt': subscription.lease_expires_at,
            'connected': subscription.status in {'active', 'stale'}
            and subscription.last_message_at is not None
            and subscription.last_message_at > utc_now() - timedelta(seconds=180)
            and subscription.lease_expires_at is not None
            and subscription.lease_expires_at > utc_now(),
            'runtime': subscription.config_json, 'lastError': subscription.last_error,
        })
    states = {market['state'] for market in markets}
    aggregate_state = next((candidate for candidate in (
        'ERROR', 'RECOVERING', 'STALE', 'GAP_DETECTED', 'SYNCING', 'READY', 'DISABLED',
    ) if candidate in states), 'SYNCING') if enabled else 'DISABLED'
    return {'state': aggregate_state,
            'configuration': MonitoringRead.model_validate(config).model_dump(mode='json'),
            'runtimeEnabled': settings.binance_monitoring_enabled,
            'lastUniverseError': config.last_error, 'markets': markets}
