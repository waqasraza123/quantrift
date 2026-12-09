from datetime import timedelta
from decimal import Decimal
from typing import cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.auth.identity import IdentityContext
from app.modules.auth.schemas import IdentitySource
from app.modules.indicator_studio.contracts import CalculationRequest
from app.modules.indicator_studio.copilot import NativeEvidenceReader
from app.modules.indicator_studio.service import IndicatorStudioService, StudioRuntime
from app.modules.indicator_studio.templates import template
from app.modules.indicators.native.evidence import (
    NativeIndicatorEvidence,
    NativeObservationEvidence,
    NativeReading,
)
from app.modules.paper_lab.models import PaperSimulationRun
from app.modules.paper_lab.schemas import Costs, RunConfiguration, Series
from app.modules.research_copilot.gateway import ReadOnlyResearchGateway
from app.modules.research_copilot.schemas import (
    ContextSelection,
    NATIVE_TOOLS,
    ToolArguments,
    ToolName,
    ToolRequest,
)
from app.tests.unit.test_market_research import (
    OBSERVATION,
    SOURCE,
    SYMBOL,
    WORKSPACE,
    snapshot_fixture,
)
from app.tests.unit.test_research_copilot import context, resolved


@pytest.mark.parametrize("name", list(NATIVE_TOOLS))
async def test_native_tools_do_not_expand_external_integration(name: ToolName) -> None:
    gateway = ReadOnlyResearchGateway(
        cast(AsyncSession, object()),
        Settings(_env_file=None),
        IdentityContext(source=IdentitySource.API_KEY),
    )
    with pytest.raises(AppError) as denied:
        await gateway.invoke(ContextSelection(), ToolRequest(name=name, arguments=ToolArguments()))
    assert denied.value.code == "native_external_denied"
    with pytest.raises(ValidationError):
        ToolRequest(name=name, arguments=ToolArguments(simulation_id=uuid4()))


async def test_native_reader_retrieves_saved_values_without_recalculation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected = resolved(context())
    instance_id = uuid4()
    native = NativeObservationEvidence(
        observation_at=OBSERVATION,
        dataset_identity="fixture",
        calculation_identity="versioned-fixture",
        configuration={"timeframe": "5m"},
        indicators=(
            NativeIndicatorEvidence(
                instance_id=instance_id,
                indicator_id="rsi",
                calculation_version="native_indicators_v1",
                parameters={"period": 14},
                status="ready",
                definition={"name": "Wilder RSI"},
                readings=(
                    NativeReading(output_id="value", value=Decimal(42), previous_value=Decimal(40)),
                ),
                explanation="RSI was recovering.",
            ),
        ),
        limitations=(),
    )
    snapshot = snapshot_fixture().model_copy(update={"native_indicator_evidence": native})
    verify = AsyncMock()
    monkeypatch.setattr("app.modules.indicator_studio.copilot.verify_evidence_inputs", verify)
    reader = NativeEvidenceReader(
        cast(AsyncSession, object()), Settings(_env_file=None, native_indicator_studio_enabled=True)
    )
    request = ToolRequest(
        name=ToolName.NATIVE_READINGS, arguments=ToolArguments(indicator_instance_id=instance_id)
    )
    result = await reader.invoke(request, snapshot, selected.selection.snapshot_id, selected)
    assert result.status == "AVAILABLE" and len(result.evidence) == 1
    assert result.evidence[0].payload["readings"][0]["value"] == "42"
    assert result.evidence[0].available_at == OBSERVATION
    verify.assert_awaited_once()
    earlier = selected.model_copy(update={"evidence_cutoff": OBSERVATION - timedelta(minutes=5)})
    assert (
        await reader.invoke(request, snapshot, selected.selection.snapshot_id, earlier)
    ).status == "TEMPORALLY_UNAVAILABLE"


async def test_replay_indicators_require_exact_clock_native_timeframe_and_pinned_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(_env_file=None, native_indicator_studio_enabled=True)
    config = RunConfiguration(
        timeframe="5m",
        start_at=OBSERVATION - timedelta(hours=5),
        end_at=OBSERVATION + timedelta(hours=1),
        series=(Series(symbol_id=SYMBOL, source_id=SOURCE),),
        costs=Costs(),
        starting_balance="1000",
        currency="USDT",
    )
    row = PaperSimulationRun(
        id=uuid4(),
        workspace_id=WORKSPACE,
        replay_at=OBSERVATION,
        configuration_json=config.model_dump(mode="json"),
    )
    session = AsyncMock(spec=AsyncSession)
    session.scalar.return_value = row
    pins = AsyncMock(return_value={})
    monkeypatch.setattr("app.modules.paper_lab.data.window", pins)
    service = IndicatorStudioService(session, settings, StudioRuntime(settings))
    payload = CalculationRequest(
        workspace_id=WORKSPACE,
        source_id=SOURCE,
        symbol_id=SYMBOL,
        timeframe="5m",
        observation_at=OBSERVATION,
        configuration=template().model_copy(update={"comparison_timeframes": (config.timeframe,)}),
        simulation_id=row.id,
    )
    available = await service.simulation_scope(payload, uuid4())
    assert available == 61
    assert pins.await_args.kwargs["pinned"] is True
    assert pins.await_args.args[4] < OBSERVATION
    with pytest.raises(AppError) as future:
        await service.simulation_scope(
            payload.model_copy(update={"observation_at": OBSERVATION + timedelta(minutes=5)}),
            uuid4(),
        )
    assert future.value.code == "native_simulation_clock"
    with pytest.raises(AppError):
        await service.simulation_scope(
            payload.model_copy(update={"configuration": template()}), uuid4()
        )
    pins.side_effect = AppError(409, "paper_changed_history", "Pinned data changed.")
    with pytest.raises(AppError) as changed:
        await service.simulation_scope(payload, uuid4())
    assert changed.value.code == "paper_changed_history"
    session.scalar.return_value = None
    with pytest.raises(AppError):
        await service.simulation_scope(payload, uuid4())
