import hashlib
import json
from collections.abc import Callable
from decimal import Decimal
from threading import Event

from app.core.errors import AppError
from app.modules.candles.models import Candle
from app.modules.indicators.native import CALCULATION_VERSION
from app.modules.indicators.atr import calculate_true_ranges
from app.modules.indicators.ema import calculate_ema_series
from app.modules.indicators.native.cache import Bundle, CalculationCache, Series
from app.modules.indicators.native.rolling import average, recursive_average
from app.modules.indicators.statistics import calculate_rolling_statistics


class CalculationContext:
    def __init__(
        self,
        candles: list[Candle],
        identity: str,
        cache: CalculationCache,
        budget: int,
        stop: Event | None = None,
    ) -> None:
        self.candles, self.identity, self.cache, self.budget = candles, identity, cache, budget
        self.stop = stop
        self.hits = self.calculations = self.work = 0
        self.local: dict[str, Bundle] = {}

    def check_cancelled(self) -> None:
        if self.stop is not None and self.stop.is_set():
            raise AppError(
                499, "native_calculation_cancelled", "Historical calculation was cancelled."
            )

    def compute(
        self,
        name: str,
        parameters: tuple[object, ...],
        calculate: Callable[[], Bundle],
        factor: int = 1,
    ) -> Bundle:
        self.check_cancelled()
        key = hashlib.sha256(
            json.dumps(
                [CALCULATION_VERSION, self.identity, name, parameters],
                default=str,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        found = self.local.get(key)
        if found is not None:
            self.hits += 1
            return found
        self.work += len(self.candles) * factor
        if self.work > self.budget:
            raise AppError(
                422,
                "indicator_workload_exceeded",
                "Reduce the history, periods or indicator instances.",
            )
        found = self.cache.get(key)
        if found is not None:
            self.hits += 1
        else:
            found = calculate()
            self.check_cancelled()
            self.cache.put(key, found)
            self.calculations += 1
        self.local[key] = found
        return found

    def source(self, name: str) -> Series:
        def build() -> Bundle:
            fields = {
                "hl2": ("high", "low"),
                "hlc3": ("high", "low", "close"),
                "ohlc4": ("open", "high", "low", "close"),
            }.get(name, (name,))
            values: list[Decimal | None] = []
            for candle in self.candles:
                inputs = [getattr(candle, field) for field in fields]
                values.append(
                    None
                    if any(value is None for value in inputs)
                    else sum(inputs, Decimal(0)) / len(inputs)
                )
            return Bundle((("value", tuple(values)),))

        return self.compute("source", (name,), build).get()

    def smooth(
        self,
        values: Series,
        key: tuple[object, ...],
        period: int,
        method: str,
        initialization: str = "sma_seed",
    ) -> Series:
        return self.compute(
            "smooth",
            (*key, period, method, initialization),
            lambda: Bundle(
                (
                    (
                        "value",
                        average(values, period)
                        if method == "sma"
                        else recursive_average(values, period, method, initialization),
                    ),
                )
            ),
        ).get()

    def ema(
        self, period: int, source: str = "close", initialization: str = "first_value"
    ) -> Series:
        values = self.source(source)
        if initialization == "sma_seed" and all(value is not None for value in values):
            return self.compute(
                "ema",
                (period, source, initialization),
                lambda: Bundle(
                    (
                        (
                            "value",
                            tuple(
                                calculate_ema_series(
                                    [value for value in values if value is not None], period
                                )
                            ),
                        ),
                    )
                ),
            ).get()
        return self.smooth(values, ("source", source), period, "ema", initialization)

    def statistics(self, period: int, source: str = "close") -> Bundle:
        def build() -> Bundle:
            values = calculate_rolling_statistics(self.source(source), period)
            return Bundle(
                tuple(
                    (
                        name,
                        tuple(
                            getattr(item, attribute) if item is not None else None
                            for item in values
                        ),
                    )
                    for name, attribute in (
                        ("mean", "mean"),
                        ("deviation", "standard_deviation"),
                        ("zscore", "z_score"),
                    )
                )
            )

        return self.compute("statistics", (period, source), build)

    def true_range(self) -> Series:
        return self.compute(
            "true_range",
            (),
            lambda: Bundle((("value", tuple(calculate_true_ranges(self.candles))),)),
        ).get()

    def atr(self, period: int = 14, smoothing: str = "rma") -> Series:
        return self.smooth(self.true_range(), ("true_range",), period, smoothing)
