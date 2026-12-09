from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.indicator_studio.contracts import (
    CalculationRequest,
    DatasetIdentity,
    DrawingWrite,
    IndicatorInstance,
    StudioConfiguration,
)
from app.modules.indicator_studio.datasets import HistoricalFrame, candle_fingerprint
from app.modules.indicator_studio.engine import calculate_observation
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicator_studio.research import HistoricalResearchAdapter, cluster_zones
from app.modules.indicator_studio.templates import TEMPLATE_SELECTIONS, template
from app.modules.indicators.native.cache import CalculationCache
from app.modules.indicators.native.parameters import StructureParameters, ZoneParameters
from app.modules.market_research.quality import available_window
from app.modules.market_research.schemas import SwingObservation
from app.tests.unit.test_market_research import (
    OBSERVATION,
    SOURCE,
    SYMBOL,
    WORKSPACE,
    candle_fixture,
)


def frame(timeframe: Timeframe, count: int = 300, cutoff=OBSERVATION) -> HistoricalFrame:
    rows = candle_fixture([100 + (index % 20) for index in range(count)], timeframe.value)
    rows, quality = available_window(rows, WORKSPACE, SYMBOL, SOURCE, timeframe, cutoff, count)
    return HistoricalFrame(
        DatasetIdentity(
            workspace_id=WORKSPACE,
            symbol_id=SYMBOL,
            source_id=SOURCE,
            symbol="FIXTURE.P",
            exchange="synthetic",
            market="futures",
            timeframe=timeframe,
            observation_at=cutoff,
            start_at=rows[0].timestamp if rows else None,
            end_at=rows[-1].timestamp if rows else None,
            fingerprint=candle_fingerprint(rows),
            candle_count=len(rows),
        ),
        rows,
        quality,
    )


def request(configuration: StudioConfiguration) -> CalculationRequest:
    return CalculationRequest(
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        timeframe=Timeframe.FIVE_MINUTES,
        observation_at=OBSERVATION,
        configuration=configuration,
        candle_limit=100,
        warmup_candles=200,
    )


def test_templates_export_import_and_duplicate_instances_are_versioned() -> None:
    for identifier in TEMPLATE_SELECTIONS:
        configured = template(identifier)
        assert (
            REGISTRY.validate_configuration(
                StudioConfiguration.model_validate_json(configured.model_dump_json())
            )
            == configured
        )
        assert len(configured.panes) <= 8 and len(configured.indicators) <= 24
    complete = template("complete_intelligence")
    averages = [
        item.parameters["period"] for item in complete.indicators if item.indicator_id == "ema"
    ]
    assert averages == [20, 50, 100]
    instance = complete.indicators[0]
    with pytest.raises(ValidationError):
        StudioConfiguration.model_validate(
            {**complete.model_dump(), "indicators": [instance, instance]}
        )
    with pytest.raises(ValidationError):
        StudioConfiguration.model_validate({**complete.model_dump(), "version": "unknown_version"})
    with pytest.raises(AppError):
        REGISTRY.validate_configuration(
            complete.model_copy(
                update={"indicators": (instance.model_copy(update={"pane_id": "rsi"}),)}
            )
        )


def test_complete_pipeline_does_not_consume_future_native_four_hour_candles() -> None:
    main, broader = frame(Timeframe.FIVE_MINUTES), frame(Timeframe.FOUR_HOURS)
    assert broader.candles[-1].timestamp.hour == 4
    response = calculate_observation(
        request(template("complete_intelligence")),
        main,
        (broader,),
        REGISTRY,
        CalculationCache(128, 32_000_000, 120),
        20_000_000,
        150,
    )
    assert len(response.indicators) == 22
    assert len(response.candles) == 100
    assert all(row.available_at <= OBSERVATION for row in response.candles)
    assert response.regimes[0].available_at.hour == 8
    assert all(swing.confirmed_at <= OBSERVATION for swing in response.swings)
    assert all(len(series.values) == 100 for item in response.indicators for series in item.series)
    unavailable = frame(Timeframe.FOUR_HOURS, cutoff=OBSERVATION - timedelta(hours=3))
    assert unavailable.candles[-1].timestamp.hour == 0


def test_appearance_changes_reuse_calculations_and_changed_period_does_not_replace_other_dependencies() -> (
    None
):
    cache = CalculationCache(512, 32_000_000, 120)
    main = frame(Timeframe.FIVE_MINUTES)
    config = template("momentum_research")
    first = calculate_observation(request(config), main, (), REGISTRY, cache, 20_000_000, 150)
    altered = config.model_copy(
        update={
            "theme": "light",
            "indicators": tuple(
                item.model_copy(
                    update={"appearance": item.appearance.model_copy(update={"color": "#ffffff"})}
                )
                for item in config.indicators
            ),
        }
    )
    second = calculate_observation(request(altered), main, (), REGISTRY, cache, 20_000_000, 150)
    assert first.calculation_identity == second.calculation_identity
    assert second.dependency_calculations == 0
    assert second.numerical_cache_hits > 0
    changed = config.model_copy(
        update={
            "indicators": tuple(
                item.model_copy(update={"parameters": {"period": 7}})
                if item.indicator_id == "rsi"
                else item
                for item in config.indicators
            )
        }
    )
    third = calculate_observation(request(changed), main, (), REGISTRY, cache, 20_000_000, 150)
    assert first.indicators[0].calculation_identity == third.indicators[0].calculation_identity
    assert first.indicators[1].calculation_identity != third.indicators[1].calculation_identity


def test_gap_conflicts_and_insufficient_history_are_distinct() -> None:
    main = frame(Timeframe.FIVE_MINUTES)
    blocked = HistoricalFrame(
        main.identity, main.candles, main.quality.model_copy(update={"status": "GAPPED"})
    )
    response = calculate_observation(
        request(template()),
        blocked,
        (),
        REGISTRY,
        CalculationCache(128, 8_000_000, 120),
        20_000_000,
        150,
    )
    assert not response.candles
    assert all(item.status == "missing_data" for item in response.indicators)
    short = frame(Timeframe.FIVE_MINUTES, 10)
    response = calculate_observation(
        request(template()),
        short,
        (),
        REGISTRY,
        CalculationCache(128, 8_000_000, 120),
        20_000_000,
        150,
    )
    assert response.indicators[0].status == "warmup"


def pivot(index: int, price: str, kind: str = "high", confirmed: bool = True) -> SwingObservation:
    row = frame(Timeframe.FIVE_MINUTES).candles[index]
    available = row.timestamp + timedelta(minutes=30)
    return SwingObservation.model_validate(
        {
            "id": f"pivot-{index}",
            "kind": kind,
            "index": index,
            "price": price,
            "occurred_at": row.timestamp,
            "confirmed_at": available if confirmed else None,
            "available_at": available,
            "status": "confirmed" if confirmed else "provisional",
            "tolerance": "0.25",
            "candle": {
                "candle_id": row.id,
                "timestamp": row.timestamp,
                "available_at": row.timestamp + timedelta(minutes=5),
                "timeframe": "5m",
            },
            "confirmation_candle": None,
        }
    )


def test_fixed_anchor_zone_clustering_distinct_counts_recency_and_no_overlap() -> None:
    main = frame(Timeframe.FIVE_MINUTES)
    pivots = (
        pivot(250, "100"),
        pivot(260, "100.1", "low"),
        pivot(261, "100.15"),
        pivot(275, "110"),
        pivot(285, "110.1", "low"),
        pivot(295, "110.2", confirmed=False),
    )
    zones = cluster_zones(main.candles, pivots, Decimal(2), OBSERVATION, ZoneParameters())
    assert len(zones) == 2
    assert zones[0].most_recent_observation > zones[1].most_recent_observation
    assert all(zone.distinct_tests == 2 for zone in zones)
    assert all(zone.high_tests + zone.low_tests == zone.distinct_tests for zone in zones)
    assert zones[0].anchor == Decimal("110.1")
    assert zones[0].lower > zones[1].upper
    assert all(zone.available_at == OBSERVATION for zone in zones)
    drifting = cluster_zones(
        main.candles,
        (pivot(260, "100"), pivot(270, "100.6"), pivot(280, "101.2")),
        Decimal(2),
        OBSERVATION,
        ZoneParameters(),
    )
    assert len(drifting) == 1 and drifting[0].distinct_tests == 2
    assert drifting[0].anchor == Decimal("101.2")


def test_shared_structure_adapter_preserves_confirmation_timing() -> None:
    main = frame(Timeframe.FIVE_MINUTES)
    adapter = HistoricalResearchAdapter(main.candles, OBSERVATION)
    structure = adapter.resolve(StructureParameters())
    adapter.resolve(ZoneParameters())
    assert len(adapter.frames) == 1
    assert all(swing.available_at <= OBSERVATION for swing in structure.frame.structure.swings)
    earlier = OBSERVATION - timeframe_duration(Timeframe.FIVE_MINUTES)
    prefix = [row for row in main.candles if row.timestamp + timedelta(minutes=5) <= earlier]
    past = HistoricalResearchAdapter(prefix, earlier).resolve(StructureParameters())
    assert all(
        swing.confirmed_at is None or swing.confirmed_at <= earlier
        for swing in past.frame.structure.swings
    )


def test_drawing_coordinates_are_time_price_and_cutoff_bounded() -> None:
    values = dict(
        id=uuid4(),
        symbol_id=SYMBOL,
        source_id=SOURCE,
        timeframe="5m",
        observation_at=OBSERVATION,
        tool="horizontal",
        points=[{"time": OBSERVATION, "price": "100"}],
    )
    assert DrawingWrite.model_validate(values).points[0].price == 100
    with pytest.raises(ValidationError):
        DrawingWrite.model_validate(
            {**values, "points": [{"time": OBSERVATION + timedelta(minutes=1), "price": "100"}]}
        )
    with pytest.raises(ValidationError):
        DrawingWrite.model_validate({**values, "observation_at": OBSERVATION.replace(tzinfo=None)})
    with pytest.raises(ValidationError):
        IndicatorInstance.model_validate(
            {"id": uuid4(), "indicator_id": "ema", "parameters": {"code": {"eval": "unsafe"}}}
        )


def test_dataset_revision_identity_changes_when_candle_values_change() -> None:
    from app.modules.indicator_studio.datasets import calculation_scope

    original = frame(Timeframe.FIVE_MINUTES)
    original_scope = calculation_scope(original)
    original.candles[-1].volume += 1
    changed = HistoricalFrame(
        original.identity.model_copy(update={"fingerprint": candle_fingerprint(original.candles)}),
        original.candles,
        original.quality,
    )
    assert calculation_scope(changed) != original_scope


def test_selected_narratives_distinguish_histogram_sign_crossings_from_contraction() -> None:
    from app.modules.indicator_studio.contracts import Reading
    from app.modules.indicator_studio.narratives import explain

    crossed = (Reading(output_id="histogram", value=Decimal("-0.1"), previous_value=Decimal(1)),)
    assert "changed sign" in explain("macd", crossed, True, {})
    contracted = (
        Reading(output_id="histogram", value=Decimal("-0.5"), previous_value=Decimal(-1)),
    )
    assert "magnitude is decreasing" in explain("macd", contracted, True, {})
    recovering = (Reading(output_id="value", value=Decimal(42), previous_value=Decimal(40)),)
    assert "RSI is recovering" in explain("rsi", recovering, True, {})


def test_future_or_foreign_candles_are_refused_before_any_indicator_calculation() -> None:
    original = frame(Timeframe.FIVE_MINUTES)
    original.candles[-1].timestamp = OBSERVATION
    cache = CalculationCache(128, 8_000_000, 120)
    with pytest.raises(AppError) as future:
        calculate_observation(request(template()), original, (), REGISTRY, cache, 20_000_000, 150)
    assert future.value.code == "native_frame_future"
    assert not cache.entries
    foreign = frame(Timeframe.FIVE_MINUTES)
    foreign.candles[-1].source_id = uuid4()
    with pytest.raises(AppError):
        calculate_observation(request(template()), foreign, (), REGISTRY, cache, 20_000_000, 150)
