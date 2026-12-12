import asyncio
import time
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.futures_scanner.data import (
    InvalidMarketData,
    integer,
    object_map,
    parse_bars,
    select_universe,
)
from app.modules.futures_scanner.persistence import InputSeries, save_scan
from app.modules.futures_scanner.provider import FuturesProvider
from app.modules.futures_scanner.ranking import rank_market
from app.modules.futures_scanner.schemas import (
    Candidate,
    Exclusion,
    FuturesBar,
    FuturesMarket,
    Horizon,
    HorizonResult,
    RankingPolicy,
    ScanRequest,
    ScanResult,
)

HORIZON_FRAMES = {Horizon.INTRADAY: ("1h", "5m"), Horizon.SWING: ("4h", "1h")}
PROVIDER_CONCURRENCY = 8


class FuturesScanner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.policy = RankingPolicy.model_validate_json(settings.futures_scanner_policy_json)
        self.lock = asyncio.Lock()
        self.cooldown_until = 0.0

    async def scan(
        self, request: ScanRequest, session: AsyncSession, workspace_id: UUID
    ) -> ScanResult:
        if time.monotonic() < self.cooldown_until:
            raise AppError(
                503,
                "futures_provider_cooldown",
                "Binance Futures is cooling down. Try again later.",
            )
        if self.lock.locked():
            raise AppError(
                429, "futures_scanner_busy", "A Futures scan is running. Try again shortly."
            )
        async with self.lock, httpx.AsyncClient(
            base_url=self.settings.binance_futures_rest_base_url,
            timeout=self.settings.futures_scanner_request_timeout_seconds,
            limits=httpx.Limits(
                max_connections=PROVIDER_CONCURRENCY,
                max_keepalive_connections=PROVIDER_CONCURRENCY,
            ),
            follow_redirects=False,
            headers={"User-Agent": "QuantRift-FuturesScanner/1"},
        ) as client:
            provider = FuturesProvider(
                client, self.settings.futures_scanner_request_interval_seconds
            )
            try:
                result, series = await self.collect(provider, request)
                try:
                    async with asyncio.timeout(
                        self.settings.futures_scanner_storage_timeout_seconds
                    ):
                        stored = await save_scan(session, workspace_id, result, series)
                        await session.commit()
                        return stored
                except TimeoutError as exc:
                    await session.rollback()
                    raise AppError(
                        504,
                        "futures_storage_timeout",
                        "Saving Futures evidence timed out. No shortlist was published.",
                    ) from exc
                except BaseException:
                    await session.rollback()
                    raise
            except AppError:
                if provider.blocked:
                    self.cooldown_until = time.monotonic() + provider.cooldown_seconds
                raise
            except (InvalidMarketData, ValidationError) as exc:
                raise AppError(
                    502, "invalid_futures_data", "Binance Futures returned invalid market data."
                ) from exc

    async def collect(
        self, provider: FuturesProvider, request: ScanRequest
    ) -> tuple[ScanResult, InputSeries]:
        started = utc_now()
        cutoff = started
        markets: list[FuturesMarket] | None = None
        exclusions: list[Exclusion] = []
        eligible_count = liquid_count = 0
        horizons = list(HORIZON_FRAMES) if request.horizon == Horizon.BOTH else [request.horizon]
        candidates: dict[Horizon, list[Candidate]] = {horizon: [] for horizon in horizons}
        rejected: dict[Horizon, list[Exclusion]] = {horizon: [] for horizon in horizons}
        completed: set[str] = set()
        timed_out = False
        tasks: list[asyncio.Task[None]] = []
        input_series: InputSeries = {}
        try:
            async with asyncio.timeout(self.settings.futures_scanner_deadline_seconds):
                clock = object_map(await provider.get("/fapi/v1/time"))
                server_ms = integer(clock.get("serverTime"))
                if abs(server_ms / 1000 - utc_now().timestamp()) > 5:
                    raise AppError(
                        503,
                        "futures_clock_skew",
                        "Server clock differs from Binance; synchronize it before scanning.",
                    )
                cutoff = datetime.fromtimestamp(server_ms / 1000, tz=started.tzinfo)
                exchange = await provider.get("/fapi/v1/exchangeInfo")
                tickers = await provider.get("/fapi/v1/ticker/24hr")
                marks = await provider.get("/fapi/v1/premiumIndex")
                books = await provider.get("/fapi/v1/ticker/bookTicker")
                markets, eligible_count, liquid_count, exclusions = select_universe(
                    exchange,
                    tickers,
                    marks,
                    books,
                    request,
                    utc_now(),
                    self.settings.futures_scanner_quote_max_age_seconds,
                )
                semaphore = asyncio.Semaphore(PROVIDER_CONCURRENCY)
                frames = sorted(
                    {frame for horizon in horizons for frame in HORIZON_FRAMES[horizon]}
                )

                async def evaluate(market: FuturesMarket) -> None:
                    async with semaphore:
                        bars: dict[str, list[FuturesBar]] = {}
                        errors: dict[str, str] = {}
                        for frame in frames:
                            try:
                                payload = await provider.get(
                                    "/fapi/v1/klines",
                                    {
                                        "symbol": market.symbol,
                                        "interval": frame,
                                        "limit": self.policy.candle_count + 1,
                                        "endTime": server_ms - 1,
                                    },
                                )
                                bars[frame] = parse_bars(
                                    payload, frame, server_ms, self.policy.candle_count
                                )
                            except (InvalidMarketData, ValidationError):
                                errors[frame] = (
                                    "Invalid, gapped, stale or insufficient finalized candles"
                                )
                            except AppError as exc:
                                if provider.blocked:
                                    raise
                                errors[frame] = exc.message
                        for horizon in horizons:
                            context_frame, setup_frame = HORIZON_FRAMES[horizon]
                            if context_frame in errors or setup_frame in errors:
                                frame_error = errors.get(context_frame) or errors[setup_frame]
                                rejected[horizon].append(
                                    Exclusion(symbol=market.symbol, reason=frame_error)
                                )
                                continue
                            candidate, reason = rank_market(
                                market,
                                bars[context_frame],
                                bars[setup_frame],
                                self.policy,
                                request,
                            )
                            if candidate is not None:
                                candidates[horizon].append(candidate)
                            else:
                                rejected[horizon].append(
                                    Exclusion(
                                        symbol=market.symbol, reason=reason or "No qualifying setup"
                                    )
                                )
                        completed.add(market.symbol)
                        input_series[market.symbol] = bars

                tasks = [asyncio.create_task(evaluate(market)) for market in markets]
                await asyncio.gather(*tasks)
        except TimeoutError as exc:
            if markets is None:
                raise AppError(
                    504,
                    "futures_scan_timeout",
                    "Futures market discovery timed out. Try again later.",
                ) from exc
            timed_out = True
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
        assert markets is not None
        finished = utc_now()
        uncompleted = [market for market in markets if market.symbol not in completed]
        results: list[HorizonResult] = []
        for horizon in horizons:
            ranked = sorted(
                candidates[horizon],
                key=lambda candidate: (
                    -candidate.score,
                    -candidate.quote_volume_usdt,
                    candidate.symbol,
                ),
            )
            longs = [candidate for candidate in ranked if candidate.direction == "long"]
            shorts = [candidate for candidate in ranked if candidate.direction == "short"]
            results.append(
                HorizonResult(
                    horizon=horizon,
                    context_timeframe=HORIZON_FRAMES[horizon][0],
                    setup_timeframe=HORIZON_FRAMES[horizon][1],
                    evaluated_count=len(completed),
                    qualified_long_count=len(longs),
                    qualified_short_count=len(shorts),
                    longs=longs[: request.limit_per_side],
                    shorts=shorts[: request.limit_per_side],
                    exclusions=sorted(
                        rejected[horizon]
                        + [
                            Exclusion(
                                symbol=market.symbol,
                                reason="Scan deadline reached before evaluation completed",
                            )
                            for market in uncompleted
                        ],
                        key=lambda excluded: excluded.symbol,
                    ),
                )
            )
        warnings = [
            "Ranked within the selected liquidity-filtered Futures universe.",
            "Scores describe a versioned trend heuristic.",
            "Quotes and funding are live observations. "
            "Candle features use finalized bars at the scan cutoff.",
            "Funding intervals vary by contract. The scan uses Binance's reported rate.",
            "Fewer candidates are returned when fewer setups qualify. No orders are placed.",
            "Saved candle evidence covers the candidates shown in the shortlist.",
        ]
        if timed_out:
            warnings.append(
                "Partial scan: the deadline was reached. See exclusions for unevaluated contracts."
            )
        if not markets:
            warnings.append("No contracts passed the configured universe filters.")
        expires = finished + timedelta(seconds=self.settings.futures_scanner_result_ttl_seconds)
        if markets:
            expires = min(
                expires,
                min(market.market_data_at for market in markets)
                + timedelta(seconds=self.settings.futures_scanner_quote_max_age_seconds),
            )
        if expires <= finished:
            raise AppError(
                503,
                "futures_snapshot_expired",
                "Market quotes expired during the scan. Please retry.",
            )
        shortlist_series: InputSeries = {}
        for horizon_result in results:
            for candidate in (*horizon_result.longs, *horizon_result.shorts):
                windows = shortlist_series.setdefault(candidate.symbol, {})
                for frame in HORIZON_FRAMES[horizon_result.horizon]:
                    windows[frame] = input_series[candidate.symbol][frame]
        return ScanResult(
            scan_id=str(uuid4()),
            started_at=started,
            completed_at=finished,
            candle_cutoff_at=cutoff,
            expires_at=expires,
            request=request,
            policy=self.policy,
            eligible_contract_count=eligible_count,
            liquid_contract_count=liquid_count,
            selected_symbols=[market.symbol for market in markets],
            universe_exclusions=exclusions,
            results=results,
            warnings=warnings,
        ), shortlist_series
