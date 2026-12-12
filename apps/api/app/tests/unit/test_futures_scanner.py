import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.futures_scanner.data import (
    TIMEFRAME_MS,
    InvalidMarketData,
    number,
    parse_bars,
    select_universe,
)
from app.modules.futures_scanner.intent import resolve_request
from app.modules.futures_scanner.persistence import fingerprint
from app.modules.futures_scanner.provider import FuturesProvider
from app.modules.futures_scanner.ranking import rank_market
from app.modules.futures_scanner.schemas import (
    FuturesBar,
    FuturesMarket,
    Horizon,
    RankingPolicy,
    ScanRequest,
)
from app.modules.futures_scanner.service import FuturesScanner

OBSERVED = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
QUESTION = "can i now ask this codebase to find me top 10 coins on binance futures for long and 10 for short candidates?"


def bars(timeframe: str = "5m", bearish: bool = False) -> list[FuturesBar]:
    interval = TIMEFRAME_MS[timeframe]
    boundary = int(OBSERVED.timestamp() * 1000) // interval * interval
    result = []
    for index in range(160):
        price = (
            Decimal(100) + Decimal(index) / 20 + (Decimal("0.3") if index % 2 else Decimal("-0.3"))
        )
        if bearish:
            price = 200 - price
        start = boundary - (160 - index) * interval
        result.append(
            FuturesBar(
                open_time_ms=start,
                close_time_ms=start + interval - 1,
                open=price,
                high=price + Decimal("0.2"),
                low=price - Decimal("0.2"),
                close=price,
                volume=Decimal(200 if index == 159 else 100),
            )
        )
    return result


def market(symbol: str = "BTCUSDT") -> FuturesMarket:
    return FuturesMarket(
        symbol=symbol,
        base_asset=symbol.removesuffix("USDT"),
        quote_volume_usdt=Decimal("20000000"),
        change_24h_percent=Decimal(2),
        mark_price=Decimal(108),
        funding_rate=Decimal("0.0001"),
        next_funding_at=OBSERVED + timedelta(hours=1),
        spread_bps=Decimal(1),
        market_data_at=OBSERVED,
    )


def quote_fixture() -> tuple[object, object, object, object]:
    now = int(OBSERVED.timestamp() * 1000)
    exchange = {
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "baseAsset": "BTC",
                "quoteAsset": "USDT",
                "marginAsset": "USDT",
                "contractType": "PERPETUAL",
                "status": "TRADING",
                "underlyingType": "COIN",
                "onboardDate": now - 30 * 86400000,
                "deliveryDate": 4133404800000,
            }
        ]
    }
    tickers = [
        {
            "symbol": "BTCUSDT",
            "quoteVolume": "20000000",
            "priceChangePercent": "2",
            "closeTime": now,
        }
    ]
    marks = [
        {
            "symbol": "BTCUSDT",
            "markPrice": "108",
            "lastFundingRate": "0.0001",
            "nextFundingTime": now + 3600000,
            "time": now,
        }
    ]
    books = [{"symbol": "BTCUSDT", "bidPrice": "107.99", "askPrice": "108.01", "time": now}]
    return exchange, tickers, marks, books


def test_exact_question_supports_both_horizons_and_bounded_counts() -> None:
    resolved = resolve_request(ScanRequest(question=QUESTION))
    assert resolved.horizon == Horizon.BOTH and resolved.limit_per_side == 10
    assert (
        resolve_request(ScanRequest(question=QUESTION[:-1] + " for swing")).horizon == Horizon.SWING
    )
    with pytest.raises(AppError, match="same count"):
        resolve_request(ScanRequest(question=QUESTION.replace("10 for short", "5 for short")))
    with pytest.raises(AppError, match="Use"):
        resolve_request(ScanRequest(question="Find 10 coins using Spot prices and place orders"))


@pytest.mark.parametrize("value", ["NaN", "Infinity", "1e100", "1e-100", None, True])
def test_malformed_numeric_fields_are_rejected(value: object) -> None:
    with pytest.raises(InvalidMarketData):
        number(value)


def test_universe_is_futures_only_and_requires_fresh_quotes() -> None:
    exchange, tickers, marks, books = quote_fixture()
    selected, eligible, liquid, exclusions = select_universe(
        exchange,
        tickers,
        marks,
        books,
        ScanRequest(),
        OBSERVED,
        120,
    )
    assert [item.symbol for item in selected] == ["BTCUSDT"]
    assert eligible == liquid == 1 and not exclusions
    selected, _, _, exclusions = select_universe(
        exchange,
        tickers,
        marks,
        books,
        ScanRequest(),
        OBSERVED + timedelta(minutes=3),
        120,
    )
    assert not selected and "Stale" in exclusions[0].reason
    assert isinstance(exchange, dict) and isinstance(exchange["symbols"], list)
    exchange["symbols"][0]["contractType"] = "CURRENT_QUARTER"
    assert select_universe(exchange, tickers, marks, books, ScanRequest(), OBSERVED, 120)[1] == 0


def test_candles_exclude_partial_bars_and_reject_gaps_duplicates_and_stale_data() -> None:
    original = bars()
    rows = [
        [
            bar.open_time_ms,
            str(bar.open),
            str(bar.high),
            str(bar.low),
            str(bar.close),
            str(bar.volume),
            bar.close_time_ms,
        ]
        for bar in original
    ]
    cutoff = int(OBSERVED.timestamp() * 1000)
    partial = [cutoff, "999", "999", "999", "999", "100", cutoff + TIMEFRAME_MS["5m"] - 1]
    assert parse_bars([*rows, partial], "5m", cutoff, 160) == original
    for invalid in (rows[:-1], [*rows[:80], *rows[81:]], [*rows, rows[-1]], list(reversed(rows))):
        with pytest.raises(InvalidMarketData):
            parse_bars(invalid, "5m", cutoff, 159)


@pytest.mark.parametrize("bearish,direction", [(False, "long"), (True, "short")])
def test_directional_ranking_is_symmetric_and_has_explainable_scores(
    bearish: bool, direction: str
) -> None:
    candidate, reason = rank_market(
        market(), bars("1h", bearish), bars("5m", bearish), RankingPolicy(), ScanRequest()
    )
    assert candidate is not None, reason
    assert candidate.direction == direction
    assert 0 <= candidate.score <= 100
    assert candidate.score == sum(candidate.score_components.values())
    assert candidate.setup_closed_at == OBSERVED
    assert candidate.context_closed_at == OBSERVED


def test_conflicting_context_and_setup_do_not_create_a_candidate() -> None:
    candidate, reason = rank_market(
        market(), bars("1h"), bars("5m", True), RankingPolicy(), ScanRequest()
    )
    assert candidate is None and reason
    with pytest.raises(ValidationError):
        RankingPolicy(trend_weight=Decimal(99))


def test_fingerprint_is_stable_across_database_decimal_scale() -> None:
    original = bars()
    scaled = [
        bar.model_copy(
            update={
                name: getattr(bar, name).quantize(Decimal("0.0000000001"))
                for name in ("open", "high", "low", "close", "volume")
            }
        )
        for bar in original
    ]
    assert fingerprint(original) == fingerprint(scaled)
    scaled[-1] = scaled[-1].model_copy(update={"volume": Decimal(201)})
    assert fingerprint(original) != fingerprint(scaled)


async def test_provider_respects_rate_limit_cooldown_and_never_retries() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, headers={"Retry-After": "180"})

    async with httpx.AsyncClient(
        base_url="https://fapi.binance.com", transport=httpx.MockTransport(handler)
    ) as client:
        provider = FuturesProvider(client, 0)
        for _ in range(2):
            with pytest.raises(AppError):
                await provider.get("/fapi/v1/klines")
        assert len(requests) == 1 and provider.cooldown_seconds == 180


async def test_both_horizons_reuse_hourly_bars_and_do_not_pad_lists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.modules.futures_scanner.service.utc_now", lambda: OBSERVED)
    calls: list[str] = []
    exchange, tickers, marks, books = quote_fixture()
    assert isinstance(exchange, dict)
    for rows in (exchange["symbols"], tickers, marks, books):
        assert isinstance(rows, list)
        rows.append({**rows[0], "symbol": "ETHUSDT"})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fapi/v1/klines":
            frame = request.url.params["interval"]
            calls.append(frame)
            payload: object = [
                [
                    bar.open_time_ms,
                    str(bar.open),
                    str(bar.high),
                    str(bar.low),
                    str(bar.close),
                    str(bar.volume),
                    bar.close_time_ms,
                ]
                for bar in bars(frame)
            ]
        else:
            payload = {
                "/fapi/v1/time": {"serverTime": int(OBSERVED.timestamp() * 1000)},
                "/fapi/v1/exchangeInfo": exchange,
                "/fapi/v1/ticker/24hr": tickers,
                "/fapi/v1/premiumIndex": marks,
                "/fapi/v1/ticker/bookTicker": books,
            }[request.url.path]
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(
        base_url="https://fapi.binance.com", transport=httpx.MockTransport(handler)
    ) as client:
        result, inputs = await FuturesScanner(Settings(_env_file=None)).collect(
            FuturesProvider(client, 0), ScanRequest(limit_per_side=1)
        )
    assert sorted(calls) == ["1h", "1h", "4h", "4h", "5m", "5m"]
    assert set(inputs) == {"BTCUSDT"}
    assert len(inputs["BTCUSDT"]) == 3
    assert len(result.results) == 2
    assert all(len(horizon.longs) == 1 and not horizon.shorts for horizon in result.results)
    assert all(horizon.evaluated_count == 2 for horizon in result.results)
    assert all(horizon.qualified_long_count == 2 for horizon in result.results)


async def test_deadline_returns_explicit_partial_coverage_and_cancels_pending_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.modules.futures_scanner.service.utc_now", lambda: OBSERVED)
    exchange, tickers, marks, books = quote_fixture()
    cancelled = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fapi/v1/klines":
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        payload = {
            "/fapi/v1/time": {"serverTime": int(OBSERVED.timestamp() * 1000)},
            "/fapi/v1/exchangeInfo": exchange,
            "/fapi/v1/ticker/24hr": tickers,
            "/fapi/v1/premiumIndex": marks,
            "/fapi/v1/ticker/bookTicker": books,
        }[request.url.path]
        return httpx.Response(200, json=payload)

    settings = Settings(_env_file=None).model_copy(
        update={"futures_scanner_deadline_seconds": 0.05}
    )
    async with httpx.AsyncClient(
        base_url="https://fapi.binance.com",
        transport=httpx.MockTransport(handler),
    ) as client:
        result, inputs = await FuturesScanner(settings).collect(
            FuturesProvider(client, 0), ScanRequest()
        )
    assert cancelled.is_set() and not inputs
    assert any("Partial scan" in warning for warning in result.warnings)
    assert all(
        horizon.evaluated_count == 0 and not horizon.longs and not horizon.shorts
        for horizon in result.results
    )
    assert all(horizon.exclusions[0].symbol == "BTCUSDT" for horizon in result.results)
