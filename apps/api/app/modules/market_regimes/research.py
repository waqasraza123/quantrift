from app.modules.market_regimes.classifier import MarketRegimeClassifier
from app.modules.market_regimes.models import TrendRegime
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.schemas import StructureObservation
from app.modules.market_research.series import ResearchSeries


def classify_research_regime(
    structure: StructureObservation,
    series: ResearchSeries,
    config: ResearchConfiguration,
) -> tuple[str, str, tuple[str, ...]]:
    feature_trend = {
        "UPTREND": TrendRegime.UPTREND,
        "DOWNTREND": TrendRegime.DOWNTREND,
        "RANGE": TrendRegime.SIDEWAYS,
        "TRANSITIONAL": TrendRegime.MIXED,
    }.get(structure.label, TrendRegime.UNCLEAR)
    fast, slow = series.ema[min(series.ema)][-1], series.ema[max(series.ema)][-1]
    atr = series.atr[-1]
    indicator_trend = TrendRegime.UNCLEAR
    if fast is not None and slow is not None and atr is not None:
        tolerance = atr * config.regime_ma_atr_tolerance
        indicator_trend = (
            TrendRegime.UPTREND
            if fast - slow > tolerance
            else TrendRegime.DOWNTREND
            if slow - fast > tolerance
            else TrendRegime.SIDEWAYS
        )
    warnings: list[dict[str, object]] = []
    trend, _ = MarketRegimeClassifier().resolve_trend(feature_trend, indicator_trend, warnings)
    baseline = series.atr[-1 - config.atr_period] if len(series.atr) > config.atr_period else None
    ratio = atr / baseline if atr is not None and baseline is not None and baseline > 0 else None
    volatility = (
        (
            "expanding"
            if ratio >= config.volatility_expansion
            else "compressed"
            if ratio <= config.volatility_compression
            else "normal"
        )
        if ratio is not None
        else "UNKNOWN"
    )
    label = {"unclear": "UNKNOWN", "mixed": "TRANSITIONAL", "sideways": "RANGE"}.get(
        trend.value, trend.value.upper()
    )
    return label, volatility.upper(), tuple(str(warning["message"]) for warning in warnings)
