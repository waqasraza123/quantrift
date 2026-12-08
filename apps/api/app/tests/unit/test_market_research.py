from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

import pytest

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.indicators.macd import calculate_macd, calculate_macd_series
from app.modules.indicators.ppo import calculate_ppo_series
from app.modules.indicators.rsi import calculate_rsi
from app.modules.indicators.statistics import (
    calculate_bollinger_series,
    calculate_rolling_statistics,
    percentage_deviation,
)
from app.modules.market_monitoring.quality import latest_closed
from app.modules.market_regimes.research import classify_research_regime
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.divergences import classify_divergence, detect_divergences
from app.modules.market_research.engine import MarketResearchEngine
from app.modules.market_research.evidence import candle_reference
from app.modules.market_research.hypotheses import build_hypotheses
from app.modules.market_research.measurements import describe_deviations, describe_volume
from app.modules.market_research.momentum import (
    describe_oscillator,
    describe_rsi,
    histogram_condition,
)
from app.modules.market_research.patterns import detect_boundary_breaks, detect_double_structures
from app.modules.market_research.schemas import ResearchSnapshot, SwingObservation
from app.modules.market_research.series import calculate_research_series
from app.modules.market_research.structure import detect_structure

WORKSPACE = uuid5(NAMESPACE_URL, "research-workspace")
SYMBOL = uuid5(NAMESPACE_URL, "research-symbol")
SOURCE = uuid5(NAMESPACE_URL, "research-source")
OBSERVATION = datetime(2026, 5, 10, 10, 35, tzinfo=UTC)


def configuration(**changes: object) -> ResearchConfiguration:
    return ResearchConfiguration.model_validate(
        {
            "candle_window": 40,
            "swing_left": 1,
            "swing_right": 1,
            "rsi_period": 2,
            "macd_fast": 2,
            "macd_slow": 3,
            "macd_signal": 2,
            "atr_period": 2,
            "volume_window": 3,
            "deviation_windows": [3, 5, 10],
            "moving_average_periods": [2, 3, 5],
            "reference_mean_period": 3,
            "bollinger_period": 3,
            "min_swing_separation": 2,
            "max_swing_separation": 12,
            "pattern_expiry_bars": 5,
            **changes,
        }
    )


def candle_fixture(
    closes: Sequence[int | str],
    timeframe: str = "5m",
    volume: str | None = "10",
) -> list[Candle]:
    duration = timeframe_duration(Timeframe(timeframe))
    end = latest_closed(OBSERVATION, timeframe)
    start = end - duration * (len(closes) - 1)
    result = []
    for index, value in enumerate(closes):
        close = Decimal(value)
        stamp = start + index * duration
        result.append(
            Candle(
                id=uuid5(NAMESPACE_URL, f"{timeframe}:{stamp.isoformat()}"),
                workspace_id=WORKSPACE,
                symbol_id=SYMBOL,
                source_id=SOURCE,
                timeframe=timeframe,
                timestamp=stamp,
                open=close,
                high=close + 1,
                low=max(Decimal("0.1"), close - 1),
                close=close,
                volume=Decimal(volume) if volume is not None else None,
                is_final=True,
            )
        )
    return result


def snapshot_fixture(rows: list[Candle] | None = None, **changes: object) -> ResearchSnapshot:
    return MarketResearchEngine().build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        symbol="ETHUSDT",
        observation_at=OBSERVATION,
        candles=rows
        if rows is not None
        else [
            *candle_fixture([100] * 40),
            *candle_fixture([100] * 40, "1h"),
        ],
        configuration=configuration(**changes),
    )


@pytest.mark.parametrize(
    "prices,expected",
    [
        ([100, 106, 102, 108, 104, 110, 106], "UPTREND"),
        ([110, 104, 108, 102, 106, 100, 104], "DOWNTREND"),
    ],
)
def test_confirmed_swing_structure(prices: list[int], expected: str) -> None:
    rows = candle_fixture(prices)
    config = configuration(price_atr_tolerance="0", price_fraction_tolerance="0")
    structure = detect_structure(rows, calculate_research_series(rows, config), config)
    assert structure.label == expected
    assert all(
        swing.confirmation_candle is not None
        for swing in structure.swings
        if swing.status == "confirmed"
    )


@pytest.mark.parametrize(
    "prices,relation",
    [
        ([100, 105, 101, "105.05", 102], "equal_high"),
        ([105, 100, 106, "100.05", 107], "equal_low"),
    ],
)
def test_volatility_adjusted_equal_pivots(prices: list[int | str], relation: str) -> None:
    rows = candle_fixture(prices)
    config = configuration(price_atr_tolerance="0.2", price_fraction_tolerance="0")
    structure = detect_structure(rows, calculate_research_series(rows, config), config)
    assert relation in {swing.relation for swing in structure.swings if swing.status == "confirmed"}


def test_equal_pivot_tolerance_does_not_match_materially_different_highs() -> None:
    rows = candle_fixture([100, 105, 101, 111, 103])
    config = configuration(price_atr_tolerance="0.1", price_fraction_tolerance="0")
    structure = detect_structure(rows, calculate_research_series(rows, config), config)
    assert "higher_high" in {swing.relation for swing in structure.swings}
    assert "equal_high" not in {swing.relation for swing in structure.swings}


def test_swing_confirmation_is_only_available_at_confirmation_close() -> None:
    rows = candle_fixture([100, 103, 105, 104, 102])
    config = configuration(swing_right=2)
    before = detect_structure(rows[:4], calculate_research_series(rows[:4], config), config)
    earlier = next(point for point in before.swings if point.index == 2 and point.kind == "high")
    assert earlier.status == "provisional" and earlier.confirmed_at is None
    after = detect_structure(rows, calculate_research_series(rows, config), config)
    confirmed = next(point for point in after.swings if point.id == earlier.id)
    assert confirmed.status == "confirmed"
    assert confirmed.occurred_at == rows[2].timestamp
    assert confirmed.confirmed_at == rows[4].timestamp + timedelta(minutes=5)
    assert earlier.status == "provisional"


def test_invalidated_provisional_swing_is_retained_with_observation_time() -> None:
    rows = candle_fixture([100, 105, 104, 107])
    config = configuration(swing_right=2)
    structure = detect_structure(rows, calculate_research_series(rows, config), config)
    point = next(item for item in structure.swings if item.index == 1 and item.kind == "high")
    assert point.status == "invalidated"
    assert point.invalidated_at == rows[3].timestamp + timedelta(minutes=5)
    assert point.confirmed_at is None


def pivot_pair(
    side: str,
    first_price: str,
    second_price: str,
    oscillator: str = "rsi",
    first_value: str = "10",
    second_value: str = "20",
) -> tuple[list[Candle], tuple[SwingObservation, SwingObservation]]:
    rows = candle_fixture([120 if side == "low" else 80] * 12)
    points = []
    for index, price, value in [(3, first_price, first_value), (7, second_price, second_value)]:
        level = Decimal(price)
        rows[index].open = rows[index].close = level + 1 if side == "low" else level - 1
        rows[index].low = level if side == "low" else level - 2
        rows[index].high = level + 2 if side == "low" else level
        confirmation = candle_reference(rows[index + 1])
        points.append(
            SwingObservation(
                id=f"{side}:{index}",
                kind="low" if side == "low" else "high",
                index=index,
                price=level,
                occurred_at=rows[index].timestamp,
                confirmed_at=confirmation.available_at,
                available_at=confirmation.available_at,
                status="confirmed",
                candle=candle_reference(rows[index]),
                confirmation_candle=confirmation,
                tolerance=Decimal("0.1"),
                indicators={
                    oscillator: Decimal(value),
                    "atr": Decimal(1),
                    "relative_volume": Decimal(2),
                },
            )
        )
    return rows, (points[0], points[1])


@pytest.mark.parametrize(
    "side,p1,p2,o1,o2,kind",
    [
        ("low", "100", "90", "10", "20", "regular_bullish_divergence"),
        ("high", "100", "110", "70", "60", "regular_bearish_divergence"),
        ("low", "90", "100", "40", "30", "hidden_bullish_divergence"),
        ("high", "110", "100", "50", "60", "hidden_bearish_divergence"),
        ("low", "100", "100.05", "20", "10", "equal_low_momentum_disagreement"),
        ("high", "100", "100.05", "60", "70", "equal_high_momentum_disagreement"),
    ],
)
@pytest.mark.parametrize("oscillator", ["rsi", "macd_line", "macd_histogram", "ppo"])
def test_corresponding_divergence_and_disagreement_classifications(
    side: str,
    p1: str,
    p2: str,
    o1: str,
    o2: str,
    kind: str,
    oscillator: str,
) -> None:
    rows, pivots = pivot_pair(side, p1, p2, oscillator, o1, o2)
    patterns, facts = detect_divergences(rows[:9], pivots, configuration())
    assert [pattern.kind for pattern in patterns] == [kind]
    assert patterns[0].first_observable_at == pivots[1].confirmed_at
    assert patterns[0].pivots == pivots
    assert {ref.candle_id for ref in facts[0].references}.issuperset({rows[3].id, rows[7].id})


@pytest.mark.parametrize(
    "side,price_delta,osc_delta",
    [
        ("low", "0.01", "5"),
        ("high", "0.01", "-5"),
        ("low", "-5", "-5"),
        ("high", "5", "5"),
        ("low", "-5", "0.01"),
    ],
)
def test_superficial_relationships_do_not_become_divergences(
    side: str,
    price_delta: str,
    osc_delta: str,
) -> None:
    assert (
        classify_divergence(
            side, Decimal(price_delta), Decimal(osc_delta), Decimal("0.1"), Decimal("1")
        )
        is None
    )


def test_rsi_and_macd_remain_independent_and_record_contradiction() -> None:
    rows, (first, second) = pivot_pair("low", "100", "90")
    first = first.model_copy(
        update={"indicators": {**first.indicators, "macd_line": Decimal("-1")}}
    )
    second = second.model_copy(
        update={"indicators": {**second.indicators, "macd_line": Decimal("-2")}}
    )
    patterns, facts = detect_divergences(rows[:9], (first, second), configuration())
    assert any(pattern.oscillator == "rsi" for pattern in patterns)
    assert not any(pattern.oscillator == "macd_line" for pattern in patterns)
    assert any(fact.kind == "contradiction" for fact in facts)


def test_divergence_separation_confirmation_and_expiry() -> None:
    rows, pivots = pivot_pair("low", "100", "90")
    assert detect_divergences(rows, pivots, configuration(min_swing_separation=5))[0] == []
    provisional = pivots[1].model_copy(
        update={
            "status": "provisional",
            "confirmed_at": None,
            "confirmation_candle": None,
            "available_at": pivots[1].candle.available_at,
        }
    )
    assert detect_divergences(rows[:8], (pivots[0], provisional), configuration())[0] == []
    pending = detect_divergences(
        rows[:8], (pivots[0], provisional), configuration(require_confirmed_swings=False)
    )[0]
    assert pending[0].status == "provisional"
    extended = rows + candle_fixture([120] * 20)
    for index, row in enumerate(extended):
        row.timestamp = rows[0].timestamp + timedelta(minutes=5 * index)
        if index >= len(rows):
            row.id = uuid5(NAMESPACE_URL, f"extended:{index}")
    expired = detect_divergences(extended, pivots, configuration())[0]
    assert expired[0].status == "expired"


@pytest.mark.parametrize(
    "previous,current,expected",
    [
        ("1", "2", "positive_expansion"),
        ("2", "1", "positive_contraction"),
        ("-1", "-2", "negative_expansion"),
        ("-2", "-1", "negative_contraction"),
    ],
)
def test_macd_histogram_dimensions(previous: str, current: str, expected: str) -> None:
    assert histogram_condition(Decimal(previous), Decimal(current)) == expected


def test_ppo_is_percentage_normalized_and_handles_zero_denominator() -> None:
    prices = [Decimal(index) for index in range(1, 50)]
    normal = calculate_ppo_series(prices)
    scaled = calculate_ppo_series([value * 10000 for value in prices])
    for left, right in zip(normal, scaled, strict=True):
        if left.line is None:
            assert right.line is None
        else:
            assert right.line is not None and abs(left.line - right.line) < Decimal("1e-20")
    assert all(point.line is None for point in calculate_ppo_series([Decimal(0)] * 50))
    assert calculate_ppo_series(prices[:5])[-1].line is None


def test_existing_single_timeframe_macd_and_rsi_contracts() -> None:
    values = [Decimal(index) for index in range(1, 41)]
    result = calculate_macd(values)
    assert result["isReady"] is True
    line, signal, histogram = result["macd"], result["signal"], result["histogram"]
    assert (
        isinstance(line, Decimal) and isinstance(signal, Decimal) and isinstance(histogram, Decimal)
    )
    assert abs(line - Decimal(7)) < Decimal("0.0000000001")
    assert abs(signal - Decimal(7)) < Decimal("0.0000000001")
    assert abs(histogram) < Decimal("0.0000000001")
    assert calculate_rsi(values) == 100
    assert calculate_rsi([Decimal(100)] * 20) == 50
    assert calculate_macd([])["isReady"] is False


def test_relative_volume_and_z_score_use_prior_completed_baseline() -> None:
    rows = candle_fixture([100] * 40)
    rows[-4].volume, rows[-3].volume, rows[-2].volume = Decimal(1), Decimal(2), Decimal(3)
    rows[-1].volume = Decimal(6)
    config = configuration()
    volume = describe_volume(rows, calculate_research_series(rows, config), config)
    assert volume.rolling_average == 2
    assert volume.relative_volume == 3
    assert volume.z_score is not None and volume.z_score > 4
    assert volume.condition == "climax_observation"
    assert volume.taker_buy_volume is None


@pytest.mark.parametrize("volume", ["0", None])
def test_zero_or_unknown_volume_never_becomes_invented_trade_side(volume: str | None) -> None:
    rows = candle_fixture([100] * 40, volume=volume)
    config = configuration()
    result = describe_volume(rows, calculate_research_series(rows, config), config)
    assert result.relative_volume is None and result.z_score is None
    assert result.trade_side_proxy_available is False


def test_statistics_bands_and_zero_variance() -> None:
    values = [Decimal(1), Decimal(2), Decimal(3)]
    statistic = calculate_rolling_statistics(values, 3)[-1]
    assert statistic is not None and statistic.mean == 2
    assert abs(statistic.standard_deviation - (Decimal(2) / 3).sqrt()) < Decimal("1e-20")
    assert statistic.z_score is not None and statistic.z_score > 1
    band = calculate_bollinger_series(values, 3)[-1]
    assert band is not None and band.lower < 1 < 3 < band.upper
    assert band.percent_b is not None and 0 < band.percent_b < 1
    assert band.bandwidth is not None and band.bandwidth > 0
    flat = calculate_rolling_statistics([Decimal(2)] * 4, 3)[-1]
    assert flat is not None and flat.standard_deviation == 0 and flat.z_score is None
    flat_band = calculate_bollinger_series([Decimal(2)] * 4, 3)[-1]
    assert flat_band is not None and flat_band.percent_b is None
    assert percentage_deviation(Decimal(110), Decimal(100)) == 10
    assert percentage_deviation(Decimal(110), Decimal(0)) is None


def test_atr_normalized_distance_and_ema_deviation() -> None:
    rows = candle_fixture([100, 101, 102, 103, 104])
    config = configuration()
    result = describe_deviations(rows, calculate_research_series(rows, config), config)
    assert result.reference_mean == 103
    assert result.atr_normalized_deviation == Decimal("0.5")
    assert result.moving_average_deviation_pct["2"] is not None
    assert result.deviation_condition == "unchanged"


@pytest.mark.parametrize("side,expected", [("low", "double_bottom"), ("high", "double_top")])
def test_double_structures_require_intervening_movement(side: str, expected: str) -> None:
    rows, pivots = pivot_pair(side, "100", "100.05")
    if side == "high":
        for row in rows[4:7]:
            row.high, row.low, row.open, row.close = (
                Decimal(99),
                Decimal(90),
                Decimal(95),
                Decimal(95),
            )
    patterns, _ = detect_double_structures(rows[:9], pivots, configuration())
    assert patterns[0].kind == expected
    assert "first_rsi" in patterns[0].measurements
    for row in rows[4:7]:
        row.open = row.close = Decimal(100)
        row.high, row.low = Decimal("100.1"), Decimal("99.95")
    assert detect_double_structures(rows[:9], pivots, configuration())[0] == []


def test_wick_beyond_confirmed_boundary_is_a_failed_break_not_acceptance() -> None:
    rows = candle_fixture([100] * 12)
    _, (_, boundary) = pivot_pair("high", "105", "105")
    boundary = boundary.model_copy(
        update={
            "index": 3,
            "occurred_at": rows[3].timestamp,
            "candle": candle_reference(rows[3]),
            "confirmed_at": candle_reference(rows[4]).available_at,
            "available_at": candle_reference(rows[4]).available_at,
            "confirmation_candle": candle_reference(rows[4]),
        }
    )
    rows[3].high = Decimal(105)
    rows[5].high = Decimal(107)
    rows[5].close = Decimal(104)
    config = configuration()
    patterns, _ = detect_boundary_breaks(
        rows[:7], (boundary,), calculate_research_series(rows[:7], config), config
    )
    failed = next(pattern for pattern in patterns if pattern.kind == "failed_break_high")
    assert failed.measurements["excursion_type"] == "wick_only"
    assert failed.measurements["closed_beyond_candles"] == 0
    assert failed.first_observable_at == candle_reference(rows[5]).available_at
    rows[5].high = Decimal("105.05")
    assert (
        detect_boundary_breaks(
            rows[:7], (boundary,), calculate_research_series(rows[:7], config), config
        )[0]
        == []
    )


def test_regime_trend_and_volatility_remain_separate() -> None:
    rows = candle_fixture([100, 106, 102, 108, 104, 110, 106])
    config = configuration(price_atr_tolerance="0", price_fraction_tolerance="0")
    series = calculate_research_series(rows, config)
    from dataclasses import replace

    series = replace(series, atr=[Decimal(1)] * 5 + [Decimal(2), Decimal(2)])
    structure = detect_structure(rows, series, config)
    trend, volatility, _ = classify_research_regime(structure, series, config)
    assert trend == "UPTREND"
    assert volatility == "EXPANDING"


def test_multi_timeframe_alignment_and_no_future_leakage() -> None:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    future = Candle(
        id=uuid5(NAMESPACE_URL, "unclosed-hour"),
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        timeframe="1h",
        timestamp=datetime(2026, 5, 10, 10, tzinfo=UTC),
        open=Decimal(999),
        high=Decimal(1000),
        low=Decimal(998),
        close=Decimal(999),
        is_final=True,
    )
    result = MarketResearchEngine().build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=[*rows, future],
        configuration=configuration(),
    )
    assert result.higher.reference_close == 100
    assert result.higher.quality.last_closed_candle == datetime(2026, 5, 10, 9, tzinfo=UTC)
    assert result.lower.quality.last_closed_candle == datetime(2026, 5, 10, 10, 30, tzinfo=UTC)
    for fact in (*result.supporting_evidence, *result.contradictory_evidence):
        assert fact.available_at <= OBSERVATION
        assert all(reference.available_at <= OBSERVATION for reference in fact.references)
        assert all(reference.candle_id != future.id for reference in fact.references)


def test_gaps_insufficient_history_and_partial_rows_suppress_patterns() -> None:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    del rows[15]
    result = MarketResearchEngine().build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=rows,
        configuration=configuration(),
    )
    assert result.lower.quality.status == "GAPPED"
    assert result.lower.structure.label == "UNKNOWN"
    assert result.lower.patterns == () and result.lower.rsi.values == {}
    assert result.higher.quality.status == "READY"
    rows[38].is_final = False
    result = MarketResearchEngine().build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=rows,
        configuration=configuration(),
    )
    assert result.lower.quality.status == "STALE"
    empty = MarketResearchEngine().build(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        symbol="ETHUSDT",
        source_id=SOURCE,
        observation_at=OBSERVATION,
        candles=[],
        configuration=configuration(),
    )
    assert empty.lower.quality.status == "INSUFFICIENT_DATA"


def test_deterministic_replay_order_workspace_isolation_and_evidence() -> None:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    original = snapshot_fixture(rows)
    reordered = snapshot_fixture(list(reversed(rows)))
    assert original.model_dump_json() == reordered.model_dump_json()
    foreign = candle_fixture([999] * 40)
    for row in foreign:
        row.workspace_id = uuid5(NAMESPACE_URL, "other-workspace")
    with_foreign = snapshot_fixture([*rows, *foreign])
    assert original.model_dump_json() == with_foreign.model_dump_json()
    ids = {row.id for row in rows}
    assert all(
        reference.candle_id in ids
        for fact in original.supporting_evidence
        for reference in fact.references
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"higher_timeframe": "5m"},
        {"swing_right": 0},
        {"macd_fast": 30},
        {"rsi_low": 90},
        {"candle_window": 20},
        {"deviation_windows": []},
    ],
)
def test_configuration_rejects_invalid_research_parameters(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ResearchConfiguration.model_validate(changes)


def test_pattern_invalidation_is_new_information_and_does_not_rewrite_old_snapshot() -> None:
    rows, pivots = pivot_pair("low", "100", "90")
    original = detect_divergences(rows[:9], pivots, configuration())[0][0]
    preserved = original.model_dump_json()
    rows[9].open = rows[9].close = Decimal(88)
    rows[9].low, rows[9].high = Decimal(87), Decimal(89)
    later = detect_divergences(rows[:10], pivots, configuration())[0][0]
    assert later.id == original.id
    assert later.status == "invalidated"
    assert later.invalidated_at == candle_reference(rows[9]).available_at
    assert original.status == "confirmed" and original.model_dump_json() == preserved


def test_macd_crossings_and_turns_are_distinct_from_line_values() -> None:
    prices = (
        [100 + index for index in range(40)]
        + [140 - index for index in range(40)]
        + [100 + index for index in range(40)]
    )
    rows = candle_fixture(prices)
    config = configuration()
    points = calculate_macd_series([row.close for row in rows], 2, 3, 2)
    conditions = {
        condition
        for index in range(3, len(rows))
        for condition in describe_oscillator(
            rows[: index + 1], points[: index + 1], config
        ).conditions
    }
    assert {
        "line_cross_signal_up",
        "line_cross_signal_down",
        "line_cross_zero_up",
        "line_cross_zero_down",
    }.issubset(conditions)
    assert {"histogram_turn_up", "histogram_turn_down"}.issubset(conditions)


@pytest.mark.parametrize(
    "current,expected",
    [
        ("10", "extremely_oversold"),
        ("25", "oversold"),
        ("75", "overbought"),
        ("90", "extremely_overbought"),
    ],
)
def test_rsi_interpretation_records_condition_without_prediction(
    current: str, expected: str
) -> None:
    from dataclasses import replace

    rows = candle_fixture([100] * 40)
    config = configuration()
    series = calculate_research_series(rows, config)
    series = replace(series, rsi=[*series.rsi[:-1], Decimal(current)])
    result = describe_rsi(rows, series, config)
    assert expected in result.conditions
    assert result.period == config.rsi_period


def test_rsi_recovery_and_midpoint_cross_are_observations() -> None:
    from dataclasses import replace

    rows = candle_fixture([100] * 40)
    config = configuration()
    series = calculate_research_series(rows, config)
    series = replace(series, rsi=[*series.rsi[:-2], Decimal(25), Decimal(55)])
    result = describe_rsi(rows, series, config)
    assert {"rising", "momentum_recovery", "midpoint_cross_up"}.issubset(result.conditions)


def test_absorption_has_competing_explanations_and_no_probability() -> None:
    rows, pivots = pivot_pair("low", "100", "100.05", "rsi", "20", "10")
    config = configuration()
    patterns, facts = detect_divergences(rows[:9], pivots, config)
    hypotheses, evidence = build_hypotheses(rows[:9], patterns, facts, config)
    assert hypotheses[0].classification == "potential_selling_absorption"
    assert hypotheses[0].probability is None and hypotheses[0].status == "unconfirmed"
    assert len(hypotheses[0].explanations) == 3
    assert hypotheses[0].supporting_evidence_ids[-1] == evidence[0].id
    unknown_volume = pivots[1].model_copy(
        update={"indicators": {**pivots[1].indicators, "relative_volume": None}}
    )
    patterns, facts = detect_divergences(rows[:9], (pivots[0], unknown_volume), config)
    assert build_hypotheses(rows[:9], patterns, facts, config)[0] == []


def test_exhaustion_requires_rejection_and_volume_contraction() -> None:
    rows, pivots = pivot_pair("low", "100", "90")
    second = pivots[1].model_copy(
        update={"indicators": {**pivots[1].indicators, "relative_volume": Decimal("0.5")}}
    )
    config = configuration()
    patterns, facts = detect_divergences(rows[:9], (pivots[0], second), config)
    hypotheses, _ = build_hypotheses(rows[:9], patterns, facts, config)
    assert hypotheses[0].classification == "potential_selling_exhaustion"
    rows[7].close = rows[7].open = rows[7].low
    assert build_hypotheses(rows[:9], patterns, facts, config)[0] == []


def test_provisional_pattern_keeps_first_observable_time_after_confirmation() -> None:
    rows, pivots = pivot_pair("low", "100", "90")
    provisional = pivots[1].model_copy(
        update={
            "status": "provisional",
            "confirmed_at": None,
            "confirmation_candle": None,
            "available_at": pivots[1].candle.available_at,
        }
    )
    config = configuration(require_confirmed_swings=False)
    before, before_facts = detect_divergences(rows[:8], (pivots[0], provisional), config)
    after, after_facts = detect_divergences(rows[:9], pivots, config)
    assert before[0].id == after[0].id
    assert (
        before[0].first_observable_at
        == after[0].first_observable_at
        == pivots[1].candle.available_at
    )
    assert before[0].status == "provisional" and after[0].status == "confirmed"
    for fact in [*before_facts, *after_facts]:
        assert all(reference.available_at <= fact.available_at for reference in fact.references)


def test_finalized_conflict_or_invalid_numeric_history_withholds_observations() -> None:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    rows[12].close = Decimal("NaN")
    result = snapshot_fixture(rows)
    assert result.lower.quality.status == "CONFLICTED"
    assert result.lower.patterns == ()
    assert rows[12].id in result.lower.quality.invalid_candle_ids


def test_decimal_scale_does_not_change_input_identity() -> None:
    from app.modules.market_research.fingerprint import research_input_hash

    rows = candle_fixture([100] * 40)
    original = research_input_hash(rows, {}, {})
    for row in rows:
        row.open = Decimal("100.0000000000")
        row.close = Decimal("100.0000000000")
    assert research_input_hash(rows, {}, {}) == original


def test_swing_identities_include_symbol_scope() -> None:
    rows = candle_fixture([100, 105, 102, 108, 104])
    config = configuration()
    first = detect_structure(rows, calculate_research_series(rows, config), config)
    for row in rows:
        row.symbol_id = uuid5(SYMBOL, "other-symbol")
    other = detect_structure(rows, calculate_research_series(rows, config), config)
    assert first.swings and other.swings
    assert not {point.id for point in first.swings}.intersection(point.id for point in other.swings)


def test_outcomes_use_later_candles_without_changing_original_patterns() -> None:
    from app.modules.outcomes.research import evaluate_research_outcomes

    rows, pivots = pivot_pair("low", "100", "90")
    patterns = detect_divergences(rows[:9], pivots, configuration())[0]
    snapshot = snapshot_fixture()
    snapshot = snapshot.model_copy(
        update={"lower": snapshot.lower.model_copy(update={"patterns": tuple(patterns)})}
    )
    preserved = snapshot.model_dump_json()
    future = candle_fixture([88, 89])
    for index, row in enumerate(future):
        row.timestamp = OBSERVATION + timedelta(minutes=5 * index)
    result = evaluate_research_outcomes(snapshot, future)
    assert result["probability"] is None
    observations = result["observations"]
    assert isinstance(observations, list) and observations
    assert observations[0]["label"] == "new_lower_close"
    assert snapshot.model_dump_json() == preserved
    with pytest.raises(ValueError):
        evaluate_research_outcomes(snapshot, list(reversed(future)))
    future[0].workspace_id = uuid5(WORKSPACE, "foreign")
    with pytest.raises(ValueError):
        evaluate_research_outcomes(snapshot, future)


def test_observed_candles_are_distinct_from_calculated_indicators() -> None:
    result = snapshot_fixture()
    raw = [fact for fact in result.supporting_evidence if fact.kind == "observable"]
    calculated = [fact for fact in result.supporting_evidence if fact.kind == "calculated"]
    assert raw and calculated
    assert all("close" in fact.values and "rsi" not in fact.values for fact in raw)
    assert all(fact.available_at <= result.observation_at for fact in [*raw, *calculated])


def test_server_configuration_is_validated_before_serving_requests() -> None:
    from app.config import Settings

    with pytest.raises(ValueError):
        Settings(_env_file=None, market_research_default_configuration_json={"rsiLow": "90"})
    valid = Settings(_env_file=None, market_research_default_configuration_json={"rsiPeriod": 20})
    assert valid.market_research_default_configuration_json["rsiPeriod"] == 20


def boundary_fixture(side: str, closes: Sequence[str]) -> tuple[list[Candle], SwingObservation]:
    level = Decimal(105) if side == "high" else Decimal(95)
    rows = candle_fixture([100] * (len(closes) + 5))
    _, (_, original) = pivot_pair(side, str(level), str(level))
    rows[3].high = level if side == "high" else rows[3].high
    rows[3].low = level if side == "low" else rows[3].low
    boundary = original.model_copy(
        update={
            "id": f"boundary:{side}",
            "index": 3,
            "price": level,
            "occurred_at": rows[3].timestamp,
            "candle": candle_reference(rows[3]),
            "confirmed_at": candle_reference(rows[4]).available_at,
            "available_at": candle_reference(rows[4]).available_at,
            "confirmation_candle": candle_reference(rows[4]),
        }
    )
    for index, value in enumerate(closes, start=5):
        close = Decimal(value)
        rows[index].open = rows[index].close = close
        rows[index].high = max(close, level + Decimal("0.2")) + Decimal("0.2")
        rows[index].low = min(close, level - Decimal("0.2")) - Decimal("0.2")
    return rows, boundary


@pytest.mark.parametrize("side,close", [("high", "105.05"), ("low", "94.95")])
def test_boundary_zone_close_does_not_establish_a_failed_break(side: str, close: str) -> None:
    rows, boundary = boundary_fixture(side, [close])
    config = configuration()
    patterns, _ = detect_boundary_breaks(
        rows,
        (boundary,),
        calculate_research_series(rows, config),
        config,
    )
    assert len(patterns) == 1
    assert patterns[0].status == "provisional"
    assert patterns[0].confirmed_at is None and patterns[0].invalidated_at is None
    assert patterns[0].measurements["excursion_type"] == "boundary_zone_close"
    assert patterns[0].measurements["boundary_zone_candles"] == 1


@pytest.mark.parametrize(
    "side,outside,zone",
    [("high", "106", "105.05"), ("low", "94", "94.95")],
)
def test_break_acceptance_requires_consecutive_outside_closes(
    side: str,
    outside: str,
    zone: str,
) -> None:
    rows, boundary = boundary_fixture(side, [outside, zone, outside, outside])
    config = configuration()
    before, _ = detect_boundary_breaks(
        rows[:-1],
        (boundary,),
        calculate_research_series(rows[:-1], config),
        config,
    )
    assert before[0].status == "provisional" and before[0].confirmed_at is None
    assert before[0].measurements["closed_beyond_candles"] == 2
    assert before[0].measurements["longest_consecutive_closes"] == 1
    after, _ = detect_boundary_breaks(
        rows,
        (boundary,),
        calculate_research_series(rows, config),
        config,
    )
    assert after[0].id == before[0].id
    assert after[0].status == "confirmed"
    assert after[0].confirmed_at == candle_reference(rows[-1]).available_at
    assert after[0].measurements["longest_consecutive_closes"] == 2


@pytest.mark.parametrize(
    "side,outside,zone,inside",
    [("high", "106", "105.05", "104"), ("low", "94", "94.95", "96")],
)
def test_failed_break_requires_a_clear_return_inside_tolerance(
    side: str,
    outside: str,
    zone: str,
    inside: str,
) -> None:
    rows, boundary = boundary_fixture(side, [outside, zone, inside])
    config = configuration()
    before, _ = detect_boundary_breaks(
        rows[:-1],
        (boundary,),
        calculate_research_series(rows[:-1], config),
        config,
    )
    assert not any(pattern.kind.startswith("failed_break") for pattern in before)
    after, facts = detect_boundary_breaks(
        rows,
        (boundary,),
        calculate_research_series(rows, config),
        config,
    )
    original = next(pattern for pattern in after if pattern.id == before[0].id)
    failure = next(pattern for pattern in after if pattern.kind.startswith("failed_break"))
    closed = candle_reference(rows[-1]).available_at
    assert original.status == "invalidated" and original.invalidated_at == closed
    assert failure.first_observable_at == failure.confirmed_at == closed
    assert facts[0].available_at == closed


@pytest.mark.parametrize("side,outside", [("high", "106"), ("low", "94")])
def test_break_acceptance_on_the_boundary_supersession_close_is_preserved(
    side: str,
    outside: str,
) -> None:
    rows, boundary = boundary_fixture(side, [outside, outside])
    confirmation = candle_reference(rows[-1])
    replacement = boundary.model_copy(
        update={
            "id": f"replacement:{side}",
            "index": 5,
            "price": rows[5].high if side == "high" else rows[5].low,
            "occurred_at": rows[5].timestamp,
            "candle": candle_reference(rows[5]),
            "confirmed_at": confirmation.available_at,
            "available_at": confirmation.available_at,
            "confirmation_candle": confirmation,
        }
    )
    config = configuration()
    patterns, _ = detect_boundary_breaks(
        rows,
        (boundary, replacement),
        calculate_research_series(rows, config),
        config,
    )
    assert patterns[0].confirmed_at == confirmation.available_at
    assert patterns[0].invalidated_at == confirmation.available_at
    assert patterns[0].status == "invalidated"


@pytest.mark.parametrize(
    "side,outside,inside",
    [("high", "106", "104"), ("low", "94", "96")],
)
def test_return_after_break_expiration_does_not_rewrite_lifecycle(
    side: str,
    outside: str,
    inside: str,
) -> None:
    rows, boundary = boundary_fixture(side, [outside, outside, outside, outside, inside])
    config = configuration(pattern_expiry_bars=3)
    patterns, _ = detect_boundary_breaks(
        rows,
        (boundary,),
        calculate_research_series(rows, config),
        config,
    )
    assert len(patterns) == 1 and patterns[0].status == "expired"
    assert patterns[0].invalidated_at is None
    assert patterns[0].measurements["closed_beyond_candles"] == 4


@pytest.mark.parametrize("detector", ["divergence", "double"])
def test_provisional_patterns_keep_the_earliest_pivot_invalidation(detector: str) -> None:
    rows, pair = pivot_pair(
        "low", "90" if detector == "divergence" else "100", "100.05", "rsi", "40", "30"
    )
    rows[8].low = (pair[0].price + pair[1].price) / 2
    rows[10].low = pair[0].price - 1
    first = pair[0].model_copy(
        update={
            "status": "invalidated",
            "invalidated_at": candle_reference(rows[10]).available_at,
            "confirmed_at": None,
            "confirmation_candle": None,
            "available_at": pair[0].candle.available_at,
        }
    )
    second = pair[1].model_copy(
        update={
            "status": "invalidated",
            "invalidated_at": candle_reference(rows[8]).available_at,
            "confirmed_at": None,
            "confirmation_candle": None,
            "available_at": pair[1].candle.available_at,
        }
    )
    detect = detect_divergences if detector == "divergence" else detect_double_structures
    patterns, _ = detect(
        rows, (first, second), configuration(require_confirmed_swings=False, swing_right=20)
    )
    assert patterns and patterns[0].status == "invalidated"
    assert patterns[0].invalidated_at == second.invalidated_at


def test_outcomes_reject_a_shifted_horizon_and_skip_inactive_patterns() -> None:
    from app.modules.outcomes.research import evaluate_research_outcomes

    rows, pivots = pivot_pair("low", "100", "90")
    patterns = detect_divergences(rows[:9], pivots, configuration())[0]
    inactive = patterns[0].model_copy(update={"id": "inactive-pattern", "status": "expired"})
    snapshot = snapshot_fixture()
    snapshot = snapshot.model_copy(
        update={
            "lower": snapshot.lower.model_copy(update={"patterns": (*patterns, inactive)}),
        }
    )
    future = candle_fixture([101, 102])
    for index, row in enumerate(future):
        row.timestamp = OBSERVATION + timedelta(minutes=5 * index)
    result = evaluate_research_outcomes(snapshot, future)
    observations = result["observations"]
    assert isinstance(observations, list) and len(observations) == len(patterns)
    assert observations[0]["statusAtObservation"] == "confirmed"
    assert result["excludedPatternIds"] == [inactive.id]
    for row in future:
        row.timestamp += timedelta(minutes=5)
    with pytest.raises(ValueError, match="first eligible"):
        evaluate_research_outcomes(snapshot, future)
