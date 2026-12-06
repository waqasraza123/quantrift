from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.time import utc_now
from app.modules.data_sources.models import DataSource
from app.modules.live.models import LiveFeedSubscription
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.market_monitoring.universe import fetch_universe
from app.modules.market_scans.models import (
    MarketWatchlist,
    MarketWatchlistItem,
    ScheduledScanConfig,
)
from app.modules.provider_polling.adapters.base import ProviderPollingAdapterException
from app.modules.symbols.models import Symbol


class MonitoringService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def configure(self, workspace_id: UUID, payload: MonitoringSettings) -> MarketMonitoringConfig:
        await self.session.execute(
            text('select pg_advisory_xact_lock(hashtextextended(:key, 0))'),
            {'key': f'market-monitoring:{workspace_id}'},
        )
        config = await self.session.scalar(select(MarketMonitoringConfig).where(
            MarketMonitoringConfig.workspace_id == workspace_id,
        ).with_for_update())
        if config is None:
            watchlist = MarketWatchlist(workspace_id=workspace_id, name='Binance monitoring',
                                        status='active', metadata_json={'managedBy': 'market_monitoring'})
            polling = DataSource(workspace_id=workspace_id, name='Binance monitoring REST',
                                 source_type='api_polling', provider='binance_public_rest',
                                 status='active', config_json={})
            live = DataSource(workspace_id=workspace_id, name='Binance monitoring history',
                              source_type='websocket_live', provider='binance', status='active',
                              config_json={'managedBy': 'market_monitoring'})
            self.session.add_all([watchlist, polling, live])
            await self.session.flush()
            config = MarketMonitoringConfig(workspace_id=workspace_id, watchlist_id=watchlist.id,
                                            polling_source_id=polling.id, live_source_id=live.id)
            self.session.add(config)
        config.settings_json = payload.model_dump(mode='json')
        config.next_refresh_at = None
        config.last_error = None
        await self.session.flush()
        await self.set_enabled(config, payload.enabled)
        if payload.enabled:
            subscriptions = (await self.session.scalars(select(LiveFeedSubscription).where(
                LiveFeedSubscription.source_id == config.live_source_id,
            ))).all()
            for subscription in subscriptions:
                name = subscription.config_json.get('providerSymbol')
                if (subscription.timeframe not in payload.timeframes
                        or name in payload.exclude_symbols
                        or (payload.mode == 'manual' and name not in payload.symbols)):
                    subscription.status = 'paused'
                    subscription.config_json = {**subscription.config_json, 'state': 'DISABLED'}
        await self.session.commit()
        return config

    async def set_enabled(self, config: MarketMonitoringConfig, enabled: bool) -> None:
        watchlist = await self.session.get(MarketWatchlist, config.watchlist_id)
        if watchlist is not None:
            watchlist.status = 'active' if enabled else 'paused'
        subscriptions = list((await self.session.scalars(select(LiveFeedSubscription).where(
            LiveFeedSubscription.workspace_id == config.workspace_id,
            LiveFeedSubscription.source_id == config.live_source_id,
        ))).all())
        for subscription in subscriptions:
            if not enabled:
                subscription.status = 'paused'
                subscription.config_json = {**subscription.config_json, 'state': 'DISABLED'}

    async def refresh(self, config: MarketMonitoringConfig) -> None:
        selection = MonitoringSettings.model_validate(config.settings_json)
        if not selection.enabled:
            await self.set_enabled(config, False)
            return
        if config.next_refresh_at is not None and config.next_refresh_at > utc_now():
            return
        if config.provider_retry_at is not None and config.provider_retry_at > utc_now():
            return
        try:
            universe = await fetch_universe(self.settings, selection)
        except ProviderPollingAdapterException as error:
            if error.retry_after_seconds is not None:
                config.provider_retry_at = utc_now() + timedelta(seconds=error.retry_after_seconds)
            config.last_error = error.message
            config.next_refresh_at = utc_now() + timedelta(seconds=self.settings.binance_monitoring_retry_seconds)
            return
        subscriptions = list((await self.session.scalars(select(LiveFeedSubscription).where(
            LiveFeedSubscription.workspace_id == config.workspace_id,
            LiveFeedSubscription.source_id == config.live_source_id,
        ))).all())
        items = list((await self.session.scalars(select(MarketWatchlistItem).where(
            MarketWatchlistItem.watchlist_id == config.watchlist_id,
        ))).all())
        selected = set()
        for member in universe:
            name = str(member['symbol'])
            symbol = await self.session.scalar(select(Symbol).where(Symbol.symbol == name))
            if symbol is None:
                symbol = Symbol(symbol=name, display_name=name, market_type='crypto',
                                base_asset=str(member['baseAsset']), quote_asset='USDT',
                                is_active=True)
                self.session.add(symbol)
                await self.session.flush()
            if not symbol.is_active:
                continue
            for timeframe in selection.timeframes:
                selected.add((symbol.id, timeframe))
                item = next((row for row in items if row.symbol_id == symbol.id
                             and row.timeframe == timeframe), None)
                if item is None:
                    item = MarketWatchlistItem(workspace_id=config.workspace_id,
                                              watchlist_id=config.watchlist_id, symbol_id=symbol.id,
                                              source_id=config.live_source_id, timeframe=timeframe,
                                              is_active=True, include_partial_live_candle=False,
                                              metadata_json={})
                    self.session.add(item)
                    items.append(item)
                item.is_active = True
                item.metadata_json = {'quoteVolume': member['quoteVolume']}
                subscription = next((row for row in subscriptions if row.symbol_id == symbol.id
                                     and row.timeframe == timeframe), None)
                if subscription is None:
                    scan = ScheduledScanConfig(
                        workspace_id=config.workspace_id, name=f'Binance {name} {timeframe}',
                        symbol_id=symbol.id, source_id=config.live_source_id, timeframe=timeframe,
                        scan_mode='single_symbol', lookback_minutes=(selection.history_candles - 1) * 5,
                        interval_seconds=300, status='paused',
                        metadata_json={'managedBy': 'market_monitoring'},
                    )
                    self.session.add(scan)
                    await self.session.flush()
                    subscription = LiveFeedSubscription(
                        workspace_id=config.workspace_id, source_id=config.live_source_id,
                        symbol_id=symbol.id, timeframe=timeframe, provider='binance', status='active',
                        config_json={'providerSymbol': name, 'runtimeOwner': 'go',
                                     'monitoringConfigId': str(config.id), 'scanConfigId': str(scan.id),
                                     'state': 'SYNCING',
                                     'persistPartialCandles': selection.persist_partial_candles},
                    )
                    self.session.add(subscription)
                    subscriptions.append(subscription)
                elif subscription.status in {'paused', 'stopped'}:
                    subscription.status = 'active'
                subscription.config_json = {**subscription.config_json,
                                            'persistPartialCandles': selection.persist_partial_candles}
        for item in items:
            item.is_active = (item.symbol_id, item.timeframe) in selected
        for subscription in subscriptions:
            if (subscription.symbol_id, subscription.timeframe) not in selected:
                subscription.status = 'paused'
                subscription.config_json = {**subscription.config_json, 'state': 'DISABLED'}
        watchlist = await self.session.get(MarketWatchlist, config.watchlist_id)
        if watchlist is not None:
            watchlist.metadata_json = {
                'managedBy': 'market_monitoring', 'resolvedAt': utc_now().isoformat(),
                'symbols': [member['symbol'] for member in universe],
            }
        config.next_refresh_at = utc_now() + timedelta(seconds=selection.refresh_seconds)
        unresolved = sorted(set(selection.symbols) - {str(member['symbol']) for member in universe})
        config.last_error = (
            f'Unavailable or excluded symbols: {", ".join(unresolved)}' if unresolved
            else 'No eligible Binance Spot USDT markets meet the configured filters' if not universe
            else None
        )
        await self.session.flush()
