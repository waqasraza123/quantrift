import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import AppEnvironment, Settings
from app.modules.advanced_features.service import AdvancedFeatureSnapshotService
from app.modules.market_sessions.schemas import MarketSessionContextRead
from app.modules.market_sessions.service import MarketSessionService
from app.modules.setup_context.service import SetupContextService
from app.modules.starter_content.builder import STEPS, StarterContentBuilder
from app.modules.workspaces.models import Workspace

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_synthetic_historical_run_materializes_setup_inputs(
    db_session: AsyncSession, workspace: Workspace
) -> None:
    settings = Settings(_env_file=None, app_env=AppEnvironment.TEST)
    builder = StarterContentBuilder(db_session, settings, workspace.id)
    await builder.prepare_definitions()
    await builder.prepare_step(STEPS.index("candles:BTCUSDT:1h"))
    await builder.prepare_analysis("BTCUSDT")
    run = await builder.analysis("BTCUSDT")
    assert run is not None

    market_sessions = MarketSessionService(db_session, settings)
    persisted_context = await market_sessions.create_for_analysis_run(run.id)
    context = MarketSessionContextRead.model_validate(
        await market_sessions.get_for_analysis_run(run.id)
    )
    assert context.id == persisted_context.id
    assert context.context_time == run.end_time

    await builder.prepare_evidence("BTCUSDT")
    snapshot_service = AdvancedFeatureSnapshotService(db_session, settings)
    snapshot = await snapshot_service.get_for_analysis_run(run.id)
    setup = await SetupContextService(db_session, settings).get_for_analysis_run(run.id)
    assert snapshot.workspace_id == setup.workspace_id == workspace.id
    assert setup.analysis_run_id == snapshot.analysis_run_id == run.id
    availability = setup.metadata_json["artifactAvailability"]
    assert isinstance(availability, dict)
    assert availability["advancedFeatureSnapshot"] is True
    assert availability["marketSession"] is True
    assert (await snapshot_service.generate_for_analysis_run(run.id)).id == snapshot.id


@pytest.mark.asyncio
async def test_starter_checkpoint_rolls_back_internal_commits(
    db_session: AsyncSession, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.errors import AppError
    from app.modules.data_sources.models import DataSource
    from app.modules.starter_content.builder import sample_source_id
    from app.modules.starter_content.service import StarterContentService

    workspace_id = workspace.id

    async def interrupted_step(builder: StarterContentBuilder, _step: int) -> None:
        builder.session.add(
            DataSource(
                id=sample_source_id(workspace_id),
                workspace_id=workspace_id,
                name="Interrupted fixture",
                source_type="json_import",
                provider="test_fixture",
                status="active",
            )
        )
        await builder.session.commit()
        raise AppError(409, "synthetic_interruption", "Simulated interruption")

    monkeypatch.setattr(StarterContentBuilder, "prepare_step", interrupted_step)
    settings = Settings(_env_file=None, app_env=AppEnvironment.TEST)
    service = StarterContentService(db_session, settings, workspace_id)
    with pytest.raises(AppError, match="Simulated interruption"):
        await service.advance(expected_step=0)
    state = await service.status(True)
    assert state.step == 0
    assert not state.busy
    assert await db_session.get(DataSource, sample_source_id(workspace_id)) is None


@pytest.mark.asyncio
async def test_starter_checkpoints_complete_with_synthetic_candles(
    db_session: AsyncSession, workspace: Workspace
) -> None:
    from app.modules.starter_content.service import StarterContentService

    settings = Settings(_env_file=None, app_env=AppEnvironment.TEST)
    service = StarterContentService(db_session, settings, workspace.id)
    for step in range(len(STEPS)):
        status = await service.advance(expected_step=step)
        assert status.step == step + 1
    assert status.status == "ready"
    assert status.sample_data


@pytest.mark.asyncio
async def test_global_playbook_seed_cannot_read_or_replace_legacy_workspace_rows(
    db_session: AsyncSession, workspace: Workspace
) -> None:
    from app.modules.memberships.scope import active_workspace
    from app.modules.operator_playbooks.service import OperatorPlaybookService, default_playbooks

    settings = Settings(
        _env_file=None, app_env=AppEnvironment.TEST, operator_playbook_seed_enabled=True
    )
    private = default_playbooks(settings.operator_playbook_version)[0]
    private.workspace_id = workspace.id
    private.name = "Private legacy rule"
    db_session.add(private)
    await db_session.commit()

    token = active_workspace.set(workspace.id)
    try:
        service = OperatorPlaybookService(db_session, settings)
        seeded = await service.seed_playbooks()
        assert len(seeded) == 2
        assert all(item.workspace_id is None for item in seeded)
        assert (await service.get_playbook(private.key)).id != private.id
        assert (await service.seed_playbooks())[0].id == seeded[0].id
    finally:
        active_workspace.reset(token)
