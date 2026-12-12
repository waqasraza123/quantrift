from collections.abc import AsyncIterator
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import uuid5

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import AppEnvironment, Settings
from app.core.errors import AppError
from app.dependencies import database_session
from app.main import create_app
from app.modules.analysis.models import AnalysisAuditLog, AnalysisRun
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.auth.schemas import IdentitySource
from app.modules.candles.models import Candle
from app.modules.data_sources.models import DataSource
from app.modules.market_research.models import MarketResearchOutcome, MarketResearchSnapshot
from app.modules.market_research.outcomes import ResearchOutcomeService
from app.modules.market_research.schemas import ResearchOutcomeCreate, ResearchSnapshotCreate
from app.modules.market_research.service import MarketResearchService
from app.modules.symbols.models import Symbol
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_market_research import OBSERVATION, candle_fixture, configuration

pytestmark = pytest.mark.integration


@pytest.fixture(scope="session", autouse=True)
def research_disposable_target(test_database_url: str) -> None:
    parsed = urlsplit(test_database_url)
    if (
        parsed.hostname not in {"localhost", "127.0.0.1", "postgres"}
        or "test" not in parsed.path.lower()
    ):
        pytest.fail("Research integration requires a disposable local PostgreSQL test database")


@pytest.fixture
async def research_context(
    db_session: AsyncSession,
    workspace: Workspace,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> tuple[MarketResearchService, ResearchSnapshotCreate]:
    rows = [*candle_fixture([100] * 40), *candle_fixture([100] * 40, "1h")]
    for row in rows:
        row.id = uuid5(json_data_source.id, f"{row.timeframe}:{row.timestamp.isoformat()}")
        row.workspace_id, row.source_id, row.symbol_id = (
            workspace.id,
            json_data_source.id,
            eurusd_symbol.id,
        )
    db_session.add_all(rows)
    await db_session.flush()
    service = MarketResearchService(
        db_session, Settings(_env_file=None, market_research_enabled=True)
    )
    payload = ResearchSnapshotCreate(
        workspace_id=workspace.id,
        source_id=json_data_source.id,
        symbol_id=eurusd_symbol.id,
        observation_at=OBSERVATION,
        configuration=configuration(),
    )
    return service, payload


async def test_snapshot_identity_replay_and_immutable_storage(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, payload = research_context
    first = await service.create(payload)
    before = first.snapshot.model_dump(mode="json")

    def forbidden_calculation(*args: object, **kwargs: object) -> object:
        raise AssertionError("Duplicate research recomputed indicators")

    monkeypatch.setattr(
        "app.modules.market_research.service.MarketResearchEngine.build", forbidden_calculation
    )
    repeated = await service.create(payload)
    assert first.id == repeated.id
    assert before == repeated.snapshot.model_dump(mode="json")
    assert await db_session.scalar(select(func.count()).select_from(MarketResearchSnapshot)) == 1
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(MarketResearchSnapshot)
                .where(
                    MarketResearchSnapshot.id == first.id,
                )
                .values(snapshot_json={})
            )
    stored = await service.repository.get(payload.workspace_id, first.id)
    assert stored is not None and stored.snapshot_json


async def test_changed_inputs_require_explicit_revision(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
) -> None:
    service, payload = research_context
    first = await service.create(payload)
    row = await db_session.scalar(
        select(Candle)
        .where(
            Candle.workspace_id == payload.workspace_id,
            Candle.source_id == payload.source_id,
            Candle.timeframe == "5m",
        )
        .order_by(Candle.timestamp)
    )
    assert row is not None
    await db_session.delete(row)
    await db_session.flush()
    with pytest.raises(AppError) as caught:
        await service.create(payload)
    assert caught.value.code == "research_inputs_changed"
    revised = await service.create(
        payload.model_copy(
            update={
                "configuration": payload.configuration.model_copy(update={"revision": "2"}),
            }
        )
    )
    assert revised.id != first.id
    assert revised.snapshot.lower.quality.status == "INSUFFICIENT_DATA"
    assert first.snapshot.lower.quality.status == "READY"


async def test_research_workspace_and_source_isolation(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
    research_client: AsyncClient,
) -> None:
    service, payload = research_context
    record = await service.create(payload)
    foreign_workspace = Workspace(name="Other research workspace")
    db_session.add(foreign_workspace)
    await db_session.flush()
    foreign_source = DataSource(
        workspace_id=foreign_workspace.id,
        name="Other source",
        source_type="json_import",
        provider="test",
        status="active",
        config_json={},
    )
    db_session.add(foreign_source)
    await db_session.flush()
    with pytest.raises(AppError) as caught:
        await service.create(payload.model_copy(update={"source_id": foreign_source.id}))
    assert caught.value.code == "research_source_not_found"
    assert await service.repository.get(foreign_workspace.id, record.id) is None
    response = await research_client.get(
        f"/market-research/snapshots/{record.id}",
        params={"workspace_id": str(foreign_workspace.id)},
    )
    assert response.status_code in {403, 404}


async def test_separate_outcomes_are_bounded_and_cannot_rewrite_research(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
) -> None:
    service, payload = research_context
    record = await service.create(payload)
    original = record.snapshot.model_dump(mode="json")
    rows = []
    for index in range(13):
        stamp = OBSERVATION + timedelta(minutes=index * 5)
        close = Decimal(101 + index) if index < 12 else Decimal(1000)
        rows.append(
            Candle(
                id=uuid5(payload.source_id, stamp.isoformat()),
                workspace_id=payload.workspace_id,
                symbol_id=payload.symbol_id,
                source_id=payload.source_id,
                timeframe="5m",
                timestamp=stamp,
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=Decimal(10),
                is_final=True,
            )
        )
    db_session.add_all(rows)
    await db_session.flush()
    outcome_service = ResearchOutcomeService(db_session)
    evaluation = ResearchOutcomeCreate(
        horizon_candles=12, evaluated_at=OBSERVATION + timedelta(hours=1)
    )
    outcome = await outcome_service.evaluate(payload.workspace_id, record.id, evaluation)
    assert (
        outcome.result["finalClose"] == "112.0000000000"
        or Decimal(str(outcome.result["finalClose"])) == 112
    )
    assert Decimal(str(outcome.result["highestHigh"])) == 113
    repeated = await outcome_service.evaluate(payload.workspace_id, record.id, evaluation)
    assert repeated.id == outcome.id
    assert await db_session.scalar(select(func.count()).select_from(MarketResearchOutcome)) == 1
    stored = await service.repository.get(payload.workspace_id, record.id)
    assert stored is not None
    assert service.read(stored).snapshot.model_dump(mode="json") == original
    with pytest.raises(AppError) as caught:
        await outcome_service.evaluate(
            payload.workspace_id,
            record.id,
            ResearchOutcomeCreate(horizon_candles=12, evaluated_at=OBSERVATION),
        )
    assert caught.value.code == "research_outcome_not_mature"


async def test_missing_future_intervals_prevent_outcome_labels(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
) -> None:
    service, payload = research_context
    record = await service.create(payload)
    with pytest.raises(AppError) as caught:
        await ResearchOutcomeService(db_session).evaluate(
            payload.workspace_id,
            record.id,
            ResearchOutcomeCreate(
                horizon_candles=12, evaluated_at=OBSERVATION + timedelta(hours=1)
            ),
        )
    assert caught.value.code == "research_outcome_incomplete"
    assert await db_session.scalar(select(func.count()).select_from(MarketResearchOutcome)) == 0


async def test_disabled_research_does_not_mutate_existing_analysis(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
) -> None:
    _, payload = research_context
    disabled = MarketResearchService(
        db_session, Settings(_env_file=None, market_research_enabled=False)
    )
    with pytest.raises(AppError) as caught:
        await disabled.create(payload)
    assert caught.value.code == "market_research_disabled"
    assert await db_session.scalar(select(func.count()).select_from(MarketResearchSnapshot)) == 0


@pytest.fixture
async def research_client(db_session: AsyncSession, workspace: Workspace) -> AsyncIterator[AsyncClient]:
    app = create_app(
        Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            market_research_enabled=True,
            auth_enabled=False,
            rate_limit_enabled=False,
        )
    )

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    async def test_identity() -> IdentityContext:
        return IdentityContext(source=IdentitySource.DEV, workspace=workspace, membership_role="owner")

    app.dependency_overrides[database_session] = session_override
    app.dependency_overrides[get_current_identity] = test_identity
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def test_bounded_api_replay_reuses_immutable_observations(
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
    research_client: AsyncClient,
) -> None:
    service, payload = research_context
    request = {
        **payload.model_dump(mode="json", by_alias=True),
        "endAt": payload.observation_at.isoformat(),
        "observationAt": (payload.observation_at - timedelta(minutes=5)).isoformat(),
        "maxObservations": 2,
    }
    first = await research_client.post("/market-research/replay", json=request)
    assert first.status_code == 200
    assert len(first.json()) == 2
    assert first.json()[1]["snapshot"]["lower"]["quality"]["status"] == "READY"
    second = await research_client.post("/market-research/replay", json=request)
    assert second.status_code == 200 and first.json() == second.json()
    assert len(await service.repository.list(payload.workspace_id, None, None, 25, 0)) == 2
    invalid = await research_client.post(
        "/market-research/replay", json={**request, "maxObservations": 26}
    )
    assert invalid.status_code == 422


async def test_analysis_and_replay_links_share_research_without_duplicating_signals(
    db_session: AsyncSession,
    research_context: tuple[MarketResearchService, ResearchSnapshotCreate],
) -> None:
    service, payload = research_context
    runs = [
        AnalysisRun(
            workspace_id=payload.workspace_id,
            symbol_id=payload.symbol_id,
            source_id=payload.source_id,
            timeframe="5m",
            start_time=OBSERVATION - timedelta(hours=1),
            end_time=OBSERVATION - timedelta(minutes=5),
            analysis_mode=mode,
            status="completed",
            engine_version="existing-analysis",
            rule_set_version="existing-rules",
        )
        for mode in ("historical", "replay")
    ]
    db_session.add_all(runs)
    await db_session.flush()
    first = await service.for_analysis(payload.workspace_id, runs[0].id, payload.configuration)
    repeated = await service.for_analysis(payload.workspace_id, runs[0].id, payload.configuration)
    replay = await service.for_analysis(payload.workspace_id, runs[1].id, payload.configuration)
    assert first.id == repeated.id == replay.id
    assert first.snapshot.observation_at == OBSERVATION
    for run in runs:
        linked = await service.analysis_snapshots(payload.workspace_id, run.id)
        assert len(linked) == 1 and linked[0].id == first.id
        assert run.status == "completed" and run.engine_version == "existing-analysis"
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(AnalysisAuditLog)
            .where(
                AnalysisAuditLog.event_type == "market_research_snapshot_linked",
            )
        )
        == 2
    )
    assert await db_session.scalar(select(func.count()).select_from(MarketResearchSnapshot)) == 1
