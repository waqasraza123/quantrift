from dataclasses import dataclass
from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.indicators.atr import calculate_true_ranges
from app.modules.indicators.ema import calculate_ema_series
from app.modules.indicators.macd import MomentumPoint, calculate_macd_series
from app.modules.indicators.ppo import calculate_ppo_series
from app.modules.indicators.rsi import calculate_rsi
from app.modules.indicators.statistics import (
    BollingerPoint,
    RollingStatistic,
    calculate_bollinger_series,
    calculate_rolling_statistics,
)
from app.modules.market_research.configuration import ResearchConfiguration


@dataclass(frozen=True)
class ResearchSeries:
    rsi: list[Decimal | None]
    macd: list[MomentumPoint]
    ppo: list[MomentumPoint]
    atr: list[Decimal | None]
    ema: dict[int, list[Decimal | None]]
    statistics: dict[int, list[RollingStatistic | None]]
    volume_statistics: list[RollingStatistic | None]
    relative_volume: list[Decimal | None]
    volume_z_score: list[Decimal | None]
    bollinger: list[BollingerPoint | None]

    def pivot_values(self, index: int) -> dict[str, Decimal | None]:
        return {
            "rsi": self.rsi[index],
            "macd_line": self.macd[index].line,
            "macd_histogram": self.macd[index].histogram,
            "ppo": self.ppo[index].line,
            "relative_volume": self.relative_volume[index],
            "atr": self.atr[index],
        }


def calculate_research_series(
    candles: list[Candle], config: ResearchConfiguration
) -> ResearchSeries:
    closes = [candle.close for candle in candles]
    atr = [
        stat.mean if stat else None
        for stat in calculate_rolling_statistics(
            list(calculate_true_ranges(candles)), config.atr_period
        )
    ]
    volumes = [candle.volume for candle in candles]
    volume_statistics = calculate_rolling_statistics(volumes, config.volume_window)
    relative: list[Decimal | None] = []
    z_scores: list[Decimal | None] = []
    for index, volume in enumerate(volumes):
        baseline = volume_statistics[index - 1] if index else None
        relative.append(
            volume / baseline.mean
            if volume is not None and baseline and baseline.mean > 0
            else None
        )
        z_scores.append(
            (volume - baseline.mean) / baseline.standard_deviation
            if volume is not None and baseline and baseline.standard_deviation > 0
            else None
        )
    periods = {*config.deviation_windows, config.reference_mean_period}
    return ResearchSeries(
        rsi=[
            calculate_rsi(closes[max(0, index - config.rsi_period) : index + 1], config.rsi_period)
            for index in range(len(closes))
        ],
        macd=calculate_macd_series(closes, config.macd_fast, config.macd_slow, config.macd_signal),
        ppo=calculate_ppo_series(closes, config.macd_fast, config.macd_slow, config.macd_signal),
        atr=atr,
        ema={
            period: calculate_ema_series(closes, period) for period in config.moving_average_periods
        },
        statistics={
            period: calculate_rolling_statistics(list(closes), period) for period in periods
        },
        volume_statistics=volume_statistics,
        relative_volume=relative,
        volume_z_score=z_scores,
        bollinger=calculate_bollinger_series(
            closes, config.bollinger_period, config.bollinger_multiplier
        ),
    )
