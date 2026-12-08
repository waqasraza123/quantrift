import asyncio
import json
import time
from typing import cast

import httpx

from app.core.errors import AppError
from app.modules.futures_scanner.data import InvalidMarketData
from app.modules.provider_polling.adapters.binance_public_rest import retry_after_seconds


class FuturesProvider:
    def __init__(self, client: httpx.AsyncClient, request_interval: float) -> None:
        self.client = client
        self.request_interval = request_interval
        self.pacing = asyncio.Lock()
        self.next_request_at = 0.0
        self.blocked = False
        self.cooldown_seconds = 60

    async def get(self, path: str, params: dict[str, str | int] | None = None) -> object:
        async with self.pacing:
            if self.blocked:
                raise AppError(
                    503, "futures_provider_throttled", "Binance Futures is rate limited."
                )
            await asyncio.sleep(max(0, self.next_request_at - time.monotonic()))
            self.next_request_at = time.monotonic() + self.request_interval
        try:
            async with self.client.stream("GET", path, params=params) as response:
                if response.status_code in {418, 429}:
                    self.blocked = True
                    self.cooldown_seconds = max(
                        60, retry_after_seconds(response.headers.get("Retry-After"))
                    )
                    raise AppError(
                        503,
                        "futures_provider_throttled",
                        "Binance Futures requested a cooldown. Try again later.",
                    )
                if response.status_code in {403, 451}:
                    self.blocked = True
                    raise AppError(
                        503,
                        "futures_region_unavailable",
                        "Binance Futures market data is unavailable from this server region.",
                    )
                if response.status_code >= 300:
                    raise AppError(
                        502, "futures_provider_error", "Binance Futures data request failed."
                    )
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 8_000_000:
                        raise InvalidMarketData("Provider response exceeds the size limit")
                return cast(object, json.loads(body))
        except httpx.HTTPError as exc:
            raise AppError(
                502, "futures_provider_unavailable", "Unable to reach Binance Futures."
            ) from exc
        except (ValueError, UnicodeError) as exc:
            raise InvalidMarketData("Invalid Binance Futures response") from exc
