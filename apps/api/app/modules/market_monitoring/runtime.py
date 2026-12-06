import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.time import utc_now
from app.modules.live.models import LiveFeedSubscription
from app.modules.market_monitoring.coordinator import MonitoringCoordinator
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.market_monitoring.service import MonitoringService
from app.modules.runtime_supervisor.heartbeats import RuntimeWorkerHeartbeatClient

logger = logging.getLogger(__name__)


async def monitoring_tick(
    factory: async_sessionmaker[AsyncSession], settings: Settings,
    heartbeat: RuntimeWorkerHeartbeatClient | None = None,
) -> int:
    if not settings.binance_monitoring_enabled:
        return 0
    async with factory() as session:
        configs = list((await session.scalars(select(MarketMonitoringConfig.id).where(
            MarketMonitoringConfig.settings_json['enabled'].as_boolean().is_(True),
            or_(MarketMonitoringConfig.next_refresh_at.is_(None),
                MarketMonitoringConfig.next_refresh_at <= utc_now()),
            or_(MarketMonitoringConfig.provider_retry_at.is_(None),
                MarketMonitoringConfig.provider_retry_at <= utc_now()),
        ).order_by(MarketMonitoringConfig.next_refresh_at.asc().nullsfirst())
        .limit(settings.binance_monitoring_batch_size))).all())
    for config_id in configs:
        await process_config(factory, settings, config_id)
        if heartbeat is not None:
            await heartbeat.running({"phase": "market_monitoring_universe"})
    async with factory() as session:
        subscriptions = list((await session.scalars(
            select(LiveFeedSubscription.id).where(
                LiveFeedSubscription.config_json['runtimeOwner'].as_string() == 'go',
                LiveFeedSubscription.config_json['monitoringConfigId'].as_string().is_not(None),
                LiveFeedSubscription.status.not_in(['paused', 'stopped']),
            ).order_by(LiveFeedSubscription.config_json['checkedAt'].as_string().asc().nullsfirst())
            .limit(settings.binance_monitoring_batch_size),
        )).all())
    for subscription_id in subscriptions:
        await process_subscription(factory, settings, subscription_id)
        if heartbeat is not None:
            await heartbeat.running({"phase": "market_monitoring_sync"})
    return len(subscriptions)


async def process_config(
    factory: async_sessionmaker[AsyncSession], settings: Settings, config_id: UUID,
) -> None:
    async with factory() as session, session.begin():
        locked = await session.scalar(text('select pg_try_advisory_xact_lock(:key)'),
                                      {'key': config_id.int % (2**63 - 1)})
        if not locked:
            return
        config = await session.get(MarketMonitoringConfig, config_id, with_for_update=True)
        if config is None:
            return
        try:
            async with session.begin_nested():
                await MonitoringService(session, settings).refresh(config)
        except Exception as error:
            config.last_error = str(error)[:1000]
            config.next_refresh_at = utc_now() + timedelta(seconds=settings.binance_monitoring_retry_seconds)
            logger.exception('binance_monitoring_universe_failed', extra={'config_id': str(config_id)})


async def process_subscription(
    factory: async_sessionmaker[AsyncSession], settings: Settings, subscription_id: UUID,
) -> None:
    async with factory() as owner, owner.begin():
        locked = await owner.scalar(text('select pg_try_advisory_xact_lock(:key)'),
                                    {'key': subscription_id.int % (2**63 - 1)})
        if not locked:
            return
        connection = await owner.connection()
        operation = await connection.begin_nested()
        async with AsyncSession(bind=connection, expire_on_commit=False,
                                join_transaction_mode='create_savepoint') as session:
            subscription = await session.get(LiveFeedSubscription, subscription_id)
            if subscription is None:
                await session.rollback()
                await operation.rollback()
                return
            try:
                await MonitoringCoordinator(session, settings).synchronize(subscription)
                await session.commit()
                await operation.commit()
            except Exception:
                await session.rollback()
                if operation.is_active:
                    await operation.rollback()
                session.expunge_all()
                subscription = await session.get(LiveFeedSubscription, subscription_id)
                if subscription is not None:
                    subscription.config_json = {
                        **subscription.config_json, 'state': 'ERROR',
                        'readinessReason': 'Synchronization failed; inspect polling and live event errors',
                        'checkedAt': utc_now().isoformat(),
                        'retryAt': (utc_now() + timedelta(
                            seconds=settings.binance_monitoring_retry_seconds)).isoformat(),
                    }
                    await session.commit()
                logger.exception('binance_monitoring_sync_failed',
                                 extra={'subscription_id': str(subscription_id)})
