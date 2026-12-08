from decimal import Decimal

from app.modules.candles.models import Candle
from app.modules.indicators.statistics import percentage_deviation
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.schemas import DeviationObservation, VolumeObservation
from app.modules.market_research.series import ResearchSeries


def describe_volume(
    candles: list[Candle],
    series: ResearchSeries,
    config: ResearchConfiguration,
    taker_buy_volume: Decimal | None = None,
) -> VolumeObservation:
    if taker_buy_volume is not None and (
        not taker_buy_volume.is_finite()
        or candles[-1].volume is None
        or not 0 <= taker_buy_volume <= candles[-1].volume
    ):
        raise ValueError("Invalid exchange-provided taker-buy volume")
    relative, z_score = series.relative_volume[-1], series.volume_z_score[-1]
    baseline = series.volume_statistics[-2] if len(candles) > 1 else None
    condition = (
        "climax_observation"
        if z_score is not None and z_score >= config.volume_climax_z
        else "expansion"
        if relative is not None and relative >= config.volume_expansion
        else "contraction"
        if relative is not None and relative <= config.volume_contraction
        else "normal"
        if relative is not None
        else "UNKNOWN"
    )
    return VolumeObservation(
        window=config.volume_window,
        timestamp=candles[-1].timestamp,
        total_volume=candles[-1].volume,
        rolling_average=baseline.mean if baseline else None,
        relative_volume=relative,
        z_score=z_score,
        condition=condition,
        taker_buy_volume=taker_buy_volume,
        trade_side_proxy_available=taker_buy_volume is not None,
    )


def describe_deviations(
    candles: list[Candle],
    series: ResearchSeries,
    config: ResearchConfiguration,
) -> DeviationObservation:
    close = candles[-1].close
    statistic = series.statistics[config.reference_mean_period][-1]
    previous = series.statistics[config.reference_mean_period][-2] if len(candles) > 1 else None
    mean = statistic.mean if statistic else None
    atr = series.atr[-1]
    normalized = (close - mean) / atr if mean is not None and atr is not None and atr > 0 else None
    previous_atr = series.atr[-2] if len(candles) > 1 else None
    previous_normalized = (
        (candles[-2].close - previous.mean) / previous_atr
        if previous and previous_atr is not None and previous_atr > 0
        else None
    )
    condition = (
        (
            "expanding"
            if abs(normalized) > abs(previous_normalized)
            else "contracting"
            if abs(normalized) < abs(previous_normalized)
            else "unchanged"
        )
        if normalized is not None and previous_normalized is not None
        else "UNKNOWN"
    )
    bands = series.bollinger[-1]
    z_scores: dict[str, Decimal | None] = {}
    for period in config.deviation_windows:
        latest_statistic = series.statistics[period][-1]
        z_scores[str(period)] = latest_statistic.z_score if latest_statistic else None
    return DeviationObservation(
        timestamp=candles[-1].timestamp,
        price_z_scores=z_scores,
        moving_average_deviation_pct={
            str(period): percentage_deviation(close, values[-1])
            for period, values in series.ema.items()
        },
        reference_mean=mean,
        atr_normalized_deviation=normalized,
        deviation_condition=condition,
        bollinger_middle=bands.middle if bands else None,
        bollinger_upper=bands.upper if bands else None,
        bollinger_lower=bands.lower if bands else None,
        bollinger_bandwidth=bands.bandwidth if bands else None,
        bollinger_percent_b=bands.percent_b if bands else None,
    )
