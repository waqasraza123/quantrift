from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid5
from typing import Any, cast

import pytest

from app.modules.backtest_experiments.research.aggregation import (
    ResearchOutcomeRow,
    aggregate_research as calculate_research,
)
from app.modules.backtest_experiments.research.features import (
    cohort_matches,
    session_labels,
    snapshot_features,
)
from app.modules.backtest_experiments.research.sampling import ObservationSampler
from app.modules.backtest_experiments.research.schemas import (
    ResearchExperimentCreate,
    SampleRequirements,
)
from app.modules.backtest_experiments.research.service import content_identity
from app.modules.backtest_experiments.research.statistics import (
    binary_frequency,
    descriptive_statistics,
    percentile,
    sample_quality,
    wilson_interval,
)
from app.modules.historical_cases.research import research_similarity
from app.modules.market_research.engine import MarketResearchEngine
from app.modules.market_research.schemas import StructureObservation
from app.modules.outcomes.research_statistics import (
    ResearchOutcomeDefinition,
    evaluate_statistical_outcomes,
)
from app.modules.walk_forward_validation.research import (
    partition_for,
    research_partitions,
    temporal_stability,
)
from app.tests.unit.test_market_research import (
    WORKSPACE,
    SYMBOL,
    SOURCE,
    OBSERVATION,
    candle_fixture,
    configuration,
    snapshot_fixture,
)

START = datetime(2026, 5, 1, tzinfo=UTC)


def aggregate_research(
    rows: Iterable[ResearchOutcomeRow], request: ResearchExperimentCreate, maximum: int
) -> dict[str, Any]:
    return cast(dict[str, Any], calculate_research(rows, request, maximum))


def experiment_request(**changes: object) -> ResearchExperimentCreate:
    return ResearchExperimentCreate.model_validate(
        {
            "workspace_id": WORKSPACE,
            "name": "Synthetic historical research",
            "series": [{"symbol_id": SYMBOL, "source_id": SOURCE}],
            "start_at": START,
            "end_at": START + timedelta(days=3),
            "data_cutoff_at": START + timedelta(days=4),
            "partition_boundaries": [START + timedelta(days=1), START + timedelta(days=2)],
            "research_configuration": configuration().model_dump(),
            "deviation_period": 3,
            "horizons_minutes": [15],
            "sample_requirements": {"minimum": 2, "moderate": 5, "large": 10},
            **changes,
        }
    )


def outcome_row(
    index: int,
    success: bool = True,
    pattern: str = "double_bottom",
    event: str | None = None,
    **changes: object,
) -> ResearchOutcomeRow:
    observed_at = START + timedelta(minutes=index * 15)
    features = {
        "symbol": "ETHUSDT",
        "symbol_id": str(SYMBOL),
        "source_id": str(SOURCE),
        "exchange": "binance",
        "market_type": "crypto",
        "timeframes": "1h/5m",
        "quality": "READY",
        "pattern_type": [pattern],
        "logical_event_ids": [event or f"event:{index}"],
        "trend": "UPTREND",
        "volatility": "NORMAL",
        "volume_condition": "normal",
        "rsi_condition": ["mid_range"],
        "macd_condition": ["positive_expansion"],
        "ppo_condition": ["positive_expansion"],
        "configuration_version": "research_config_v1:1",
        "day_of_week": "Friday",
        "utc_session": ["utc_00_08"],
        "price_z": "1",
    }
    result = {
        "measurements": {
            "changePct": "1" if success else "-1",
            "maximumUpwardPct": "2",
            "maximumDownwardPct": "-2",
            "realizedVolatilityPct": "0.5",
        },
        "classifications": {
            "continuation": success,
            "reversal": not success,
            "range_maintained": True,
            "boundary_exceeded": False,
            "returned_toward_mean": None,
            "pattern_remained_active": True,
        },
    }
    row = ResearchOutcomeRow(
        uuid5(WORKSPACE, f"observation:{index}"),
        uuid5(WORKSPACE, f"snapshot:{index}"),
        uuid5(WORKSPACE, f"outcome:{index}"),
        observed_at,
        observed_at + timedelta(minutes=15),
        15,
        features,
        "eligible",
        None,
        result,
        ResearchOutcomeDefinition().identity,
    )
    return replace(row, **changes)


def test_dataset_validation_and_multisymbol_identity() -> None:
    request = experiment_request()
    assert request.observations_per_series == 864
    second = uuid5(SYMBOL, "second")
    multi = experiment_request(
        series=[
            {"symbol_id": SYMBOL, "source_id": SOURCE},
            {"symbol_id": second, "source_id": SOURCE},
        ]
    )
    assert multi.total_observations == 1728
    assert content_identity(request.model_dump(mode="json")) == content_identity(
        request.model_dump(mode="json")
    )
    with pytest.raises(ValueError):
        experiment_request(series=[{"symbol_id": SYMBOL, "source_id": SOURCE}] * 2)
    with pytest.raises(ValueError):
        experiment_request(
            partition_boundaries=[START + timedelta(days=2), START + timedelta(days=1)]
        )
    with pytest.raises(ValueError):
        experiment_request(horizons_minutes=[7])
    with pytest.raises(ValueError):
        experiment_request(start_at=START.replace(tzinfo=None))
    with pytest.raises(ValueError):
        experiment_request(cohort_dimensions=["unsupported"])


def test_exact_descriptive_statistics_and_empty_values() -> None:
    values = [Decimal(1), Decimal(2), Decimal(3), Decimal(4)]
    result = descriptive_statistics(values)
    assert Decimal(str(result["mean"])) == Decimal("2.5")
    assert Decimal(str(result["median"])) == Decimal("2.5")
    assert Decimal(str(result["interquartileRange"])) == Decimal("1.5")
    assert abs(
        Decimal(str(result["sampleStandardDeviation"])) - Decimal("1.2909944487358056")
    ) < Decimal("1e-15")
    assert percentile(values, Decimal("0.25")) == Decimal("1.75")
    assert descriptive_statistics([])["mean"] is None
    assert descriptive_statistics([Decimal(3)])["sampleStandardDeviation"] is None
    assert percentile([], Decimal("0.5")) is None
    with pytest.raises(ValueError):
        descriptive_statistics([Decimal("NaN")])


def test_wilson_uses_real_denominators_and_small_sample_uncertainty() -> None:
    small = wilson_interval(6, 10, Decimal("0.95"))
    large = wilson_interval(600, 1000, Decimal("0.95"))
    assert Decimal("0.31") < Decimal(str(small["lower"])) < Decimal("0.32")
    assert Decimal("0.83") < Decimal(str(small["upper"])) < Decimal("0.84")
    assert Decimal(str(large["upper"])) - Decimal(str(large["lower"])) < Decimal("0.07")
    assert wilson_interval(0, 0, Decimal("0.95"))["lower"] is None
    result = binary_frequency([True] * 6 + [False] * 4 + [None] * 3, Decimal("0.95"))
    assert result["successes"] == 6 and result["denominator"] == 10
    assert result["notApplicableCount"] == 3 and Decimal(str(result["frequency"])) == Decimal("0.6")
    dependent = binary_frequency([True, False], Decimal("0.95"), dependent=True)
    assert dependent["interval"]["lower"] is None
    assert sample_quality(1, SampleRequirements()) == "INSUFFICIENT_SAMPLE"
    assert sample_quality(20, SampleRequirements()) == "SMALL_SAMPLE"
    assert sample_quality(100, SampleRequirements()) == "MODERATE_SAMPLE"
    assert sample_quality(500, SampleRequirements()) == "LARGE_SAMPLE"


def test_pattern_deduplication_and_nonoverlapping_sampling() -> None:
    sampler = ObservationSampler("non_overlapping")
    assert sampler.select("ETH", ["double-bottom"], START, START + timedelta(minutes=15)) == (
        True,
        None,
        False,
    )
    assert sampler.select(
        "ETH", ["double-bottom"], START + timedelta(minutes=5), START + timedelta(minutes=20)
    )[:2] == (False, "duplicate_logical_event")
    assert sampler.select(
        "ETH", ["new-event"], START + timedelta(minutes=10), START + timedelta(minutes=25)
    )[:2] == (False, "overlapping_horizon")
    assert sampler.select("SOL", ["new-event"], START, START + timedelta(minutes=15))[0]
    assert sampler.select(
        "ETH", ["third-event"], START + timedelta(minutes=15), START + timedelta(minutes=30)
    )[0]


def test_attractive_frequency_does_not_survive_duplicate_removal() -> None:
    rows = [
        outcome_row(index, success=index < 6, event="same-event" if index < 6 else None)
        for index in range(10)
    ]
    result = aggregate_research(rows, experiment_request(pattern_types=["double_bottom"]), 64)
    cohort = result["cohorts"][0]
    assert cohort["rawObservationCount"] == 10 and cohort["duplicateCount"] == 5
    assert cohort["eligibleOutcomeCount"] == 5
    assert cohort["frequencies"]["continuation"]["successes"] == 1
    assert Decimal(cohort["frequencies"]["continuation"]["frequency"]) == Decimal("0.2")


def test_overlap_is_reported_and_retained_overlap_suppresses_intervals() -> None:
    rows = [
        outcome_row(
            index,
            observed_at=START + timedelta(minutes=index * 5),
            outcome_end_at=START + timedelta(minutes=index * 5 + 15),
        )
        for index in range(4)
    ]
    result = aggregate_research(rows, experiment_request(sampling_policy="deduplicated"), 64)
    cohort = result["cohorts"][0]
    assert cohort["overlapCount"] == 3 and cohort["retainedOverlappingObservations"] is True
    assert cohort["frequencies"]["continuation"]["interval"]["upper"] is None


def test_missing_outcomes_and_partition_exclusions_are_not_neutral() -> None:
    rows = [
        outcome_row(0),
        outcome_row(1, status="insufficient_data", result=None, exclusion_reason="missing_future"),
        outcome_row(
            2, status="excluded", result=None, exclusion_reason="outcome_crosses_partition"
        ),
    ]
    result = aggregate_research(rows, experiment_request(), 64)
    cohort = result["cohorts"][0]
    assert cohort["eligibleOutcomeCount"] == 1 and cohort["missingOutcomeCount"] == 1
    assert cohort["excludedObservationCount"] == 1
    assert cohort["frequencies"]["continuation"]["denominator"] == 1
    assert cohort["evidenceStatus"] == "INSUFFICIENT_EVIDENCE"


def test_compatible_baseline_can_exceed_selected_cohort_frequency() -> None:
    request = experiment_request(pattern_types=["double_bottom"])
    rows = [outcome_row(index, success=index < 5) for index in range(10)]
    rows += [outcome_row(index, success=True, pattern="double_top") for index in range(10, 20)]
    result = aggregate_research(rows, request, 64)
    comparison = result["baselineComparisons"][0]
    assert comparison["comparability"] == "MATCHED"
    assert Decimal(comparison["frequencies"]["continuation"]["differencePercentagePoints"]) == -50
    incompatible = [
        replace(
            row,
            features={**row.features, "symbol": "SOLUSDT", "symbol_id": str(uuid5(SYMBOL, "SOL"))},
        )
        if index >= 10
        else row
        for index, row in enumerate(rows)
    ]
    unmatched = aggregate_research(incompatible, request, 64)["baselineComparisons"][0]
    assert unmatched["baselineSampleSize"] == 0
    assert unmatched["frequencies"]["continuation"]["differencePercentagePoints"] is None


def test_chronological_boundaries_and_stability_use_only_sufficient_partitions() -> None:
    request = experiment_request()
    windows = research_partitions(request)
    assert partition_for(windows[1].window_start, request).window_index == 1
    assert windows[0].window_end == windows[1].window_start
    enough = [
        {
            "evidenceStatus": "DESCRIPTIVE_SAMPLE",
            "frequencies": {
                "continuation": {"frequency": frequency, "evidenceStatus": "DESCRIPTIVE_SAMPLE"}
            },
        }
        for frequency in ("0.8", "0.5", "0.3")
    ]
    result = temporal_stability(enough, Decimal("0.15"))
    assert result["materialChange"] is True and Decimal(
        str(result["maximumFrequencyDifference"])
    ) == Decimal("0.5")
    assert temporal_stability([], Decimal("0.15"))["status"] == "INSUFFICIENT_EVIDENCE"


def test_sessions_handle_historical_dst_without_geographic_claims() -> None:
    request = experiment_request(
        sessions=[
            {
                "name": "local_clock_window",
                "timezone": "America/New_York",
                "start_minute": 540,
                "end_minute": 600,
            }
        ]
    )
    assert session_labels(datetime(2026, 1, 5, 14, 30, tzinfo=UTC), request) == [
        "local_clock_window"
    ]
    assert session_labels(datetime(2026, 7, 5, 13, 30, tzinfo=UTC), request) == [
        "local_clock_window"
    ]
    assert session_labels(datetime(2026, 7, 5, 14, 30, tzinfo=UTC), request) == [
        "outside_configured_sessions"
    ]


def test_case_similarity_does_not_accept_or_compare_future_outcomes() -> None:
    source = outcome_row(0).features
    a = {**source, "outcomes": {"future_return": "1000"}}
    b = {**source, "outcomes": {"future_return": "-1000"}}
    assert research_similarity(source, a) == research_similarity(source, b)
    assert (
        research_similarity(source, {**source, "trend": "DOWNTREND"}).score
        < research_similarity(source, source).score
    )


def test_research_features_are_snapshot_only_and_cohort_filters_are_explicit() -> None:
    snapshot = snapshot_fixture()
    request = experiment_request(
        cohort_filters=[{"dimension": "trend", "values": [snapshot.lower.trend]}]
    )
    features = snapshot_features(snapshot, {"exchange": "binance", "marketType": "crypto"}, request)
    assert cohort_matches(features, request)
    assert "outcomes" not in features and "future_return" not in features
    assert not cohort_matches({**features, "trend": "unavailable"}, request)


def test_statistical_outcomes_preserve_original_research_and_measure_separately() -> None:
    snapshot = snapshot_fixture()
    lower = snapshot.lower.model_copy(
        update={
            "reference_close": Decimal(110),
            "trend": "UPTREND",
            "structure": StructureObservation(range_low=Decimal(95), range_high=Decimal(115)),
            "deviations": snapshot.lower.deviations.model_copy(
                update={"reference_mean": Decimal(100)}
            ),
        }
    )
    snapshot = snapshot.model_copy(update={"lower": lower})
    preserved = snapshot.model_dump_json()
    future = candle_fixture([111, 112, 102])
    for index, row in enumerate(future):
        row.timestamp = OBSERVATION + timedelta(minutes=index * 5)
    result = cast(
        dict[str, Any], evaluate_statistical_outcomes(snapshot, future, ResearchOutcomeDefinition())
    )
    assert Decimal(result["measurements"]["changePct"]) < -7
    assert Decimal(result["measurements"]["maximumUpwardPct"]) > 2
    assert Decimal(result["measurements"]["realizedVolatilityPct"]) > 0
    assert result["classifications"]["reversal"] is True
    assert result["classifications"]["continuation"] is False
    assert result["classifications"]["returned_toward_mean"] is True
    assert result["classifications"]["range_maintained"] is True
    assert result["classifications"]["pattern_remained_active"] is None
    assert result["futureInputHash"] and result["version"].startswith("research_outcomes_v2:")
    assert snapshot.model_dump_json() == preserved
    future.pop(1)
    with pytest.raises(ValueError):
        evaluate_statistical_outcomes(snapshot, future, ResearchOutcomeDefinition())


def test_higher_frame_cache_is_scoped_and_preserves_identical_results() -> None:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    cache: dict[str, Any] = {}
    engine = MarketResearchEngine(frame_cache=cache)
    first = engine.build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=rows,
        configuration=configuration(),
    )
    repeated = engine.build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=rows,
        configuration=configuration(),
    )
    assert first.model_dump_json() == repeated.model_dump_json() and len(cache) == 2
    assert all(fact.available_at <= OBSERVATION for fact in repeated.supporting_evidence)


def test_aggregation_rejects_definition_mixing_and_cross_partition_horizons() -> None:
    with pytest.raises(ValueError, match="versions"):
        aggregate_research(
            [outcome_row(0, outcome_version="old-definition")], experiment_request(), 64
        )
    with pytest.raises(ValueError, match="boundary"):
        aggregate_research(
            [
                outcome_row(
                    0,
                    observed_at=START + timedelta(hours=23, minutes=55),
                    outcome_end_at=START + timedelta(days=1, minutes=10),
                )
            ],
            experiment_request(),
            64,
        )


def test_timezone_rules_are_recordable_and_utc_is_environment_independent() -> None:
    from app.modules.backtest_experiments.research.session_rules import timezone_fingerprints

    assert timezone_fingerprints(("UTC", "UTC")) == {"UTC": "fixed_utc"}
    regional = timezone_fingerprints(("America/New_York",))
    assert len(regional["America/New_York"]) == 64
    with pytest.raises(ValueError):
        experiment_request(
            sessions=[
                {"name": "bad", "timezone": "../private", "start_minute": 0, "end_minute": 60}
            ]
        )
