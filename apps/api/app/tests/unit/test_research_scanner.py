from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.candles.timeframes import Timeframe
from app.modules.data_sources.models import DataSource
from app.modules.indicator_studio.contracts import CalculationResponse, Reading, StudioConfiguration
from app.modules.indicator_studio.engine import calculate_observation
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicator_studio.templates import template
from app.modules.indicators.native.cache import CalculationCache
from app.modules.notifications.adapters.base import NotificationAdapterRequest
from app.modules.research_scanner.channels import ResearchEmailAdapter
from app.modules.research_scanner.clock import (
    delivery_available_at,
    enforced_cutoff,
    historical_cutoff,
    next_daily_run,
)
from app.modules.research_scanner.contracts import (
    DeliveryPreferences,
    DiscoveryConfiguration,
    EventCategory,
    ScheduleWrite,
)
from app.modules.research_scanner.discovery import discover, evidence, observation_identity
from app.modules.research_scanner.universe import public_spot
from app.modules.symbols.models import Symbol
from app.modules.auth.identity import IdentityContext
from app.modules.auth.schemas import IdentitySource
from app.modules.research_copilot.gateway import ReadOnlyResearchGateway
from app.modules.research_copilot.schemas import (
    ContextSelection,
    SCANNER_TOOLS,
    ToolArguments,
    ToolName,
    ToolRequest,
)
from app.tests.unit.test_indicator_studio import frame, request


def test_calendar_cutoff_and_native_four_hour_boundary() -> None:
    now = datetime(2026, 12, 8, 3, tzinfo=UTC)
    cutoff = historical_cutoff(now, "Asia/Karachi")
    assert cutoff == datetime(2026, 11, 30, 19, tzinfo=UTC)
    assert enforced_cutoff(now, "Asia/Karachi", cutoff) == cutoff
    with pytest.raises(AppError):
        enforced_cutoff(now, "Asia/Karachi", cutoff + timedelta(microseconds=1))
    native = frame(Timeframe.FOUR_HOURS, cutoff=cutoff)
    assert all(item.timestamp + timedelta(hours=4) <= cutoff for item in native.candles)
    assert native.quality.expected_last_closed_candle == datetime(2026, 11, 30, 12, tzinfo=UTC)


def test_schedule_handles_local_dates_dst_folds_and_gaps() -> None:
    settings = ScheduleWrite()
    assert next_daily_run(datetime(2026, 12, 8, 2, 59, tzinfo=UTC), settings) == datetime(
        2026, 12, 8, 3, tzinfo=UTC
    )
    assert next_daily_run(datetime(2026, 12, 8, 3, tzinfo=UTC), settings) == datetime(
        2026, 12, 9, 3, tzinfo=UTC
    )
    gap = ScheduleWrite(timezone="America/New_York", delivery_time="02:30")
    assert next_daily_run(datetime(2026, 3, 8, 5, tzinfo=UTC), gap) == datetime(
        2026, 3, 8, 7, 30, tzinfo=UTC
    )
    fold = ScheduleWrite(timezone="America/New_York", delivery_time="01:30")
    assert next_daily_run(datetime(2026, 11, 1, 5, 31, tzinfo=UTC), fold) == datetime(
        2026, 11, 2, 6, 30, tzinfo=UTC
    )
    quiet = settings.model_copy(update={"notifications": DeliveryPreferences(quiet_enabled=True)})
    assert delivery_available_at(datetime(2026, 12, 8, 20, tzinfo=UTC), quiet) == datetime(
        2026, 12, 9, 2, tzinfo=UTC
    )


def test_configuration_refuses_unsafe_or_unbounded_input() -> None:
    for payload in (
        {"timezone": "missing/timezone"},
        {"delivery_time": "25:00"},
        {"configuration": {"max_datasets": 201}},
        {"configuration": {"universe": "collection"}},
        {"configuration": {"timeframes": ["1h", "1h"]}},
        {"configuration": {"formula": "exec('unsafe')"}},
    ):
        with pytest.raises(ValidationError):
            ScheduleWrite.model_validate(payload)


def test_public_spot_provenance_is_explicit_and_never_substitutes_futures() -> None:
    source = DataSource(
        provider="binance_public_rest",
        source_type="api_polling",
        config_json={},
        credential_ref_id=None,
    )
    symbol = Symbol(symbol="TESTUSDT", market_type="crypto")
    assert public_spot(source, symbol)
    source.config_json = {"market": "futures"}
    assert not public_spot(source, symbol)
    source.config_json = {}
    symbol.symbol = "TESTUSDT.P"
    assert not public_spot(source, symbol)
    symbol.symbol = "TESTUSDT"
    source.credential_ref_id = uuid4()
    assert not public_spot(source, symbol)


def result_fixture() -> CalculationResponse:
    configured = template("complete_intelligence")
    payload = request(configured)
    primary = frame(Timeframe.FIVE_MINUTES)
    comparisons = tuple(
        primary if item == primary.identity.timeframe else frame(item)
        for item in configured.comparison_timeframes
    )
    return calculate_observation(
        payload, primary, comparisons, REGISTRY, CalculationCache(64, 8000000, 60), 20000000, 100
    )


def test_descriptive_events_use_actual_readings_and_deduplicate_context() -> None:
    result = result_fixture()
    indicators = tuple(
        item.model_copy(
            update={
                "status": "ready",
                "readings": (
                    Reading(output_id="value", value=Decimal("2.1"), previous_value=Decimal(1)),
                ),
            }
        )
        if item.indicator_id == "relative_volume"
        else item
        for item in result.indicators
    )
    result = result.model_copy(update={"indicators": indicators})
    config = DiscoveryConfiguration()
    event = next(item for item in discover(result, config) if item.category == EventCategory.VOLUME)
    assert "2.10 times" in event.explanation
    assert event.supporting
    payload = evidence(result, event, config)
    assert payload["calculation_version"] == "native_indicators_v1"
    assert payload["contradictory_evidence"] == list(result.intelligence.contradictions)
    assert all("series" not in item for item in payload["readings"])
    identity = observation_identity(result, event, config)
    assert (
        observation_identity(
            result.model_copy(update={"calculation_identity": "appearance-independent"}),
            event,
            config,
        )
        == identity
    )
    assert (
        observation_identity(
            result, event, config.model_copy(update={"relative_volume_threshold": 2.0})
        )
        != identity
    )
    future_data = result.model_copy(
        update={"quality": result.quality.model_copy(update={"status": "GAPPED"})}
    )
    assert not discover(future_data, config)


async def test_email_uses_existing_transport_with_stable_delivery_key_and_no_unapproved_recipient() -> (
    None
):
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"id": "mocked-delivery"})

    settings = Settings(
        _env_file=None,
        research_email_delivery_enabled=True,
        auth_email_provider="resend",
        resend_api_key="fixture-only",
        auth_email_from_address="research@example.test",
    )
    payload = NotificationAdapterRequest(
        workspace_id=uuid4(),
        event_id=uuid4(),
        channel_id=uuid4(),
        event_type="daily_research_completed",
        severity="info",
        title="Historical research",
        summary="Persisted historical evidence.",
        payload_json={},
        config_json={"verified_recipient": "owner@example.test"},
        secret_ref=None,
        timeout_seconds=5,
        user_agent="test",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        adapter = ResearchEmailAdapter(settings, client)
        assert (await adapter.deliver(payload)).delivered
        assert (await adapter.deliver(payload)).delivered
        assert requests[0].headers["Idempotency-Key"] == requests[1].headers["Idempotency-Key"]
        disabled = ResearchEmailAdapter(
            settings.model_copy(update={"research_email_delivery_enabled": False}), client
        )
        assert (await disabled.deliver(payload)).skipped
        assert len(requests) == 2


@pytest.mark.parametrize("name", list(SCANNER_TOOLS))
async def test_private_scanner_tools_do_not_expand_external_permissions(name: ToolName) -> None:
    gateway = ReadOnlyResearchGateway(
        cast(AsyncSession, object()),
        Settings(_env_file=None),
        IdentityContext(source=IdentitySource.API_KEY),
    )
    with pytest.raises(AppError) as denied:
        await gateway.invoke(ContextSelection(), ToolRequest(name=name, arguments=ToolArguments()))
    assert denied.value.code == "scanner_external_denied"
    with pytest.raises(ValidationError):
        ToolRequest(name=name, arguments=ToolArguments(simulation_id=uuid4()))


def test_frozen_native_configuration_survives_future_template_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.research_scanner.models import ResearchDiscoveryRun
    from app.modules.research_scanner.service import calculation_request

    configured = DiscoveryConfiguration()
    original = template("complete_intelligence").model_copy(
        update={
            "comparison_timeframes": configured.timeframes,
            "history_candles": configured.history_candles,
            "warmup_candles": 0,
        }
    )
    run = ResearchDiscoveryRun(
        workspace_id=uuid4(),
        observation_at=datetime(2026, 5, 10, 10, 35, tzinfo=UTC),
        configuration_json=configured.model_dump(mode="json"),
        native_configuration_json=original.model_dump(mode="json"),
    )

    def unavailable_template(identifier: str) -> StudioConfiguration:
        raise AssertionError("A historical run must read its frozen configuration")

    monkeypatch.setattr("app.modules.research_scanner.service.template", unavailable_template)
    payload = calculation_request(run, uuid4(), uuid4(), Timeframe.FIVE_MINUTES)
    assert payload.configuration == original
    assert payload.configuration.indicators[0].parameters["period"] == 20


async def test_original_quality_changes_invalidate_unchanged_candle_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace
    from app.modules.indicator_studio.datasets import HistoricalFrame
    from app.modules.research_scanner.calculation import verify_recorded_inputs
    from app.modules.research_scanner.discovery import Discovery

    configured = template("complete_intelligence").model_copy(
        update={
            "comparison_timeframes": (Timeframe.FIVE_MINUTES,),
            "history_candles": 300,
            "warmup_candles": 0,
        }
    )
    original = frame(Timeframe.FIVE_MINUTES)
    original = replace(
        original,
        identity=original.identity.model_copy(
            update={"symbol": "TESTUSDT", "market": "spot", "exchange": "binance_public_rest"}
        ),
    )
    payload = request(configured).model_copy(update={"candle_limit": 300, "warmup_candles": 0})
    result = calculate_observation(
        payload, original, (original,), REGISTRY, CalculationCache(64, 8000000, 60), 20000000, 100
    )
    stored = evidence(
        result,
        Discovery(
            EventCategory.MOMENTUM,
            "Synthetic historical evidence",
            (result.indicators[0].evidence_id,),
        ),
        DiscoveryConfiguration(timeframes=(Timeframe.FIVE_MINUTES,)),
    )
    conflicted = replace(
        original,
        quality=original.quality.model_copy(
            update={"status": "CONFLICTED", "conflict_ids": (uuid4(),)}
        ),
    )

    async def instrument_fixture(*args: object) -> tuple[Symbol, DataSource]:
        return Symbol(
            id=original.identity.symbol_id, symbol="TESTUSDT", market_type="crypto"
        ), DataSource(
            id=original.identity.source_id,
            workspace_id=original.identity.workspace_id,
            provider="binance_public_rest",
            source_type="api_polling",
            config_json={"market": "spot"},
            credential_ref_id=None,
        )

    async def frame_fixture(*args: object) -> HistoricalFrame:
        return conflicted

    monkeypatch.setattr("app.modules.research_scanner.calculation.instrument", instrument_fixture)
    monkeypatch.setattr("app.modules.research_scanner.calculation.load_frame", frame_fixture)
    with pytest.raises(AppError) as changed:
        await verify_recorded_inputs(cast(AsyncSession, object()), stored, payload)
    assert changed.value.code == "research_dataset_revision"
