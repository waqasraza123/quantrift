import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import cast

from app.modules.futures_scanner.schemas import Exclusion, FuturesBar, FuturesMarket, ScanRequest

TIMEFRAME_MS = {"5m": 300_000, "1h": 3_600_000, "4h": 14_400_000}


class InvalidMarketData(ValueError):
    pass


def object_map(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise InvalidMarketData("Malformed provider object")
    return cast(dict[str, object], value)


def number(value: object) -> Decimal:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise InvalidMarketData("Missing numeric provider field")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise InvalidMarketData("Invalid numeric provider field") from exc
    if (
        not result.is_finite()
        or abs(result) > Decimal("1e24")
        or (result != 0 and result.adjusted() < -24)
    ):
        raise InvalidMarketData("Non-finite or out-of-range provider field")
    return result


def integer(value: object) -> int:
    result = number(value)
    if result != result.to_integral_value():
        raise InvalidMarketData("Expected integer provider field")
    return int(result)


def timestamp(value: object) -> datetime:
    milliseconds = integer(value)
    if not 0 < milliseconds < 32_503_680_000_000:
        raise InvalidMarketData("Invalid provider timestamp")
    return datetime.fromtimestamp(milliseconds / 1000, tz=UTC)


def index_symbols(payload: object) -> dict[str, dict[str, object]]:
    if not isinstance(payload, list):
        raise InvalidMarketData("Expected a list of provider symbols")
    result: dict[str, dict[str, object]] = {}
    for item in payload:
        row = object_map(item)
        symbol = row.get("symbol")
        if not isinstance(symbol, str) or symbol in result:
            raise InvalidMarketData("Missing or duplicate provider symbol")
        result[symbol] = row
    return result


def select_universe(
    exchange: object,
    tickers: object,
    marks: object,
    books: object,
    request: ScanRequest,
    now: datetime,
    max_age_seconds: int,
) -> tuple[list[FuturesMarket], int, int, list[Exclusion]]:
    contracts = index_symbols(object_map(exchange).get("symbols"))
    ticker_map, mark_map, book_map = (index_symbols(payload) for payload in (tickers, marks, books))
    eligible_count = 0
    markets: list[FuturesMarket] = []
    exclusions: list[Exclusion] = []
    for symbol, contract in sorted(contracts.items()):
        if not (
            contract.get("status") == "TRADING"
            and contract.get("contractType") == "PERPETUAL"
            and contract.get("quoteAsset") == "USDT"
            and contract.get("marginAsset") == "USDT"
            and contract.get("underlyingType") == "COIN"
            and re.fullmatch(r"[A-Z0-9]{2,26}USDT", symbol)
        ):
            continue
        eligible_count += 1
        try:
            if (
                now - timestamp(contract.get("onboardDate"))
            ).total_seconds() < request.min_listing_days * 86400:
                raise InvalidMarketData("Contract is too recently listed")
            if timestamp(contract.get("deliveryDate")) <= now:
                raise InvalidMarketData("Contract has reached its delivery date")
            ticker, mark, book = ticker_map[symbol], mark_map[symbol], book_map[symbol]
            observed = [
                timestamp(ticker.get("closeTime")),
                timestamp(mark.get("time")),
                timestamp(book.get("time")),
            ]
            if any(
                not -5 <= (now - event).total_seconds() <= max_age_seconds for event in observed
            ):
                raise InvalidMarketData("Stale or future market quote")
            volume = number(ticker.get("quoteVolume"))
            if volume < request.min_quote_volume_usdt or volume <= 0:
                raise InvalidMarketData("Below the 24h USDT volume filter")
            bid, ask, mark_price = (
                number(book.get("bidPrice")),
                number(book.get("askPrice")),
                number(mark.get("markPrice")),
            )
            if bid <= 0 or ask < bid or mark_price <= 0:
                raise InvalidMarketData("Invalid bid, ask or mark price")
            spread = (ask - bid) / ((ask + bid) / 2) * 10000
            if spread > request.max_spread_bps:
                raise InvalidMarketData("Spread exceeds the configured limit")
            funding = number(mark.get("lastFundingRate"))
            if abs(funding) > request.max_abs_funding_rate:
                raise InvalidMarketData("Funding exceeds the configured limit")
            base_asset = contract.get("baseAsset")
            if not isinstance(base_asset, str) or not base_asset:
                raise InvalidMarketData("Missing contract base asset")
            next_funding_at = timestamp(mark.get("nextFundingTime"))
            if next_funding_at <= now:
                raise InvalidMarketData("Funding schedule is stale")
            markets.append(
                FuturesMarket(
                    symbol=symbol,
                    base_asset=base_asset,
                    quote_volume_usdt=volume,
                    change_24h_percent=number(ticker.get("priceChangePercent")),
                    mark_price=mark_price,
                    funding_rate=funding,
                    next_funding_at=next_funding_at,
                    spread_bps=spread,
                    market_data_at=min(observed),
                )
            )
        except (InvalidMarketData, KeyError) as exc:
            reason = str(exc) if isinstance(exc, InvalidMarketData) else "Missing market quote"
            exclusions.append(Exclusion(symbol=symbol, reason=reason))
    markets.sort(key=lambda market: (-market.quote_volume_usdt, market.symbol))
    liquid_count = len(markets)
    exclusions.extend(
        Exclusion(symbol=market.symbol, reason="Outside the liquidity-ranked universe cap")
        for market in markets[request.universe_limit :]
    )
    return markets[: request.universe_limit], eligible_count, liquid_count, exclusions


def parse_bars(payload: object, timeframe: str, cutoff_ms: int, count: int) -> list[FuturesBar]:
    if not isinstance(payload, list):
        raise InvalidMarketData("Malformed candle response")
    interval = TIMEFRAME_MS[timeframe]
    bars: list[FuturesBar] = []
    for item in payload:
        if not isinstance(item, list) or len(item) < 7:
            raise InvalidMarketData("Malformed candle row")
        start, end = integer(item[0]), integer(item[6])
        if end >= cutoff_ms:
            continue
        if start % interval or end != start + interval - 1:
            raise InvalidMarketData("Misaligned candle interval")
        bars.append(
            FuturesBar(
                open_time_ms=start,
                close_time_ms=end,
                open=number(item[1]),
                high=number(item[2]),
                low=number(item[3]),
                close=number(item[4]),
                volume=number(item[5]),
            )
        )
    if len(bars) < count:
        raise InvalidMarketData("Insufficient finalized candle history")
    if any(
        current.open_time_ms - previous.open_time_ms != interval
        for previous, current in zip(bars, bars[1:], strict=False)
    ):
        raise InvalidMarketData("Gapped, duplicate or unordered candles")
    if bars[-1].open_time_ms != (cutoff_ms // interval - 1) * interval:
        raise InvalidMarketData("Latest finalized candle is missing")
    return bars[-count:]
