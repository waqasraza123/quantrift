from datetime import timedelta
from uuid import uuid4, uuid5

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.indicator_studio.contracts import CalculationRequest, DrawingWrite, ProfileWrite
from app.modules.indicator_studio.persistence import StudioPersistence
from app.modules.indicator_studio.service import (
    IndicatorStudioService,
    StudioRuntime,
    verify_evidence_inputs,
)
from app.modules.indicator_studio.templates import template
from app.modules.data_sources.models import DataSource
from app.modules.symbols.models import Symbol
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_market_research import OBSERVATION, candle_fixture

pytestmark = pytest.mark.integration


async def test_profile_drawing_ownership_revision_and_restore_cap(
    db_session: AsyncSession,
    workspace: Workspace,
    user: User,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> None:
    settings = Settings(
        _env_file=None, native_indicator_studio_enabled=True, native_indicator_max_drawings=10
    )
    manager = StudioPersistence(db_session, settings, workspace.id, user.id)
    config = template("momentum_research")
    created = await manager.save_profile(ProfileWrite(name="Research", configuration=config))
    saved = await manager.save_profile(
        ProfileWrite(name="Renamed", configuration=config, expected_revision=1), created.id
    )
    assert saved.revision == 2 and saved.name == "Renamed"
    with pytest.raises(AppError) as stale:
        await manager.save_profile(
            ProfileWrite(name="Outdated", configuration=config, expected_revision=1), created.id
        )
    assert stale.value.code == "native_profile_changed"
    foreign_user = User(
        workspace_id=workspace.id, email=f"other-{uuid4()}@example.test", name="Other", role="user"
    )
    db_session.add(foreign_user)
    await db_session.flush()
    foreign = StudioPersistence(db_session, settings, workspace.id, foreign_user.id)
    assert await foreign.profiles(50, 0) == []
    with pytest.raises(AppError):
        await foreign.save_profile(
            ProfileWrite(name="Foreign", configuration=config, expected_revision=2), created.id
        )
    foreign_workspace = StudioPersistence(db_session, settings, uuid4(), user.id)
    assert await foreign_workspace.profiles(50, 0) == []
    payload = DrawingWrite.model_validate(
        {
            "id": uuid4(),
            "source_id": json_data_source.id,
            "symbol_id": eurusd_symbol.id,
            "timeframe": "5m",
            "observation_at": OBSERVATION,
            "tool": "horizontal",
            "points": [{"time": OBSERVATION - timedelta(minutes=5), "price": "100"}],
        }
    )
    drawing = await manager.save_drawing(payload)
    assert not await foreign.drawings(
        eurusd_symbol.id, json_data_source.id, payload.timeframe, OBSERVATION, True
    )
    deleted = await manager.save_drawing(
        payload.model_copy(update={"expected_revision": drawing.revision, "deleted": True})
    )
    for _ in range(10):
        await manager.save_drawing(payload.model_copy(update={"id": uuid4()}))
    with pytest.raises(AppError) as capped:
        await manager.save_drawing(
            payload.model_copy(update={"expected_revision": deleted.revision})
        )
    assert capped.value.code == "native_drawing_limit"
    preference = await manager.save_preference(config, None)
    assert preference.revision == 1
    assert (await manager.preference()).configuration_json == config.model_dump(mode="json")


async def test_saved_native_observation_retains_inputs_and_refuses_changed_data(
    db_session: AsyncSession,
    workspace: Workspace,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> None:
    for timeframe in ("5m", "1h", "4h"):
        rows = candle_fixture([100 + index % 10 for index in range(300)], timeframe)
        for row in rows:
            row.id = uuid5(json_data_source.id, f"native:{timeframe}:{row.timestamp.isoformat()}")
            row.workspace_id, row.symbol_id, row.source_id = (
                workspace.id,
                eurusd_symbol.id,
                json_data_source.id,
            )
        db_session.add_all(rows)
    await db_session.flush()
    settings = Settings(_env_file=None, native_indicator_studio_enabled=True)
    service = IndicatorStudioService(db_session, settings, StudioRuntime(settings))
    payload = CalculationRequest(
        workspace_id=workspace.id,
        source_id=json_data_source.id,
        symbol_id=eurusd_symbol.id,
        timeframe="5m",
        observation_at=OBSERVATION,
        configuration=template("complete_intelligence"),
        candle_limit=100,
        warmup_candles=200,
    )
    saved = await service.save_observation(payload, None)
    evidence = saved.snapshot.native_indicator_evidence
    assert evidence is not None and len(evidence.indicators) == 22
    await verify_evidence_inputs(db_session, workspace.id, evidence)
    older = await service.save_observation(
        payload.model_copy(update={"observation_at": OBSERVATION - timedelta(minutes=5)}), None
    )
    original_repository = service.session
    from app.modules.market_research.repository import MarketResearchRepository

    eligible = await MarketResearchRepository(original_repository).list(
        workspace.id,
        eurusd_symbol.id,
        json_data_source.id,
        25,
        0,
        observation_at_lte=older.snapshot.observation_at,
        native_only=True,
    )
    assert [record.id for record in eligible] == [older.id]
    rows[-1].close += 1
    rows[-1].high = max(rows[-1].high, rows[-1].close)
    await db_session.flush()
    with pytest.raises(AppError) as changed:
        await verify_evidence_inputs(db_session, workspace.id, evidence)
    assert changed.value.code == "native_evidence_changed"
    with pytest.raises(AppError):
        await service.calculate(payload.model_copy(update={"research_snapshot_id": saved.id}))
    with pytest.raises(AppError):
        await verify_evidence_inputs(db_session, uuid4(), evidence)
