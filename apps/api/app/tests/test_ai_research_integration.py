from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.context import ResearchContextBuilder
from app.modules.ai_research.execution import DurableResearchClient, execute_assessment
from app.modules.ai_research.models import ResearchAssessment, ResearchAssessmentCall
from app.modules.ai_research.provider import ModelReply
from app.modules.ai_research.schemas import (
    AgentConfiguration,
    AgentRole,
    AssessmentRequest,
    Contract,
    ResearchContext,
    SpecialistBundle,
)
from app.modules.ai_research.service import ResearchAssessmentService, fingerprint
from app.modules.data_sources.models import DataSource
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.symbols.models import Symbol
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_ai_research import ScriptedAgents
from app.tests.unit.test_market_research import OBSERVATION, snapshot_fixture

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(scope="session", autouse=True)
def disposable_ai_research_database(test_database_url: str) -> None:
    target = urlsplit(test_database_url)
    if (
        target.hostname not in {"localhost", "127.0.0.1", "postgres"}
        or "test" not in target.path.lower()
    ):
        pytest.fail("AI research integration requires a disposable local test database")


@pytest.fixture
async def assessment_context(
    db_session: AsyncSession,
    workspace: Workspace,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
):
    snapshot = snapshot_fixture().model_copy(
        update={
            "workspace_id": workspace.id,
            "symbol_id": eurusd_symbol.id,
            "source_id": json_data_source.id,
            "symbol": eurusd_symbol.symbol,
        }
    )
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=workspace.id,
        symbol_id=eurusd_symbol.id,
        source_id=json_data_source.id,
        observation_at=OBSERVATION,
        engine_version=snapshot.engine_version,
        configuration_hash=fingerprint(snapshot.configuration.model_dump()),
        identity_key=uuid4().hex,
        snapshot_json=snapshot.model_dump(mode="json"),
    )
    db_session.add(row)
    await db_session.flush()
    settings = Settings(
        _env_file=None,
        ai_research_enabled=True,
        market_research_enabled=True,
        llm_default_provider="openai",
        llm_default_model="mock-research",
        openai_api_key=SecretStr("synthetic-test-key"),
        billing_enabled=False,
    )
    service = ResearchAssessmentService(db_session, settings)
    request = AssessmentRequest(workspace_id=workspace.id, snapshot_id=row.id, request_id=uuid4())
    factory = async_sessionmaker(
        bind=db_session.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    return service, request, factory


async def claim(service: ResearchAssessmentService, run: ResearchAssessment) -> JobQueueItem:
    await service.session.commit()
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "research_assessments", "mock-assessment-worker", 1
    )
    assert len(jobs) == 1 and jobs[0].id == run.job_id
    return jobs[0]


class RecordedModel:
    def __init__(self, context: ResearchContext) -> None:
        self.agents = ScriptedAgents(context)
        self.calls = 0

    async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply:
        self.calls += 1
        output = await self.agents.evaluate(role, 0, schema, {})
        return ModelReply(
            parsed=output, input_tokens=50, output_tokens=30, model="mock-provider-revision"
        )


async def test_submission_identity_request_aliases_and_workspace_isolation(
    assessment_context,
) -> None:
    service, request, _ = assessment_context
    first = await service.submit(request)
    duplicate = await service.submit(request)
    alias = await service.submit(request.model_copy(update={"request_id": uuid4()}))
    assert first.id == duplicate.id == alias.id
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(ResearchAssessment)
            .where(ResearchAssessment.workspace_id == request.workspace_id)
        )
        == 1
    )
    with pytest.raises(AppError, match="not found"):
        await service.get(uuid4(), first.id)
    with pytest.raises(AppError, match="different assessment"):
        await service.submit(request.model_copy(update={"execution_mode": "detailed"}))
    with pytest.raises(AppError, match="not found"):
        await ResearchContextBuilder(service.session, 200000, service.settings).build(
            request.model_copy(update={"workspace_id": uuid4()})
        )


async def test_complete_mock_graph_usage_and_immutable_results(assessment_context) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    model = RecordedModel(ResearchContext.model_validate(run.context_json))
    status = await execute_assessment(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        model,
    )
    assert status == "completed" and model.calls == 4
    await service.session.refresh(run)
    result = await service.read(run)
    assert result.assessment and result.validation and result.validation.valid
    assert len(result.specialists) == 4
    assert sum(item.input_tokens or 0 for item in result.usage) == 200
    assert all(item.model == "mock-provider-revision" for item in result.usage)
    async with service.session.begin_nested():
        with pytest.raises(DBAPIError):
            await service.session.execute(
                update(ResearchAssessment)
                .where(ResearchAssessment.id == run.id)
                .values(stage="tampered")
            )
    again = await execute_assessment(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        model,
    )
    assert again == "completed" and model.calls == 4


async def test_intentional_reassessment_preserves_previous_run(assessment_context) -> None:
    service, request, _ = assessment_context
    first = await service.submit(request)
    await service.cancel(request.workspace_id, first.id)
    await service.session.flush()
    second = await service.submit(
        request.model_copy(update={"request_id": uuid4(), "reassessment_of": first.id})
    )
    assert second.id != first.id and second.reassessment_of == first.id
    assert first.status == "cancelled"


async def test_cancellation_prevents_provider_calls_and_releases_reservation(
    assessment_context, monkeypatch
) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    await service.cancel(run.workspace_id, run.id)
    await service.session.commit()
    model = RecordedModel(ResearchContext.model_validate(run.context_json))
    assert (
        await execute_assessment(
            factory,
            service.settings,
            run.id,
            run.workspace_id,
            job.id,
            job.locked_by,
            job.attempts,
            model,
        )
        == "cancelled"
    )
    assert model.calls == 0


async def test_restart_reuses_completed_roles_without_repeated_provider_calls(
    assessment_context,
) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    context = ResearchContext.model_validate(run.context_json)
    model = RecordedModel(context)
    run.status, run.started_at, run.deadline_at = (
        "running",
        utc_now(),
        utc_now() + timedelta(minutes=3),
    )
    await service.session.commit()
    client = DurableResearchClient(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        AgentConfiguration.model_validate(run.configuration_json),
        model,
    )
    payload = {"context": context.model_dump(mode="json")}
    first = await client.evaluate(AgentRole.COMPACT, 0, SpecialistBundle, payload)
    assert first and model.calls == 1
    status = await execute_assessment(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        model,
    )
    assert status == "completed" and model.calls == 4


async def test_uncertain_call_cannot_be_automatically_replayed(assessment_context) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    context = ResearchContext.model_validate(run.context_json)
    run.status, run.started_at, run.deadline_at = (
        "running",
        utc_now(),
        utc_now() + timedelta(minutes=3),
    )
    await service.session.commit()
    model = RecordedModel(context)
    client = DurableResearchClient(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        AgentConfiguration.model_validate(run.configuration_json),
        model,
    )

    class TimeoutModel:
        async def invoke(self, *args: object) -> ModelReply:
            raise TimeoutError("Mock interrupted response")

    client.model = TimeoutModel()
    payload = {"context": context.model_dump(mode="json")}
    with pytest.raises(TimeoutError):
        await client.evaluate(AgentRole.COMPACT, 0, SpecialistBundle, payload)
    client.model = model
    with pytest.raises(AppError, match="uncertain or failed"):
        await client.evaluate(AgentRole.COMPACT, 0, SpecialistBundle, payload)
    assert model.calls == 0


@pytest.mark.parametrize(
    "settings,code",
    [
        ({"max_calls": 4}, "research_call_budget"),
        ({"max_total_tokens": 1000}, "research_token_budget"),
    ],
)
async def test_budget_exhaustion_never_skips_required_review(
    assessment_context, settings, code
) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    configuration = AgentConfiguration.model_validate(run.configuration_json).model_copy(
        update=settings
    )
    job = await claim(service, run)
    run.status, run.started_at, run.deadline_at = (
        "running",
        utc_now(),
        utc_now() + timedelta(minutes=3),
    )
    await service.session.commit()
    client = DurableResearchClient(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        configuration,
        RecordedModel(ResearchContext.model_validate(run.context_json)),
    )
    if code == "research_call_budget":
        for index in range(4):
            service.session.add(
                ResearchAssessmentCall(
                    id=uuid4(),
                    workspace_id=run.workspace_id,
                    assessment_id=run.id,
                    role=f"reserved_{index}",
                    revision=0,
                    status="completed",
                    input_hash="x",
                    model="mock",
                    reserved_tokens=1,
                    input_tokens=1,
                    output_tokens=1,
                    output_json={},
                )
            )
        await service.session.commit()
    with pytest.raises(AppError) as failure:
        await client.evaluate(AgentRole.COMPACT, 0, SpecialistBundle, {"context": run.context_json})
    assert failure.value.code == code


async def test_expired_lease_stops_before_provider_call(assessment_context) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    job.locked_until = utc_now() - timedelta(seconds=1)
    run.status, run.deadline_at = "running", utc_now() + timedelta(minutes=3)
    await service.session.commit()
    model = RecordedModel(ResearchContext.model_validate(run.context_json))
    from app.modules.ai_research.execution import AssessmentStopped

    with pytest.raises(AssessmentStopped):
        await execute_assessment(
            factory,
            service.settings,
            run.id,
            run.workspace_id,
            job.id,
            job.locked_by,
            job.attempts,
            model,
        )
    assert model.calls == 0


@pytest.mark.parametrize(
    "refused,expected", [(False, "research_malformed_output"), (True, "research_model_refusal")]
)
async def test_malformed_or_refused_outputs_preserve_usage_without_final_assessment(
    assessment_context, refused, expected
) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)

    class InvalidModel:
        async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply:
            return ModelReply(parsed=None, input_tokens=40, output_tokens=10, refused=refused)

    result = await execute_assessment(
        factory,
        service.settings,
        run.id,
        run.workspace_id,
        job.id,
        job.locked_by,
        job.attempts,
        InvalidModel(),
    )
    assert result == "failed"
    await service.session.refresh(run)
    read = await service.read(run)
    assert read.error_code == expected and read.assessment is None
    assert read.usage[0].input_tokens == 40 and read.usage[0].output_tokens == 10


async def test_queue_deadline_never_invokes_model(assessment_context) -> None:
    service, request, factory = assessment_context
    run = await service.submit(request)
    run.deadline_at = utc_now() - timedelta(seconds=1)
    job = await claim(service, run)
    model = RecordedModel(ResearchContext.model_validate(run.context_json))
    assert (
        await execute_assessment(
            factory,
            service.settings,
            run.id,
            run.workspace_id,
            job.id,
            job.locked_by,
            job.attempts,
            model,
        )
        == "failed"
    )
    assert model.calls == 0
    await service.session.refresh(run)
    assert run.error_code == "research_queue_deadline"


async def test_failed_or_cancelled_runs_with_provider_calls_are_accounted(
    assessment_context, monkeypatch
) -> None:
    service, request, _ = assessment_context
    run = await service.submit(request)
    charged = []

    async def record_charge(session, settings, operation_id, *, success):
        charged.append((operation_id, success))

    monkeypatch.setattr("app.modules.ai_research.service.finish_credit", record_charge)
    await service.cancel(run.workspace_id, run.id)
    await service.session.flush()
    await service.settle(run)
    assert charged[-1] == (run.billing_operation_id, False)
    service.session.add(
        ResearchAssessmentCall(
            id=uuid4(),
            workspace_id=run.workspace_id,
            assessment_id=run.id,
            role="specialists",
            revision=0,
            status="interrupted",
            input_hash="x",
            model="mock",
            reserved_tokens=100,
            output_json=None,
        )
    )
    await service.session.flush()
    await service.settle(run)
    assert charged[-1] == (run.billing_operation_id, True)


async def test_disabled_feature_and_cross_snapshot_reassessment_are_rejected(
    assessment_context,
) -> None:
    service, request, _ = assessment_context
    service.settings.ai_research_enabled = False
    with pytest.raises(AppError) as failure:
        await service.submit(request)
    assert failure.value.code == "ai_research_unavailable"
    service.settings.ai_research_enabled = True
    run = await service.submit(request)
    with pytest.raises(AppError, match="same immutable snapshot"):
        await service.submit(
            request.model_copy(
                update={"request_id": uuid4(), "snapshot_id": uuid4(), "reassessment_of": run.id}
            )
        )


async def test_as_of_withholds_subsequent_outcomes_retrospective_labels_them(
    assessment_context,
) -> None:
    from app.modules.market_research.models import MarketResearchOutcome

    service, request, _ = assessment_context
    service.session.add(
        MarketResearchOutcome(
            id=uuid4(),
            workspace_id=request.workspace_id,
            snapshot_id=request.snapshot_id,
            horizon_candles=12,
            evaluation_version="synthetic_outcome_v1",
            evaluated_at=OBSERVATION + timedelta(hours=1),
            result_json={"changePct": "2"},
        )
    )
    await service.session.flush()
    builder = ResearchContextBuilder(service.session, 200000, service.settings)
    contemporaneous = await builder.build(request)
    assert not any(item.artifact_type == "outcome" for item in contemporaneous.evidence)
    retrospective = await builder.build(
        request.model_copy(
            update={"mode": "retrospective", "evidence_cutoff": OBSERVATION + timedelta(hours=2)}
        )
    )
    later = [item for item in retrospective.evidence if item.artifact_type == "outcome"]
    assert len(later) == 1 and later[0].phase == "subsequent"
    assert later[0].available_at == OBSERVATION + timedelta(hours=1)


async def test_research_api_permissions_history_cancellation_and_disabled_states(
    assessment_context,
) -> None:
    from collections.abc import AsyncIterator
    from httpx import ASGITransport, AsyncClient
    from app.dependencies import database_session
    from app.main import create_app

    service, payload, _ = assessment_context
    settings = service.settings.model_copy(
        update={"auth_enabled": False, "rate_limit_enabled": False}
    )
    application = create_app(settings)

    async def dependency() -> AsyncIterator[AsyncSession]:
        yield service.session

    application.dependency_overrides[database_session] = dependency
    base = "/market-research/assessments"
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://test"
    ) as client:
        response = await client.post(base, json=payload.model_dump(mode="json", by_alias=True))
        assert response.status_code == 202
        identifier = response.json()["id"]
        duplicate = await client.post(base, json=payload.model_dump(mode="json", by_alias=True))
        assert duplicate.status_code == 202 and duplicate.json()["id"] == identifier
        history = await client.get(
            base,
            params={
                "workspace_id": str(payload.workspace_id),
                "snapshot_id": str(payload.snapshot_id),
            },
        )
        assert history.status_code == 200 and len(history.json()) == 1
        wrong = await client.get(f"{base}/{identifier}", params={"workspace_id": str(uuid4())})
        assert wrong.status_code in {403, 404}
        bounded = await client.get(
            base,
            params={
                "workspace_id": str(payload.workspace_id),
                "snapshot_id": str(payload.snapshot_id),
                "limit": 100,
            },
        )
        assert bounded.status_code == 422
        cancelled = await client.post(
            f"{base}/{identifier}/cancel", params={"workspace_id": str(payload.workspace_id)}
        )
        assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["assessment"] is None
        summary = await client.get(
            f"{base}/{identifier}/summary", params={"workspace_id": str(payload.workspace_id)}
        )
        assert summary.status_code == 200 and summary.json()["readOnly"] is True
        settings.ai_research_enabled = False
        unavailable = await client.get(f"{base}/availability")
        assert unavailable.status_code == 200 and unavailable.json()["available"] is False
        rejected = await client.post(
            base,
            json=payload.model_copy(
                update={"request_id": uuid4(), "reassessment_of": payload.snapshot_id}
            ).model_dump(mode="json", by_alias=True),
        )
        assert rejected.status_code == 503
        saved = await client.get(
            f"{base}/{identifier}", params={"workspace_id": str(payload.workspace_id)}
        )
        assert saved.status_code == 200


async def test_invalid_review_references_are_not_published_as_approved_findings(
    assessment_context,
) -> None:
    from app.modules.ai_research.schemas import CriticalReview

    service, request, factory = assessment_context
    service.settings.ai_research_revision_allowance = 0
    run = await service.submit(request)
    job = await claim(service, run)

    class InvalidReviewModel(RecordedModel):
        async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply:
            reply = await super().invoke(role, schema, payload)
            if role in {AgentRole.CONTRARIAN, AgentRole.REVIEWER}:
                review = CriticalReview(
                    verdict="APPROVED",
                    findings=[
                        {
                            "severity": "information",
                            "challenged_claim": "A claim was reviewed.",
                            "explanation": "Evidence is supposedly available.",
                            "evidence_ids": ["fabricated-review-reference"],
                            "required_correction": "",
                        }
                    ],
                    limitations=["Uncertain interpretation."],
                )
                return ModelReply(parsed=review, input_tokens=20, output_tokens=10)
            return reply

    model = InvalidReviewModel(ResearchContext.model_validate(run.context_json))
    assert (
        await execute_assessment(
            factory,
            service.settings,
            run.id,
            run.workspace_id,
            job.id,
            job.locked_by,
            job.attempts,
            model,
        )
        == "blocked"
    )
    await service.session.refresh(run)
    report = await service.read(run)
    assert report.assessment is None and report.reviewer is None and report.contrarian is None
    assert report.validation and not report.validation.valid


async def test_existing_worker_handler_completes_mock_assessment_with_fenced_job(
    assessment_context, monkeypatch
) -> None:
    from app.modules.ai_research.jobs import handle_research_assessment_job

    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    model = RecordedModel(ResearchContext.model_validate(run.context_json))
    monkeypatch.setattr(
        "app.modules.ai_research.execution.OpenAIResearchModel",
        lambda settings, configuration: model,
    )
    result = await handle_research_assessment_job(
        job, service.session, settings=service.settings, factory=factory
    )
    assert result.result_json["status"] == "completed" and model.calls == 4
    await service.session.refresh(job)
    assert job.status == "completed"
    await service.session.refresh(run)
    assert (await service.read(run)).assessment is not None


async def test_worker_lease_theft_cancels_outstanding_model_and_prevents_publication(
    assessment_context, monkeypatch
) -> None:
    import asyncio
    from app.modules.ai_research.execution import AssessmentStopped
    from app.modules.ai_research.jobs import handle_research_assessment_job

    service, request, factory = assessment_context
    run = await service.submit(request)
    job = await claim(service, run)
    started, release = asyncio.Event(), asyncio.Event()

    class PendingModel:
        calls = 0

        async def invoke(self, role: AgentRole, schema: type[Contract], payload: str) -> ModelReply:
            self.calls += 1
            started.set()
            await release.wait()
            raise AssertionError("A cancelled provider call must not continue")

    model = PendingModel()
    monkeypatch.setattr(
        "app.modules.ai_research.execution.OpenAIResearchModel",
        lambda settings, configuration: model,
    )
    task = asyncio.create_task(
        handle_research_assessment_job(
            job, service.session, settings=service.settings, factory=factory
        )
    )
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        job.locked_by, job.attempts = "replacement-worker", job.attempts + 1
        job.locked_until = utc_now() + timedelta(minutes=1)
        await service.session.commit()
        with pytest.raises(AssessmentStopped):
            await asyncio.wait_for(task, timeout=5)
        assert model.calls == 1
        await service.session.refresh(run)
        assert (await service.read(run)).assessment is None
        calls = (
            await service.session.scalars(
                select(ResearchAssessmentCall).where(ResearchAssessmentCall.assessment_id == run.id)
            )
        ).all()
        assert len(calls) == 1 and calls[0].status == "interrupted"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
