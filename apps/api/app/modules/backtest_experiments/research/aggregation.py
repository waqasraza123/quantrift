import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.modules.backtest_experiments.research.features import (
    cohort_matches,
    dimension_values,
    read_values,
)
from app.modules.backtest_experiments.research.sampling import ObservationSampler
from app.modules.backtest_experiments.research.schemas import (
    ResearchExperimentCreate,
    STATISTICS_VERSION,
)
from app.modules.backtest_experiments.research.statistics import (
    binary_frequency,
    descriptive_statistics,
    sample_quality,
)
from app.modules.walk_forward_validation.research import (
    PARTITION_NAMES,
    partition_for,
    temporal_stability,
)

BINARY_MEASURES = (
    "continuation",
    "reversal",
    "range_maintained",
    "boundary_exceeded",
    "returned_toward_mean",
    "pattern_remained_active",
)
CONTINUOUS_MEASURES = (
    "changePct",
    "maximumUpwardPct",
    "maximumDownwardPct",
    "realizedVolatilityPct",
)


@dataclass(frozen=True)
class ResearchOutcomeRow:
    observation_id: UUID
    snapshot_id: UUID | None
    outcome_id: UUID | None
    observed_at: datetime
    outcome_end_at: datetime
    horizon_minutes: int
    features: dict[str, object]
    status: str
    exclusion_reason: str | None
    result: dict[str, object] | None
    outcome_version: str | None = None


@dataclass
class ResearchAccumulator:
    raw: int = 0
    selected: int = 0
    missing: int = 0
    eligible: int = 0
    overlap: int = 0
    dependent: bool = False
    cohort_raw: int = 0
    baseline_raw: int = 0
    exclusions: Counter[str] = field(default_factory=Counter)
    continuous: dict[str, list[Decimal]] = field(
        default_factory=lambda: {name: [] for name in CONTINUOUS_MEASURES}
    )
    binary: dict[str, list[bool | None]] = field(
        default_factory=lambda: {name: [] for name in BINARY_MEASURES}
    )
    symbols: Counter[str] = field(default_factory=Counter)
    months: Counter[str] = field(default_factory=Counter)

    def add_outcome(self, row: ResearchOutcomeRow, dependent: bool) -> None:
        if row.result is None:
            raise ValueError("Eligible outcomes require persisted measurements")
        measurements, classifications = (
            row.result.get("measurements"),
            row.result.get("classifications"),
        )
        if not isinstance(measurements, dict) or not isinstance(classifications, dict):
            raise ValueError("Outcome definition is incompatible with research statistics")
        self.eligible += 1
        self.dependent |= dependent
        self.symbols[str(row.features["symbol"])] += 1
        self.months[row.observed_at.strftime("%Y-%m")] += 1
        for name in CONTINUOUS_MEASURES:
            value = measurements.get(name)
            if value is None:
                raise ValueError("Eligible outcome is missing a required measurement")
            numeric = Decimal(str(value))
            if not numeric.is_finite():
                raise ValueError("Eligible outcome measurements must be finite")
            self.continuous[name].append(numeric)
        for name in BINARY_MEASURES:
            if name not in classifications:
                raise ValueError("Eligible outcome is missing a required classification")
            value = classifications.get(name)
            if value is not None and not isinstance(value, bool):
                raise ValueError("Binary classifications must be booleans or unavailable")
            self.binary[name].append(value)

    def summary(self, request: ResearchExperimentCreate) -> dict[str, object]:
        label = sample_quality(self.eligible, request.sample_requirements)
        frequencies = {
            name: binary_frequency(values, request.confidence_level, self.dependent)
            for name, values in self.binary.items()
        }
        for frequency in frequencies.values():
            frequency["evidenceStatus"] = (
                "INSUFFICIENT_EVIDENCE"
                if self.dependent
                or int(str(frequency["denominator"])) < request.sample_requirements.minimum
                else "DESCRIPTIVE_SAMPLE"
            )
        return {
            "rawObservationCount": self.raw,
            "selectedSampleCount": self.selected,
            "eligibleOutcomeCount": self.eligible,
            "missingOutcomeCount": self.missing,
            "excludedObservationCount": sum(self.exclusions.values()),
            "exclusionReasons": dict(sorted(self.exclusions.items())),
            "duplicateCount": self.exclusions["duplicate_logical_event"],
            "overlapCount": self.overlap,
            "retainedOverlappingObservations": self.dependent,
            "deduplicatedObservationCount": self.raw - self.exclusions["duplicate_logical_event"],
            "sampleQuality": label,
            "evidenceStatus": "INSUFFICIENT_EVIDENCE"
            if self.dependent or self.eligible < request.sample_requirements.minimum
            else "DESCRIPTIVE_SAMPLE",
            "returns": descriptive_statistics(self.continuous["changePct"]),
            "measurements": {
                name: descriptive_statistics(values) for name, values in self.continuous.items()
            },
            "frequencies": frequencies,
            "symbolConcentration": dict(sorted(self.symbols.items())),
            "monthConcentration": dict(sorted(self.months.items())),
        }


def comparison_stratum(row: ResearchOutcomeRow, request: ResearchExperimentCreate) -> str:
    dimensions = (
        "symbol",
        "source_id",
        "exchange",
        "market_type",
        "timeframes",
        "trend",
        "volatility",
        "configuration_version",
    )
    features = {name: row.features.get(name) for name in dimensions}
    features["partition"] = PARTITION_NAMES[partition_for(row.observed_at, request).window_index]
    return json.dumps(features, sort_keys=True)


def aggregate_research(
    rows: Iterable[ResearchOutcomeRow], request: ResearchExperimentCreate, max_cohorts: int
) -> dict[str, object]:
    groups: dict[tuple[str, int], ResearchAccumulator] = {}
    partitions: dict[tuple[str, int, int], ResearchAccumulator] = {}
    strata: dict[tuple[str, int, str], ResearchAccumulator] = {}
    baselines: dict[tuple[int, str], ResearchAccumulator] = {}
    regimes: dict[tuple[str, str, int], ResearchAccumulator] = {}
    populations: dict[int, ResearchAccumulator] = {}
    samplers: dict[tuple[int, bool], ObservationSampler] = {}
    dimensions_by_key: dict[str, dict[str, str]] = {}
    for row in rows:
        window = partition_for(row.observed_at, request)
        if row.horizon_minutes not in request.horizons_minutes:
            raise ValueError("Outcome horizon is outside the recorded dataset definition")
        if row.status == "eligible" and (
            row.outcome_end_at > window.window_end or row.outcome_end_at > request.data_cutoff_at
        ):
            raise ValueError("Eligible outcome crosses a chronological information boundary")
        if row.status == "eligible" and row.outcome_version != request.outcome_definition.identity:
            raise ValueError("Outcome definition versions cannot be mixed")
        population = populations.setdefault(row.horizon_minutes, ResearchAccumulator())
        population.raw += 1
        if row.features.get("quality") != "READY":
            population.exclusions[row.exclusion_reason or "data_quality"] += 1
            continue
        selected = cohort_matches(row.features, request)
        population.cohort_raw += int(selected)
        population.baseline_raw += int(not selected)
        dimensions = dimension_values(row.features, request.cohort_dimensions)
        key = json.dumps(dimensions, sort_keys=True)
        if selected:
            dimensions_by_key[key] = dimensions
            if len(dimensions_by_key) > max_cohorts:
                raise ValueError("Cohort fragmentation exceeds configured limit; narrow dimensions")
        target = (
            groups.setdefault((key, row.horizon_minutes), ResearchAccumulator())
            if selected
            else None
        )
        partition_index = partition_for(row.observed_at, request).window_index
        partition = (
            partitions.setdefault(
                (key, row.horizon_minutes, partition_index), ResearchAccumulator()
            )
            if selected
            else None
        )
        sampler = samplers.setdefault(
            (row.horizon_minutes, selected), ObservationSampler(request.sampling_policy)
        )
        event_ids = (
            [str(value) for value in read_values(row.features.get("logical_event_ids"))]
            if selected
            else []
        )
        accepted, reason, overlapping = sampler.select(
            f"{row.features['symbol_id']}:{row.features['source_id']}",
            event_ids,
            row.observed_at,
            row.outcome_end_at,
        )
        targets = [item for item in (target, partition) if item is not None]
        for item in targets:
            item.raw += 1
            item.overlap += int(overlapping)
        population.overlap += int(overlapping)
        if not accepted:
            population.exclusions[reason or "sampling"] += 1
            for item in targets:
                item.exclusions[reason or "sampling"] += 1
            continue
        if row.status != "eligible":
            missing = row.status == "insufficient_data"
            for item in [population, *targets]:
                item.selected += 1
                if missing:
                    item.missing += 1
                else:
                    item.exclusions[row.exclusion_reason or row.status] += 1
            continue
        population.selected += 1
        population.eligible += 1
        stratum = comparison_stratum(row, request)
        if selected:
            for item in targets:
                item.selected += 1
                item.add_outcome(row, overlapping)
            local = strata.setdefault((key, row.horizon_minutes, stratum), ResearchAccumulator())
            local.raw += 1
            local.selected += 1
            local.add_outcome(row, overlapping)
            for dimension in ("trend", "volatility", "day_of_week", "utc_session"):
                label = (
                    "|".join(str(value) for value in read_values(row.features.get(dimension)))
                    or "UNAVAILABLE"
                )
                item = regimes.setdefault(
                    (dimension, label, row.horizon_minutes), ResearchAccumulator()
                )
                item.raw += 1
                item.selected += 1
                item.add_outcome(row, overlapping)
        else:
            baseline = baselines.setdefault((row.horizon_minutes, stratum), ResearchAccumulator())
            baseline.raw += 1
            baseline.selected += 1
            baseline.add_outcome(row, overlapping)
        if len(strata) > max_cohorts * 8:
            raise ValueError("Comparable population fragmentation exceeds configured limit")
    cohorts = []
    for (key, horizon), state in sorted(groups.items()):
        temporal = [
            {
                "partition": PARTITION_NAMES[index],
                **partitions.get((key, horizon, index), ResearchAccumulator()).summary(request),
            }
            for index in range(3)
        ]
        cohorts.append(
            {
                "dimensions": dimensions_by_key[key],
                "horizonMinutes": horizon,
                **state.summary(request),
                "partitions": temporal,
                "temporalStability": {
                    measure: temporal_stability(temporal, request.stability_difference, measure)
                    for measure in BINARY_MEASURES
                },
            }
        )
    comparisons = []
    for (key, horizon, stratum), state in sorted(strata.items()):
        baseline = baselines.get((horizon, stratum), ResearchAccumulator())
        left, right = state.summary(request), baseline.summary(request)
        stratum_values = json.loads(stratum)
        comparable = all(
            value not in {None, "UNKNOWN", "UNAVAILABLE", ""} for value in stratum_values.values()
        )
        differences: dict[str, object] = {}
        left_frequencies, right_frequencies = left["frequencies"], right["frequencies"]
        if not isinstance(left_frequencies, dict) or not isinstance(right_frequencies, dict):
            raise ValueError("Frequency summary is invalid")
        for measure in BINARY_MEASURES:
            a, b = left_frequencies[measure], right_frequencies[measure]
            if isinstance(a, dict) and isinstance(b, dict):
                a_value, b_value = a.get("frequency"), b.get("frequency")
                differences[measure] = {
                    "cohort": a,
                    "baseline": b,
                    "differencePercentagePoints": str(
                        (Decimal(str(a_value)) - Decimal(str(b_value))) * 100
                    )
                    if a_value is not None and b_value is not None and comparable
                    else None,
                }
        comparisons.append(
            {
                "dimensions": dimensions_by_key[key],
                "horizonMinutes": horizon,
                "compatiblePopulation": stratum_values,
                "comparability": "MATCHED"
                if comparable and baseline.eligible
                else "INSUFFICIENT_EVIDENCE",
                "cohortSampleSize": state.eligible,
                "baselineSampleSize": baseline.eligible,
                "frequencies": differences,
                "warnings": [
                    "Required market context is unavailable; no matched comparison can be inferred."
                ]
                if not comparable
                else ["No compatible nonmatching baseline is available."]
                if not baseline.eligible
                else [
                    "Matched symbol/source, timeframe, configuration, trend, volatility, and chronological partition. Differences are descriptive; cross-population horizons may overlap and unmeasured or intraday conditions may differ."
                ],
            }
        )
    return {
        "version": STATISTICS_VERSION,
        "cohorts": cohorts,
        "populations": [
            {
                "horizonMinutes": horizon,
                "totalObservationCount": state.raw,
                "selectedCohortRawCount": state.cohort_raw,
                "baselineCandidateRawCount": state.baseline_raw,
                "eligibleOutcomeCount": state.eligible,
                "missingOutcomeCount": state.missing,
                "excludedObservationCount": sum(state.exclusions.values()),
                "exclusionReasons": dict(state.exclusions),
                "rawOverlapCount": state.overlap,
            }
            for horizon, state in sorted(populations.items())
        ],
        "baselineComparisons": comparisons,
        "regimeComparisons": [
            {
                "dimension": dimension,
                "value": value,
                "horizonMinutes": horizon,
                **state.summary(request),
            }
            for (dimension, value, horizon), state in sorted(regimes.items())
        ],
        "warnings": [
            "Historical frequencies are not guaranteed future probabilities.",
            "Wilson intervals are nominal binomial intervals; retained overlapping samples suppress interval bounds.",
            "Non-overlap does not establish independence. Serial dependence and cross-market correlation remain possible.",
            "Multiple exploratory cohorts increase selection risk. No optimization, significance claims, or normal-return assumption is used.",
            "Continuous uncertainty is described by dispersion and percentiles; bootstrap inference is not implemented.",
        ],
    }
