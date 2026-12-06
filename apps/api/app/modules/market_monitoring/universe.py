import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

from app.config import Settings
from app.modules.market_monitoring.schemas import MonitoringSettings
from app.modules.provider_polling.adapters.binance_public_rest import fetch_json_payload


def resolve_universe(
    exchange: object, tickers: object, settings: MonitoringSettings,
) -> list[dict[str, Any]]:
    if not isinstance(exchange, dict) or not isinstance(exchange.get('symbols'), list):
        raise ValueError('Invalid Binance exchange information')
    if not isinstance(tickers, list):
        raise ValueError('Invalid Binance ticker response')
    volumes: dict[str, Decimal] = {}
    for ticker in tickers:
        try:
            volume = Decimal(str(ticker['quoteVolume']))
            if volume.is_finite() and volume >= 0:
                volumes[str(ticker['symbol'])] = volume
        except (KeyError, TypeError, InvalidOperation):
            continue
    base_assets = {str(item.get('baseAsset', '')) for item in exchange['symbols']
                   if isinstance(item, dict)}
    eligible = []
    for item in exchange['symbols']:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get('symbol', ''))
        base = str(item.get('baseAsset', ''))
        if (item.get('status') != 'TRADING' or item.get('quoteAsset') != 'USDT'
                or item.get('isSpotTradingAllowed') is not True
                or base in settings.stable_assets
                or any(base.endswith(suffix) and base[:-len(suffix)] in base_assets
                       for suffix in settings.leveraged_suffixes)
                or symbol in settings.exclude_symbols):
            continue
        volume = volumes.get(symbol, Decimal(0))
        if settings.mode == 'manual':
            if symbol not in settings.symbols:
                continue
        elif volume < settings.min_quote_volume and symbol not in settings.include_symbols:
            continue
        eligible.append({**item, 'quoteVolume': str(volume)})
    eligible.sort(key=lambda item: (
        item['symbol'] not in settings.include_symbols,
        -Decimal(item['quoteVolume']), item['symbol'],
    ))
    return eligible[:settings.max_symbols]


async def fetch_universe(settings: Settings, selection: MonitoringSettings) -> list[dict[str, Any]]:
    base = settings.binance_public_rest_base_url.rstrip('/')
    exchange = await asyncio.to_thread(fetch_json_payload, f'{base}/api/v3/exchangeInfo',
                                      settings.provider_polling_timeout_seconds,
                                      settings.provider_polling_user_agent)
    await asyncio.sleep(settings.binance_monitoring_rest_interval_seconds)
    tickers = await asyncio.to_thread(fetch_json_payload, f'{base}/api/v3/ticker/24hr',
                                     settings.provider_polling_timeout_seconds,
                                     settings.provider_polling_user_agent)
    return resolve_universe(exchange, tickers, selection)
