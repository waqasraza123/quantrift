from decimal import Decimal, localcontext
from statistics import NormalDist
from typing import NotRequired, TypedDict

from app.modules.backtest_experiments.research.schemas import SampleRequirements


class IntervalEstimate(TypedDict):
    lower: str | None
    upper: str | None
    level: str
    method: str
    status: str


class BinaryFrequency(TypedDict):
    successes: int
    denominator: int
    notApplicableCount: int
    frequency: str | None
    interval: IntervalEstimate
    evidenceStatus: NotRequired[str]


class DescriptiveDistribution(TypedDict):
    count: int
    mean: str | None
    median: str | None
    sampleStandardDeviation: str | None
    interquartileRange: str | None
    minimum: str | None
    maximum: str | None
    percentiles: dict[str, str | None]
    uncertainty: str


def percentile(values: list[Decimal], quantile: Decimal) -> Decimal | None:
    if not quantile.is_finite() or not 0 <= quantile <= 1:
        raise ValueError("Quantile must be between zero and one")
    if not values:
        return None
    ordered = sorted(values)
    position = quantile * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def descriptive_statistics(values: list[Decimal]) -> DescriptiveDistribution:
    if any(not value.is_finite() for value in values):
        raise ValueError("Statistics require finite measurements")
    with localcontext() as context:
        context.prec = 50
        size = len(values)
        mean = sum(values, Decimal(0)) / size if size else None
        deviation = (
            (sum(((value - mean) ** 2 for value in values), Decimal(0)) / (size - 1)).sqrt()
            if mean is not None and size > 1
            else None
        )
        q1, q3 = percentile(values, Decimal("0.25")), percentile(values, Decimal("0.75"))

        def serialized(value: Decimal | None) -> str | None:
            return str(value) if value is not None else None

        return {
            "count": size,
            "mean": serialized(mean),
            "median": serialized(percentile(values, Decimal("0.5"))),
            "sampleStandardDeviation": serialized(deviation),
            "interquartileRange": serialized(q3 - q1)
            if q1 is not None and q3 is not None
            else None,
            "minimum": serialized(min(values)) if values else None,
            "maximum": serialized(max(values)) if values else None,
            "percentiles": {
                str(level): serialized(percentile(values, Decimal(level) / 100))
                for level in (5, 25, 50, 75, 95)
            },
            "uncertainty": "Descriptive dispersion only; no normal-return assumption or mean confidence interval.",
        }


def wilson_interval(
    successes: int, denominator: int, confidence_level: Decimal
) -> IntervalEstimate:
    if (
        not confidence_level.is_finite()
        or not 0 <= successes <= denominator
        or not 0 < confidence_level < 1
    ):
        raise ValueError("Invalid binomial sample or confidence level")
    if denominator == 0:
        return {
            "lower": None,
            "upper": None,
            "level": str(confidence_level),
            "method": "wilson",
            "status": "INSUFFICIENT_EVIDENCE",
        }
    with localcontext() as context:
        context.prec = 50
        z = Decimal(str(NormalDist().inv_cdf(float((1 + confidence_level) / 2))))
        size = Decimal(denominator)
        proportion = Decimal(successes) / size
        divisor = 1 + z * z / size
        center = (proportion + z * z / (2 * size)) / divisor
        radius = (
            z * (proportion * (1 - proportion) / size + z * z / (4 * size * size)).sqrt() / divisor
        )
        return {
            "lower": str(max(Decimal(0), center - radius)),
            "upper": str(min(Decimal(1), center + radius)),
            "level": str(confidence_level),
            "method": "wilson",
            "status": "nominal_independence_assumption",
        }


def binary_frequency(
    values: list[bool | None], confidence_level: Decimal, dependent: bool = False
) -> BinaryFrequency:
    applicable = [value for value in values if value is not None]
    successes = sum(value is True for value in applicable)
    denominator = len(applicable)
    interval = wilson_interval(successes, denominator, confidence_level)
    if dependent and denominator:
        interval.update(
            {"lower": None, "upper": None, "status": "unavailable_dependent_observations"}
        )
    return {
        "successes": successes,
        "denominator": denominator,
        "notApplicableCount": len(values) - denominator,
        "frequency": str(Decimal(successes) / denominator) if denominator else None,
        "interval": interval,
    }


def sample_quality(size: int, requirements: SampleRequirements) -> str:
    if size < requirements.minimum:
        return "INSUFFICIENT_SAMPLE"
    if size < requirements.moderate:
        return "SMALL_SAMPLE"
    if size < requirements.large:
        return "MODERATE_SAMPLE"
    return "LARGE_SAMPLE"
