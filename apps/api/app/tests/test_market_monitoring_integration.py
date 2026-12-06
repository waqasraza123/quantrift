import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.candles.models import Candle
from app.modules.live.models import LiveFeedEventType, LiveFeedSubscription
from app.modules.live.schemas import LiveProviderMessage
from app.modules.live.service import LiveService
from app.modules.market_monitoring.coordinator import MonitoringCoordinator
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.market_monitoring.quality import latest_closed
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.market_monitoring.service import MonitoringService
from app.modules.market_scans.models import MarketWatchlist, ScheduledScanRun, ScheduledScanRunItem
from app.modules.provider_polling.models import ProviderPollingRequest
from app.modules.workspaces.models import Workspace

pytestmark = pytest.mark.integration
NOW = datetime(2026, 5, 10, 12, 17, 30, tzinfo=UTC)


@pytest.fixture
async def monitored(
    db_session: AsyncSession, workspace: Workspace, monkeypatch: pytest.MonkeyPatch,
) -> tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings]:
    settings = Settings(binance_monitoring_enabled=True, binance_monitoring_rest_interval_seconds=0.1)

    async def universe(*args: object) -> list[dict[str, Any]]:
        return [{'symbol': name, 'baseAsset': name[:-4], 'quoteVolume': '100000000'}
                for name in ['BTCUSDT', 'ETHUSDT']]

    def klines(url: str, *args: object) -> object:
        query = parse_qs(urlsplit(url).query)
        start = int(query['startTime'][0])
        end = int(query['endTime'][0])
        step = 300000 if query['interval'][0] == '5m' else 3600000
        return [[stamp, '100.1234567890', '102.1234567890', '99.1234567890',
                 '101.1234567890', '10.0000000001', stamp + step - 1]
                for stamp in range(start, end + 1, step)]

    monkeypatch.setattr('app.modules.market_monitoring.service.fetch_universe', universe)
    monkeypatch.setattr('app.modules.market_monitoring.service.utc_now', lambda: NOW)
    monkeypatch.setattr('app.modules.market_monitoring.coordinator.utc_now', lambda: NOW)
    monkeypatch.setattr('app.modules.provider_polling.adapters.binance_public_rest.fetch_json_payload', klines)
    service = MonitoringService(db_session, settings)
    config = await service.configure(workspace.id, MonitoringSettings(enabled=True,
                                                                    symbols=['BTCUSDT', 'ETHUSDT']))
    await service.refresh(config)
    subscriptions = list((await db_session.scalars(select(LiveFeedSubscription).where(
        LiveFeedSubscription.source_id == config.live_source_id,
    ).order_by(LiveFeedSubscription.timeframe.desc()))).all())
    await db_session.commit()
    return config, subscriptions, settings


async def synchronize_all(
    db_session: AsyncSession, subscriptions: list[LiveFeedSubscription], settings: Settings,
) -> None:
    coordinator = MonitoringCoordinator(db_session, settings)
    for subscription in subscriptions:
        await coordinator.synchronize(subscription)
    for subscription in subscriptions:
        await coordinator.synchronize(subscription)


async def test_backfill_continuity_multisymbol_and_idempotent_scans(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
    seeded_strategy_profiles: None,
) -> None:
    config, subscriptions, settings = monitored
    await synchronize_all(db_session, subscriptions, settings)
    for subscription in subscriptions:
        assert subscription.config_json['state'] == 'READY'
        rows = (await db_session.scalars(select(Candle).where(
            Candle.source_id == config.live_source_id, Candle.symbol_id == subscription.symbol_id,
            Candle.timeframe == subscription.timeframe,
        ).order_by(Candle.timestamp))).all()
        assert len(rows) == 250
        assert all(row.is_final and row.live_feed_event_id for row in rows)
        assert rows[-1].timestamp == latest_closed(NOW, subscription.timeframe)
        assert rows[0].open == Decimal('100.1234567890')
    runs = list((await db_session.scalars(select(ScheduledScanRun))).all())
    assert len(runs) == 2
    assert all(run.analysis_run_count == 1 for run in runs)
    before = await db_session.scalar(select(func.count()).select_from(ProviderPollingRequest))
    await synchronize_all(db_session, subscriptions, settings)
    assert await db_session.scalar(select(func.count()).select_from(ProviderPollingRequest)) == before
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == 2
    items = list((await db_session.scalars(select(ScheduledScanRunItem))).all())
    assert all(item.analysis_run_id and item.status == 'completed' for item in items)


async def test_pause_resume_preserves_user_watchlists(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
) -> None:
    config, subscriptions, settings = monitored
    user_watchlist = MarketWatchlist(workspace_id=config.workspace_id, name='My personal symbols',
                                    status='active', metadata_json={})
    db_session.add(user_watchlist)
    await db_session.flush()
    service = MonitoringService(db_session, settings)
    await service.configure(config.workspace_id, MonitoringSettings(enabled=False))
    assert all(subscription.status == 'paused' for subscription in subscriptions)
    await service.configure(config.workspace_id, MonitoringSettings(enabled=True,
                                                                   symbols=['BTCUSDT', 'ETHUSDT']))
    await service.refresh(config)
    assert all(subscription.status == 'active' for subscription in subscriptions)
    assert user_watchlist.status == 'active'
    assert await db_session.scalar(select(func.count()).select_from(LiveFeedSubscription)) == 4


def live_message(subscription: LiveFeedSubscription, stamp: datetime, final: bool,
                 close: str = '101.1234567890') -> LiveProviderMessage:
    return LiveProviderMessage(
        event_type=LiveFeedEventType.CANDLE_FINAL if final else LiveFeedEventType.CANDLE_PARTIAL,
        provider_timestamp=stamp + timedelta(minutes=5),
        payload_json={'e': 'kline', 's': subscription.config_json['providerSymbol'],
                      'k': {'s': subscription.config_json['providerSymbol'], 'i': subscription.timeframe,
                            't': int(stamp.timestamp() * 1000), 'o': '100.1234567890',
                            'h': '102.1234567890', 'l': '99.1234567890', 'c': close,
                            'v': '10.0000000001', 'x': final}},
    )


async def test_partial_final_duplicate_and_out_of_order_preserve_one_scan(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
    seeded_strategy_profiles: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, subscriptions, settings = monitored
    await synchronize_all(db_session, subscriptions, settings)
    subscription = next(row for row in subscriptions if row.timeframe == '5m')
    stamp = latest_closed(NOW, '5m') + timedelta(minutes=5)
    service = LiveService(db_session)
    before = await db_session.scalar(select(func.count()).select_from(ScheduledScanRun))
    await service.ingest_provider_message(subscription.id, live_message(subscription, stamp, False))
    await MonitoringCoordinator(db_session, settings).synchronize(subscription)
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == before
    await service.ingest_provider_message(subscription.id, live_message(subscription, stamp, True))
    monkeypatch.setattr('app.modules.market_monitoring.coordinator.utc_now',
                        lambda: stamp + timedelta(minutes=5, seconds=30))
    await MonitoringCoordinator(db_session, settings).synchronize(subscription)
    await service.ingest_provider_message(subscription.id, live_message(subscription, stamp, True))
    await service.ingest_provider_message(subscription.id, live_message(subscription, stamp, False, '100'))
    await service.ingest_provider_message(subscription.id,
                                         live_message(subscription, stamp - timedelta(minutes=5), True))
    await MonitoringCoordinator(db_session, settings).synchronize(subscription)
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == before + 1
    row = await db_session.scalar(select(Candle).where(Candle.source_id == config.live_source_id,
                                                     Candle.symbol_id == subscription.symbol_id,
                                                     Candle.timeframe == '5m', Candle.timestamp == stamp))
    assert row is not None and row.is_final and row.close == Decimal('101.1234567890')


async def test_gap_recovery_and_failed_attempt_backoff(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
    seeded_strategy_profiles: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.provider_polling.adapters.base import ProviderPollingAdapterException

    config, subscriptions, settings = monitored
    await synchronize_all(db_session, subscriptions, settings)
    subscription = next(row for row in subscriptions if row.timeframe == '5m')
    later = NOW + timedelta(minutes=20)
    monkeypatch.setattr('app.modules.market_monitoring.coordinator.utc_now', lambda: later)
    coordinator = MonitoringCoordinator(db_session, settings)
    await coordinator.synchronize(subscription)
    assert subscription.config_json['state'] == 'READY'
    assert subscription.config_json['missingCandleCount'] == 0
    monkeypatch.setattr('app.modules.market_monitoring.coordinator.utc_now',
                        lambda: later + timedelta(minutes=20))

    def unavailable(*args: object) -> object:
        raise ProviderPollingAdapterException('binance_http_error', 'Rate limited', 120)

    monkeypatch.setattr('app.modules.provider_polling.adapters.binance_public_rest.fetch_json_payload', unavailable)
    scan_count = await db_session.scalar(select(func.count()).select_from(ScheduledScanRun))
    await coordinator.synchronize(subscription)
    assert subscription.config_json['state'] in {'STALE', 'GAP_DETECTED', 'RECOVERING'}
    assert subscription.config_json['lastRecoveryError']
    request_count = await db_session.scalar(select(func.count()).select_from(ProviderPollingRequest))
    await coordinator.synchronize(subscription)
    assert await db_session.scalar(select(func.count()).select_from(ProviderPollingRequest)) == request_count
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == scan_count
    assert config.provider_retry_at is not None


async def test_health_and_existing_scanner_api_compatibility(
    api_client: AsyncClient, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
) -> None:
    config, _, _ = monitored
    response = await api_client.get(f'/workspaces/{config.workspace_id}/market-monitoring')
    assert response.status_code == 200
    assert len(response.json()['markets']) == 4
    response = await api_client.get('/market-watchlists', params={'workspaceId': str(config.workspace_id)})
    assert response.status_code == 200
    assert json.loads(response.content)


async def test_conflicting_final_is_audited_and_blocks_fresh_scans(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
    seeded_strategy_profiles: None,
) -> None:
    from app.modules.candle_ingestion_performance.models import CandleIngestionConflict

    _, subscriptions, settings = monitored
    await synchronize_all(db_session, subscriptions, settings)
    subscription = next(row for row in subscriptions if row.timeframe == '5m')
    before = await db_session.scalar(select(func.count()).select_from(ScheduledScanRun))
    await LiveService(db_session).ingest_provider_message(
        subscription.id, live_message(subscription, latest_closed(NOW, '5m'), True, '100'),
    )
    await MonitoringCoordinator(db_session, settings).synchronize(subscription)
    assert subscription.config_json['state'] == 'ERROR'
    assert await db_session.scalar(select(func.count()).select_from(CandleIngestionConflict)) == 1
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == before


@pytest.fixture(scope='session', autouse=True)
def monitoring_disposable_target(test_database_url: str) -> None:
    parsed = urlsplit(test_database_url)
    if parsed.hostname not in {'localhost', '127.0.0.1', 'postgres'} or 'test' not in parsed.path.lower():
        pytest.fail('Monitoring integration tests require a disposable local PostgreSQL test database')


async def test_scan_failure_after_internal_commit_rolls_back_logical_operation(
    db_session: AsyncSession, monitored: tuple[MarketMonitoringConfig, list[LiveFeedSubscription], Settings],
    seeded_strategy_profiles: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.modules.analysis.models import AnalysisRun
    from app.modules.market_monitoring.runtime import process_subscription
    from app.modules.market_scans.models import ScheduledScanConfig
    from app.modules.market_scans.scanner import MarketScanExecutor

    _, subscriptions, settings = monitored
    await synchronize_all(db_session, subscriptions, settings)
    await db_session.commit()
    subscription_id = next(row.id for row in subscriptions if row.timeframe == '5m')
    scans_before = await db_session.scalar(select(func.count()).select_from(ScheduledScanRun))
    analyses_before = await db_session.scalar(select(func.count()).select_from(AnalysisRun))
    original = MarketScanExecutor.run_closed_candle

    async def interrupted(
        self: MarketScanExecutor, config: ScheduledScanConfig, finalized_at: datetime,
    ) -> ScheduledScanRun:
        await original(self, config, finalized_at)
        await self.session.commit()
        raise RuntimeError('Simulated interruption after an internal service commit')

    monkeypatch.setattr(MarketScanExecutor, 'run_closed_candle', interrupted)
    monkeypatch.setattr('app.modules.market_monitoring.coordinator.utc_now',
                        lambda: NOW + timedelta(minutes=5))
    factory = async_sessionmaker(bind=await db_session.connection(), expire_on_commit=False,
                                 join_transaction_mode='create_savepoint')
    await process_subscription(factory, settings, subscription_id)
    db_session.expire_all()
    assert await db_session.scalar(select(func.count()).select_from(ScheduledScanRun)) == scans_before
    assert await db_session.scalar(select(func.count()).select_from(AnalysisRun)) == analyses_before
    subscription = await db_session.get(LiveFeedSubscription, subscription_id)
    assert subscription is not None and subscription.config_json['state'] == 'ERROR'
