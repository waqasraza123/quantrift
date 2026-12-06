import asyncio
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.time import utc_now
from app.modules.candle_gap_recovery.detector import group_missing_timestamps
from app.modules.candle_ingestion_performance.models import CandleIngestionConflict
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.live.models import LiveFeedSubscription
from app.modules.market_monitoring.handoff import handoff_history
from app.modules.market_monitoring.health import record_monitoring_health
from app.modules.market_monitoring.models import MarketMonitoringConfig
from app.modules.market_monitoring.quality import history_state, latest_closed
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.market_scans.models import ScheduledScanConfig
from app.modules.market_scans.scanner import MarketScanExecutor
from app.modules.provider_polling.schemas import ProviderPollingRequestCreate, ProviderPollingProvider
from app.modules.provider_polling.service import ProviderPollingService
from app.modules.symbols.models import Symbol


class MonitoringCoordinator:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.candles = CandleRepository(session)

    async def synchronize(self, subscription: LiveFeedSubscription) -> None:
        config = await self.session.get(MarketMonitoringConfig,
                                        UUID(str(subscription.config_json['monitoringConfigId'])),
                                        with_for_update=True)
        if config is None:
            return
        if (config.workspace_id != subscription.workspace_id
                or config.live_source_id != subscription.source_id):
            raise ValueError('Monitoring subscription does not belong to configuration')
        selection = MonitoringSettings.model_validate(config.settings_json)
        if not selection.enabled or subscription.status in {'paused', 'stopped'}:
            subscription.config_json = {**subscription.config_json, 'state': 'DISABLED'}
            return
        now = utc_now()
        metadata = dict(subscription.config_json)
        retry_at = metadata.get('retryAt')
        if isinstance(retry_at, str) and datetime.fromisoformat(retry_at) > now:
            subscription.config_json = {**metadata, 'checkedAt': now.isoformat()}
            return
        if subscription.status in {'stale', 'failed'} and (
            subscription.lease_expires_at is None or subscription.lease_expires_at <= now
        ):
            subscription.status = 'active'
        state, end, missing = await self.inspect(config, subscription, selection, now)
        metadata.update(state=state, expectedFinal=latest_closed(now, subscription.timeframe).isoformat(),
                        missingCandleCount=len(missing), checkedAt=now.isoformat())
        subscription.config_json = metadata
        if state == 'ERROR':
            subscription.config_json = {**metadata, 'readinessReason': 'Conflicting finalized history'}
            await record_monitoring_health(self.session, subscription, 'ERROR', end, len(missing))
            return
        if missing and config.provider_retry_at is not None and config.provider_retry_at > now:
            subscription.config_json = {**metadata, 'state': state,
                                        'retryAt': config.provider_retry_at.isoformat()}
            return
        checkpoint = metadata.get('synchronizedThrough')
        if isinstance(checkpoint, str):
            cursor = datetime.fromisoformat(checkpoint)
            duration = timeframe_duration(Timeframe(subscription.timeframe))
            if cursor < end - duration:
                oldest = cursor + duration
                page_end = min(end, oldest + duration * (min(
                    self.settings.provider_polling_max_candles_per_request, 1000) - 1))
                page = await self.candles.fetch_window(
                    config.workspace_id, subscription.symbol_id, subscription.timeframe,
                    oldest, page_end, config.live_source_id,
                )
                existing = {row.timestamp for row in page}
                count = int((page_end - oldest) / duration) + 1
                pending = [oldest + duration * index for index in range(count)
                           if oldest + duration * index not in existing]
                if pending:
                    missing = pending
                    state = 'RECOVERING'
                else:
                    metadata['synchronizedThrough'] = page_end.isoformat()
                state = 'RECOVERING'
                metadata['state'] = state
        if missing:
            metadata['state'] = 'RECOVERING'
            metadata['lastRecoveryAttempt'] = now.isoformat()
            subscription.config_json = dict(metadata)
            gap = group_missing_timestamps(missing, Timeframe(subscription.timeframe))[0]
            duration = timeframe_duration(Timeframe(subscription.timeframe))
            limit = min(self.settings.provider_polling_max_candles_per_request, 1000)
            recovery_end = min(gap.gap_end_time, gap.gap_start_time + duration * (limit - 1))
            symbol = await self.session.get(Symbol, subscription.symbol_id)
            if symbol is None:
                raise ValueError('Monitoring symbol missing')
            request = await ProviderPollingService(self.session, self.settings).create_request(
                ProviderPollingRequestCreate(
                    workspace_id=config.workspace_id, source_id=config.polling_source_id,
                    symbol_id=subscription.symbol_id, provider=ProviderPollingProvider.BINANCE_PUBLIC_REST,
                    provider_symbol=symbol.symbol, timeframe=Timeframe(subscription.timeframe),
                    start_time=gap.gap_start_time, end_time=recovery_end, limit=limit,
                    request_metadata_json={'createdBy': 'market_monitoring',
                                           'subscriptionId': str(subscription.id)},
                ),
            )
            metadata['lastPollingRequestId'] = str(request.id)
            retry_after = request.response_metadata_json.get('retryAfterSeconds')
            if request.status == 'failed' and not isinstance(retry_after, int):
                retry_after = self.settings.binance_monitoring_retry_seconds
            if isinstance(retry_after, int):
                config.provider_retry_at = utc_now() + timedelta(seconds=retry_after)
                metadata['retryAt'] = config.provider_retry_at.isoformat()
            _, conflict = await handoff_history(
                self.session, config, subscription, gap.gap_start_time, recovery_end,
            )
            if conflict:
                subscription.config_json = {**metadata, 'state': 'ERROR',
                                            'readinessReason': 'Conflicting finalized history'}
                await record_monitoring_health(self.session, subscription, 'ERROR', end, len(missing))
                return
            await asyncio.sleep(self.settings.binance_monitoring_rest_interval_seconds)
            new_state, end, remaining = await self.inspect(config, subscription, selection, utc_now())
            recovered = await self.candles.fetch_window(
                config.workspace_id, subscription.symbol_id, subscription.timeframe,
                gap.gap_start_time, recovery_end, config.live_source_id,
            )
            recovery_complete = len(recovered) == int((recovery_end - gap.gap_start_time) / duration) + 1
            if recovery_complete and isinstance(checkpoint, str):
                cursor = datetime.fromisoformat(str(metadata.get('synchronizedThrough', checkpoint)))
                if gap.gap_start_time <= cursor + duration:
                    metadata['synchronizedThrough'] = recovery_end.isoformat()
            if not recovery_complete:
                failures = int(str(metadata.get('recoveryFailures', 0))) + 1
                metadata.update(recoveryFailures=failures,
                                retryAt=max(config.provider_retry_at or now, now + timedelta(seconds=min(
                                    self.settings.binance_monitoring_retry_max_seconds,
                                    self.settings.binance_monitoring_retry_seconds * 2 ** min(failures, 10),
                                ))).isoformat(),
                                lastRecoveryError=request.error_message or 'History remains incomplete')
            else:
                metadata.update(recoveryFailures=0, retryAt=None, lastRecoveryError=None)
            checkpoint_value = metadata.get('synchronizedThrough')
            if isinstance(checkpoint_value, str) and datetime.fromisoformat(checkpoint_value) < end - duration:
                new_state = 'RECOVERING'
            metadata.update(state=new_state, missingCandleCount=len(remaining))
            subscription.config_json = dict(metadata)
            state = new_state
        if state == 'READY' and subscription.timeframe == '5m':
            if await self.context_ready(config, subscription, selection, utc_now()):
                scan = await self.session.get(ScheduledScanConfig, UUID(str(metadata['scanConfigId'])))
                if scan is not None:
                    if (scan.workspace_id != config.workspace_id
                            or scan.symbol_id != subscription.symbol_id
                            or scan.source_id != config.live_source_id or scan.timeframe != '5m'
                            or scan.metadata_json.get('managedBy') != 'market_monitoring'):
                        raise ValueError('Monitoring scan does not match subscription')
                    scan.lookback_minutes = (selection.history_candles - 1) * 5
                    run = await MarketScanExecutor(self.session, self.settings).run_closed_candle(scan, end)
                    metadata['lastScanRunId'] = str(run.id)
                    if run.analysis_run_count and not run.failed_count and not run.skipped_count:
                        metadata['lastSuccessfulScan'] = run.completed_at.isoformat() if run.completed_at else None
                        metadata['lastScanFailure'] = None
                    else:
                        metadata['lastScanFailure'] = run.error_message or str(run.result_json)
            else:
                metadata.update(state='SYNCING', readinessReason='Required timeframe context incomplete')
        if metadata.get('state') == 'READY':
            metadata['readinessReason'] = None
            metadata['synchronizedThrough'] = end.isoformat()
        metadata['checkedAt'] = utc_now().isoformat()
        subscription.config_json = dict(metadata)
        await record_monitoring_health(self.session, subscription, str(metadata.get('state', state)),
                                       end, int(str(metadata.get('missingCandleCount', 0))))
        await self.session.flush()

    async def inspect(
        self, config: MarketMonitoringConfig, subscription: LiveFeedSubscription,
        selection: MonitoringSettings, now: datetime,
    ) -> tuple[str, datetime, list[datetime]]:
        end = latest_closed(now, subscription.timeframe)
        duration = timeframe_duration(Timeframe(subscription.timeframe))
        rows = await self.candles.fetch_window(
            config.workspace_id, subscription.symbol_id, subscription.timeframe,
            end - duration * selection.history_candles, end, config.live_source_id,
        )
        state, analysis_end, missing = history_state(
            [row.timestamp for row in rows], now, subscription.timeframe,
            selection.history_candles, selection.grace_seconds,
        )
        conflict = await self.session.scalar(select(CandleIngestionConflict.id).where(
            CandleIngestionConflict.workspace_id == config.workspace_id,
            CandleIngestionConflict.source_id == config.live_source_id,
            CandleIngestionConflict.symbol_id == subscription.symbol_id,
            CandleIngestionConflict.timeframe == subscription.timeframe,
            CandleIngestionConflict.timestamp >= analysis_end - duration * (selection.history_candles - 1),
            CandleIngestionConflict.timestamp <= analysis_end,
            CandleIngestionConflict.conflict_type == 'final_conflict',
        ).limit(1))
        if conflict is not None:
            return 'ERROR', analysis_end, missing
        return state, analysis_end, missing

    async def context_ready(
        self, config: MarketMonitoringConfig, subscription: LiveFeedSubscription,
        selection: MonitoringSettings, now: datetime,
    ) -> bool:
        others = (await self.session.scalars(select(LiveFeedSubscription).where(
            LiveFeedSubscription.workspace_id == config.workspace_id,
            LiveFeedSubscription.source_id == config.live_source_id,
            LiveFeedSubscription.symbol_id == subscription.symbol_id,
            LiveFeedSubscription.timeframe.in_(selection.timeframes),
        ))).all()
        if len(others) != len(selection.timeframes):
            return False
        for other in others:
            state, _, _ = await self.inspect(config, other, selection, now)
            if state != 'READY' or other.status in {'paused', 'stopped', 'failed'}:
                return False
        return True
