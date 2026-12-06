from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from typing import cast
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import pytest

from app.config import Settings
from app.modules.live.heartbeat import LiveStalePolicy, subscription_is_stale
from app.modules.live.models import LiveFeedSubscription
from app.modules.market_monitoring.quality import history_state, latest_closed
from app.modules.market_monitoring.runtime import monitoring_tick
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.market_monitoring.universe import resolve_universe
from app.modules.provider_polling.adapters.binance_public_rest import retry_after_seconds

NOW = datetime(2026, 5, 10, 12, 17, 30, tzinfo=UTC)


def exchange_symbol(name: str, base: str, **overrides: object) -> dict[str, object]:
    return {'symbol': name, 'baseAsset': base, 'quoteAsset': 'USDT', 'status': 'TRADING',
            'isSpotTradingAllowed': True, **overrides}


def test_universe_filters_and_ranks_without_misidentifying_jup() -> None:
    symbols = [exchange_symbol('BTCUSDT', 'BTC'), exchange_symbol('ETHUSDT', 'ETH'),
               exchange_symbol('USDCUSDT', 'USDC'), exchange_symbol('BTCUPUSDT', 'BTCUP'),
               exchange_symbol('JUPUSDT', 'JUP'),
               exchange_symbol('OLDUSDT', 'OLD', status='BREAK'),
               exchange_symbol('FUTUSDT', 'FUT', isSpotTradingAllowed=False)]
    tickers = [{'symbol': item['symbol'], 'quoteVolume': str(100000000 - index)}
               for index, item in enumerate(symbols)]
    selected = resolve_universe({'symbols': symbols}, tickers,
                                MonitoringSettings(mode='automatic', max_symbols=3))
    assert [item['symbol'] for item in selected] == ['BTCUSDT', 'ETHUSDT', 'JUPUSDT']


def test_universe_inclusion_volume_exclusion_and_exact_decimal_order() -> None:
    symbols = [exchange_symbol('BTCUSDT', 'BTC'), exchange_symbol('ETHUSDT', 'ETH'),
               exchange_symbol('SOLUSDT', 'SOL')]
    tickers = [{'symbol': 'BTCUSDT', 'quoteVolume': '10000000.00000001'},
               {'symbol': 'ETHUSDT', 'quoteVolume': '10000000.00000002'},
               {'symbol': 'SOLUSDT', 'quoteVolume': '1'}]
    selected = resolve_universe({'symbols': symbols}, tickers, MonitoringSettings(
        mode='automatic', max_symbols=2, include_symbols=['solusdt'],
        exclude_symbols=['btcusdt'], min_quote_volume=Decimal('10000000'),
    ))
    assert [item['symbol'] for item in selected] == ['SOLUSDT', 'ETHUSDT']


def test_manual_selection_only_includes_requested_eligible_pairs() -> None:
    symbols = [exchange_symbol('BTCUSDT', 'BTC'), exchange_symbol('ETHUSDT', 'ETH')]
    selected = resolve_universe({'symbols': symbols}, [], MonitoringSettings(
        enabled=True, symbols=[' ethusdt ', 'ETHUSDT'],
    ))
    assert [item['symbol'] for item in selected] == ['ETHUSDT']


@pytest.mark.parametrize('payload', [
    {'enabled': True}, {'symbols': ['BTC/USDT']}, {'history_candles': 249},
    {'timeframes': []}, {'timeframes': ['5m', '5m']}, {'max_symbols': 201},
])
def test_configuration_rejects_invalid_boundaries(payload: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        MonitoringSettings.model_validate(payload)


@pytest.mark.parametrize('frame,minutes', [('5m', 5), ('1h', 60)])
def test_freshness_uses_timeframe_boundaries(frame: str, minutes: int) -> None:
    end = latest_closed(NOW, frame)
    timestamps = [end - timedelta(minutes=minutes * index) for index in range(250)]
    state, analysis_end, missing = history_state(timestamps, NOW, frame, 250, 20)
    assert (state, analysis_end, missing) == ('READY', end, [])
    state, _, missing = history_state(timestamps[1:], NOW, frame, 250, 20)
    assert state == 'STALE'
    assert end in missing


def test_internal_gap_and_future_candle_do_not_satisfy_history() -> None:
    end = latest_closed(NOW, '5m')
    timestamps = [end - timedelta(minutes=5 * index) for index in range(250) if index != 5]
    timestamps.append(end + timedelta(minutes=5))
    state, _, missing = history_state(timestamps, NOW, '5m', 250, 20)
    assert state == 'GAP_DETECTED'
    assert missing == [end - timedelta(minutes=25)]


def test_boundary_grace_does_not_require_unclosed_or_delayed_final() -> None:
    now = datetime(2026, 5, 10, 13, 0, 10, tzinfo=UTC)
    assert latest_closed(now, '1h', 20).hour == 11
    assert latest_closed(now, '5m', 20).minute == 50


def test_hourly_subscription_is_not_stale_after_five_minutes() -> None:
    subscription = LiveFeedSubscription(id=uuid4(), timeframe='1h', created_at=NOW,
                                        last_message_at=NOW,
                                        last_final_candle_at=NOW - timedelta(minutes=30))
    assert not subscription_is_stale(subscription, NOW, LiveStalePolicy())


@pytest.mark.parametrize('value,expected', [('120', 120), ('invalid', 60), (None, 60), ('-1', 1)])
def test_retry_after_is_respected(value: str | None, expected: int) -> None:
    assert retry_after_seconds(value) == expected


async def test_disabled_runtime_does_not_open_database() -> None:
    def forbidden_factory() -> None:
        raise AssertionError('Disabled monitoring opened a database')

    assert await monitoring_tick(cast(async_sessionmaker[AsyncSession], forbidden_factory), Settings(binance_monitoring_enabled=False)) == 0


@pytest.mark.parametrize('value,valid', [
    ('0.0000000001', True), ('0.00000000001', False), ('100.1234567890000', True),
    ('100000000000000', False), ('99999999999999.9999999999', True),
])
def test_storage_precision_rejects_silent_rounding(value: str, valid: bool) -> None:
    from app.modules.candles.validator import fits_candle_precision

    assert fits_candle_precision(Decimal(value), 14) == valid


async def test_binance_protocol_fixture_preserves_decimals_and_finalization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from pathlib import Path

    from app.modules.candles.timeframes import Timeframe
    from app.modules.live.models import LiveFeedEventType
    from app.modules.live.providers.binance import BinanceLiveProvider
    from app.modules.live.schemas import LiveProviderMessage
    from app.modules.provider_polling.adapters.base import ProviderPollingFetchRequest
    from app.modules.provider_polling.adapters.binance_public_rest import BinancePublicRestPollingAdapter

    fixture = json.loads((Path(__file__).parents[1] / 'fixtures/binance_monitoring.json').read_text())
    monkeypatch.setattr('app.modules.provider_polling.adapters.binance_public_rest.fetch_json_payload',
                        lambda *args: fixture['klines'])
    result = await BinancePublicRestPollingAdapter().fetch_candles(ProviderPollingFetchRequest(
        provider='binance_public_rest', provider_symbol='BTCUSDT', timeframe=Timeframe.FIVE_MINUTES,
        start_time=None, end_time=None, limit=250, timeout_seconds=10, user_agent='test',
        binance_public_rest_base_url='https://example.invalid',
    ))
    assert [candle.is_final for candle in result.candles] == [True, False]
    assert result.candles[0].volume == Decimal('10.0000000001')
    event = BinanceLiveProvider().normalize_message(LiveProviderMessage(
        event_type=LiveFeedEventType.CANDLE_FINAL, payload_json=fixture['partial'],
    ))
    assert event.event_type == LiveFeedEventType.CANDLE_PARTIAL


def test_binance_rate_limit_retains_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    from email.message import Message
    from urllib.error import HTTPError

    from app.modules.provider_polling.adapters.base import ProviderPollingAdapterException
    from app.modules.provider_polling.adapters.binance_public_rest import fetch_json_payload

    headers = Message()
    headers['Retry-After'] = '120'

    def limited(*args: object, **kwargs: object) -> object:
        raise HTTPError('https://example.invalid', 429, 'rate limited', headers, None)

    monkeypatch.setattr('app.modules.provider_polling.adapters.binance_public_rest.urlopen', limited)
    with pytest.raises(ProviderPollingAdapterException) as captured:
        fetch_json_payload('https://example.invalid', 10, 'test')
    assert captured.value.retry_after_seconds == 120
