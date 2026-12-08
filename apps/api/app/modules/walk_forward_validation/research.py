from datetime import datetime
from decimal import Decimal

from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.walk_forward_validation.calculator import WalkForwardWindowRange

PARTITION_NAMES = ("development", "validation", "reserved_evaluation")


def research_partitions(request: ResearchExperimentCreate) -> tuple[WalkForwardWindowRange, ...]:
    bounds = (request.start_at, *request.partition_boundaries, request.end_at)
    return tuple(
        WalkForwardWindowRange(index, bounds[index], bounds[index + 1]) for index in range(3)
    )


def partition_for(at: datetime, request: ResearchExperimentCreate) -> WalkForwardWindowRange:
    for partition in research_partitions(request):
        if partition.window_start <= at < partition.window_end:
            return partition
    raise ValueError("Observation is outside chronological research partitions")


def temporal_stability(
    partitions: list[dict[str, object]], threshold: Decimal, measure: str = "continuation"
) -> dict[str, object]:
    values: list[Decimal] = []
    for partition in partitions:
        if partition.get("evidenceStatus") != "DESCRIPTIVE_SAMPLE":
            continue
        frequencies = partition.get("frequencies")
        continuation = frequencies.get(measure) if isinstance(frequencies, dict) else None
        frequency = (
            continuation.get("frequency")
            if isinstance(continuation, dict)
            and continuation.get("evidenceStatus") == "DESCRIPTIVE_SAMPLE"
            else None
        )
        if frequency is not None:
            values.append(Decimal(str(frequency)))
    spread = max(values) - min(values) if len(values) > 1 else None
    return {
        "comparedPartitions": len(values),
        "maximumFrequencyDifference": str(spread) if spread is not None else None,
        "materialChange": spread >= threshold if spread is not None else None,
        "status": "INSUFFICIENT_EVIDENCE" if spread is None else "DESCRIPTIVE_COMPARISON",
        "warning": "Chronological comparison only; reserved observations never optimize detector settings.",
    }
