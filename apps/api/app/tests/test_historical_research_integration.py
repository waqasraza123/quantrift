from collections.abc import AsyncIterator
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID, uuid5
from typing import Any, cast

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import AppEnvironment, Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.dependencies import database_session
from app.main import create_app
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.charts import observation_charts
from app.modules.backtest_experiments.research.jobs import (
    handle_historical_research_job,
    reconcile_exhausted_research_jobs,
)
from app.modules.backtest_experiments.research.models import (
    ResearchExperimentObservation,
    ResearchExperimentOutcomeReference,
)
from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.backtest_experiments.research.service import HistoricalResearchService
from app.modules.backtest_experiments.service import BacktestExperimentService
from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.data_sources.models import DataSource
from app.modules.job_queue.dispatcher import JobQueueDispatcher, JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.symbols.models import Symbol
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_historical_research import START
from app.tests.unit.test_market_research import configuration

pytestmark = pytest.mark.integration


def state(run: BacktestExperimentRun) -> dict[str, Any]:
    assert run.research_state_json is not None
    return cast(dict[str, Any], run.research_state_json)


@pytest.fixture(scope="session", autouse=True)
def local_research_database(test_database_url: str) -> None:
    target = urlsplit(test_database_url)
    if (
        target.hostname not in {"localhost", "127.0.0.1", "postgres"}
        or "test" not in target.path.lower()
    ):
        pytest.fail("Historical research integration requires a disposable local test database")


@pytest.fixture
async def historical_context(
    db_session: AsyncSession,
    workspace: Workspace,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> tuple[HistoricalResearchService, ResearchExperimentCreate]:
    for timeframe in (Timeframe.FIVE_MINUTES, Timeframe.ONE_HOUR):
        duration = timeframe_duration(timeframe)
        for index in range(-40, 25):
            stamp = START + duration * index
            price = Decimal(100 + index % 7)
            db_session.add(
                Candle(
                    id=uuid5(json_data_source.id, f"{timeframe.value}:{stamp.isoformat()}"),
                    workspace_id=workspace.id,
                    symbol_id=eurusd_symbol.id,
                    source_id=json_data_source.id,
                    timeframe=timeframe.value,
                    timestamp=stamp,
                    open=price,
                    high=price + 1,
                    low=price - 1,
                    close=price,
                    volume=Decimal(10),
                    is_final=True,
                )
            )
    await db_session.flush()
    settings = Settings(
        _env_file=None,
        app_env=AppEnvironment.TEST,
        historical_research_enabled=True,
        market_research_enabled=True,
        historical_research_batch_size=2,
        auth_enabled=False,
        rate_limit_enabled=False,
    )
    request = ResearchExperimentCreate(
        workspace_id=workspace.id,
        name="Disposable research",
        series=[{"symbol_id": eurusd_symbol.id, "source_id": json_data_source.id}],
        start_at=START,
        end_at=START + timedelta(hours=2),
        data_cutoff_at=START + timedelta(hours=3),
        partition_boundaries=[START + timedelta(minutes=40), START + timedelta(minutes=80)],
        horizons_minutes=[15],
        research_configuration=configuration(),
        deviation_period=3,
        sample_requirements={"minimum": 2, "moderate": 5, "large": 10},
    )
    return HistoricalResearchService(db_session, settings), request


async def process_one(service: HistoricalResearchService, run_id: UUID) -> None:
    queue = JobQueueService(service.session, service.settings)
    jobs = await queue.claim_jobs(
        "historical_research", "test-research-worker", limit=1, commit=False
    )
    assert len(jobs) == 1 and jobs[0].payload_json["experimentId"] == str(run_id)

    async def handler(job: JobQueueItem, session: AsyncSession) -> JobQueueHandlerResult:
        return await handle_historical_research_job(job, session, settings=service.settings)

    dispatcher = JobQueueDispatcher(service.session, queue, {"research.replay": handler})
    await dispatcher.dispatch_job(jobs[0].id, "test-research-worker")


async def finish_research(
    service: HistoricalResearchService, request: ResearchExperimentCreate, run_id: UUID
) -> BacktestExperimentRun:
    for _ in range(request.total_observations + 2):
        await process_one(service, run_id)
        run = await service.get(request.workspace_id, run_id)
        if run.status in {"completed", "completed_with_warnings", "failed", "cancelled"}:
            return run
    raise AssertionError("Bounded replay did not reach a terminal checkpoint")


async def test_submission_replay_restart_and_snapshot_reuse(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    run = await service.submit(request)
    repeated = await service.submit(request)
    assert run.id == repeated.id
    await process_one(service, run.id)
    assert service.read(run).results is None
    restarted = HistoricalResearchService(db_session, service.settings)
    completed = await finish_research(restarted, request, run.id)
    assert completed.status in {"completed", "completed_with_warnings"}
    assert state(completed)["processedObservations"] == request.total_observations
    assert (
        await db_session.scalar(select(func.count()).select_from(ResearchExperimentObservation))
        == request.total_observations
    )
    snapshots_before = await db_session.scalar(
        select(func.count()).select_from(MarketResearchSnapshot)
    )
    revised_statistics = request.model_copy(update={"cohort_dimensions": ("symbol",)})
    second = await service.submit(revised_statistics)
    await finish_research(service, revised_statistics, second.id)
    assert (
        await db_session.scalar(select(func.count()).select_from(MarketResearchSnapshot))
        == snapshots_before
    )
    for reference in (
        await db_session.scalars(
            select(ResearchExperimentOutcomeReference).where(
                ResearchExperimentOutcomeReference.status == "eligible"
            )
        )
    ).all():
        observation = await db_session.get(ResearchExperimentObservation, reference.observation_id)
        assert observation is not None
        from app.modules.walk_forward_validation.research import partition_for

        assert (
            reference.outcome_end_at <= partition_for(observation.observed_at, request).window_end
        )


async def test_cancellation_is_terminal_and_does_not_publish_partial_results(
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    run = await service.submit(request)
    await process_one(service, run.id)
    cancelled = await service.cancel(request.workspace_id, run.id)
    assert cancelled.status == "cancelled" and service.read(cancelled).results is None
    cursor = state(cancelled)["cursor"]
    await process_one(service, run.id)
    assert state(cancelled)["cursor"] == cursor
    with pytest.raises(AppError):
        await service.retry(request.workspace_id, run.id, "Should not resume cancelled research")


async def test_immutable_configuration_memberships_and_results(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    run = await service.submit(request)
    await process_one(service, run.id)
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(BacktestExperimentRun)
                .where(BacktestExperimentRun.id == run.id)
                .values(filters_json={})
            )
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(update(ResearchExperimentObservation).values(features_json={}))
    completed = await finish_research(service, request, run.id)
    assert completed.status != "failed"
    with pytest.raises(DBAPIError):
        async with db_session.begin_nested():
            await db_session.execute(
                update(BacktestExperimentRun)
                .where(BacktestExperimentRun.id == run.id)
                .values(research_state_json={})
            )


async def test_missing_future_horizons_and_partition_crossings_are_explicit(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    row = await db_session.scalar(
        select(Candle).where(
            Candle.workspace_id == request.workspace_id,
            Candle.source_id == request.series[0].source_id,
            Candle.timeframe == "5m",
            Candle.timestamp == START + timedelta(minutes=35),
        )
    )
    assert row is not None
    await db_session.delete(row)
    await db_session.flush()
    run = await service.submit(request)
    completed = await finish_research(service, request, run.id)
    assert completed.status == "completed_with_warnings"
    references = (await db_session.scalars(select(ResearchExperimentOutcomeReference))).all()
    assert any(item.status == "insufficient_data" for item in references)
    assert any(item.exclusion_reason == "outcome_crosses_partition" for item in references)
    assert all(item.outcome_id is None for item in references if item.status != "eligible")


async def test_expired_final_attempt_is_reconciled_and_retry_preserves_checkpoint(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    run = await service.submit(request)
    job = await db_session.get(JobQueueItem, UUID(str(state(run)["jobId"])))
    assert job is not None
    job.status, job.locked_by, job.attempts, job.locked_until = (
        "running",
        "crashed-worker",
        job.max_attempts,
        utc_now() - timedelta(seconds=1),
    )
    await db_session.flush()
    await reconcile_exhausted_research_jobs(db_session, service.settings)
    assert run.status == "failed" and job.status == "dead_letter"
    await service.retry(request.workspace_id, run.id, "Recover after a process crash")
    assert state(run)["cursor"] == 0 and state(run)["generation"] == 1
    completed = await finish_research(service, request, run.id)
    assert completed.status in {"completed", "completed_with_warnings"}


@pytest.fixture
async def historical_client(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> AsyncIterator[AsyncClient]:
    service, _ = historical_context
    app = create_app(service.settings)

    async def session_override() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[database_session] = session_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_workspace_isolation_exports_and_legacy_api_compatibility(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
    historical_client: AsyncClient,
) -> None:
    service, request = historical_context
    response = await historical_client.post(
        "/backtest-experiments/research/runs", json=request.model_dump(mode="json", by_alias=True)
    )
    assert response.status_code == 202
    run_id = UUID(response.json()["id"])
    run = await finish_research(service, request, run_id)
    foreign = Workspace(name="Foreign historical workspace")
    db_session.add(foreign)
    await db_session.flush()
    for suffix in ("", "/statistics", "/export", "/summary", "/observations"):
        result = await historical_client.get(
            f"/backtest-experiments/research/runs/{run.id}{suffix}",
            params={"workspace_id": str(foreign.id)},
        )
        assert result.status_code in {403, 404}
    exported = await historical_client.get(
        f"/backtest-experiments/research/runs/{run.id}/export",
        params={"workspace_id": str(request.workspace_id), "limit": 2},
    )
    assert exported.status_code == 200 and "attachment" in exported.headers["content-disposition"]
    assert exported.json()["experiment"]["datasetIdentity"] == run.filters_json["datasetIdentity"]
    assert len(exported.json()["membershipPage"]["observations"]) == 2
    assert exported.json()["membershipPage"]["nextOffset"] == 2
    legacy = await historical_client.get(
        "/backtest-experiments/runs", params={"workspace_id": str(request.workspace_id)}
    )
    assert legacy.status_code == 200 and not any(
        item["id"] == str(run.id) for item in legacy.json()
    )
    assert (
        await BacktestExperimentService(db_session).list_experiment_runs(request.workspace_id, 10)
        == []
    )


async def test_historical_chart_boundaries_and_input_corrections(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    service, request = historical_context
    run = await service.submit(request)
    completed = await finish_research(service, request, run.id)
    assert completed.status != "failed"
    observation = (await service.repository.observations(request.workspace_id, run.id, 0, 1))[0]
    chart = await observation_charts(service, request.workspace_id, run.id, observation.id, 15)
    chart = cast(dict[str, Any], chart)
    assert chart["originalCandles"] and chart["futureCandles"]
    assert all(
        item["timestamp"] < observation.observed_at.isoformat() for item in chart["originalCandles"]
    )
    assert all(
        item["timestamp"] >= observation.observed_at.isoformat() for item in chart["futureCandles"]
    )
    row = await db_session.scalar(
        select(Candle).where(
            Candle.workspace_id == request.workspace_id,
            Candle.timeframe == "5m",
            Candle.timestamp == START - timedelta(minutes=5),
        )
    )
    assert row is not None
    row.close = row.open + Decimal("0.5")
    await db_session.flush()
    with pytest.raises(AppError) as caught:
        await observation_charts(service, request.workspace_id, run.id, observation.id, 15)
    assert caught.value.code == "research_chart_history_changed"


async def test_disabled_experiments_and_foreign_sources_do_not_enqueue(
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
    db_session: AsyncSession,
) -> None:
    service, request = historical_context
    disabled = HistoricalResearchService(
        db_session, service.settings.model_copy(update={"historical_research_enabled": False})
    )
    with pytest.raises(AppError) as disabled_error:
        await disabled.submit(request)
    assert disabled_error.value.code == "historical_research_disabled"
    foreign = Workspace(name="Foreign dataset workspace")
    db_session.add(foreign)
    await db_session.flush()
    source = DataSource(
        workspace_id=foreign.id,
        name="Foreign historical source",
        source_type="json_import",
        provider="test_fixture",
        status="active",
        config_json={},
    )
    db_session.add(source)
    await db_session.flush()
    selection = request.series[0].model_copy(update={"source_id": source.id})
    with pytest.raises(AppError) as source_error:
        await service.submit(request.model_copy(update={"series": (selection,)}))
    assert source_error.value.code == "research_series_not_found"
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(JobQueueItem)
            .where(JobQueueItem.job_type == "research.replay")
        )
        == 0
    )


async def test_recorded_engine_version_cannot_be_silently_upgraded(
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.backtest_experiments.research import jobs

    service, request = historical_context
    run = await service.submit(request)
    with monkeypatch.context() as patch:
        patch.setattr(jobs, "ENGINE_VERSION", "unregistered-future-engine")
        await process_one(service, run.id)
    assert (
        run.status == "failed"
        and run.error_message is not None
        and "versions are unavailable" in run.error_message
    )
    assert state(run)["cursor"] == 0
    assert (
        await db_session.scalar(select(func.count()).select_from(ResearchExperimentObservation))
        == 0
    )
    await service.retry(request.workspace_id, run.id, "Registered original engine restored")
    completed = await finish_research(service, request, run.id)
    assert completed.status in {"completed", "completed_with_warnings"}


async def test_transient_batch_failure_rolls_back_membership_before_retry(
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typing import Any
    from app.modules.backtest_experiments.research import jobs

    service, request = historical_context
    run = await service.submit(request)
    original = jobs.replay_observation

    async def interrupted(*args: Any, **kwargs: Any) -> None:
        await original(*args, **kwargs)
        raise RuntimeError("simulated failure after observation persistence")

    with monkeypatch.context() as patch:
        patch.setattr(jobs, "replay_observation", interrupted)
        await process_one(service, run.id)
    assert state(run)["cursor"] == 0
    assert (
        await db_session.scalar(select(func.count()).select_from(ResearchExperimentObservation))
        == 0
    )
    job = await db_session.get(JobQueueItem, UUID(str(state(run)["jobId"])))
    assert job is not None and job.status == "retrying"
    job.available_at = utc_now()
    await db_session.flush()
    completed = await finish_research(service, request, run.id)
    assert completed.status in {"completed", "completed_with_warnings"}
    assert (
        await db_session.scalar(select(func.count()).select_from(ResearchExperimentObservation))
        == request.total_observations
    )


async def test_expired_replay_lease_cannot_be_revived_before_processing(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
) -> None:
    from app.core.errors import AppError

    service, request = historical_context
    run = await service.submit(request)
    queue = JobQueueService(db_session, service.settings)
    job = (await queue.claim_jobs("historical_research", "expired-worker", 1, commit=False))[0]
    job.locked_until = utc_now() - timedelta(seconds=1)
    await db_session.flush()
    previous_deadline = job.locked_until
    with pytest.raises(AppError) as error:
        await handle_historical_research_job(job, db_session, settings=service.settings)
    assert error.value.code == "research_job_lease_lost"
    assert job.locked_until == previous_deadline and state(run)["cursor"] == 0


async def test_replay_batch_that_exceeds_lease_does_not_publish_observations(
    db_session: AsyncSession,
    historical_context: tuple[HistoricalResearchService, ResearchExperimentCreate],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.errors import AppError
    from app.modules.backtest_experiments.research import jobs as replay_jobs

    service, request = historical_context
    run = await service.submit(request)
    identifier = run.id
    queue = JobQueueService(db_session, service.settings)
    job = (await queue.claim_jobs("historical_research", "slow-worker", 1, commit=False))[0]
    original = replay_jobs.replay_observation
    expired_at = utc_now() + timedelta(seconds=service.settings.job_queue_lock_seconds + 60)

    async def slow_observation(*args: Any, **kwargs: Any) -> Any:
        result = await original(*args, **kwargs)
        monkeypatch.setattr(replay_jobs, "utc_now", lambda: expired_at)
        return result

    monkeypatch.setattr(replay_jobs, "replay_observation", slow_observation)
    with pytest.raises(AppError) as error:
        await handle_historical_research_job(job, db_session, settings=service.settings)
    assert error.value.code == "research_job_lease_lost"
    restored = await service.get(request.workspace_id, identifier)
    assert state(restored)["cursor"] == 0
    observations = (
        await db_session.scalars(
            select(ResearchExperimentObservation).where(
                ResearchExperimentObservation.experiment_id == identifier
            )
        )
    ).all()
    assert not observations
