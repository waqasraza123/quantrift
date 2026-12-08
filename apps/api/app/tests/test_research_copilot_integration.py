import json
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.dependencies import database_session
from app.main import create_app
from app.modules.ai_research.execution import AssessmentStopped
from app.modules.ai_research.schemas import Claim, EvidenceRecord
from app.modules.ai_research.service import fingerprint
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.auth.models import AuthApiKey
from app.modules.auth.schemas import IdentitySource
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.llm_adapters.structured_chat import StructuredReply
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.memberships.models import WorkspaceMembership
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.execution import CopilotExecution, execute_message
from app.modules.research_copilot.gateway import ReadOnlyResearchGateway
from app.modules.research_copilot.memory import assemble_memory
from app.modules.research_copilot.models import (
    ResearchConversationCall,
    ResearchConversationContext,
    ResearchConversationMessage,
    ResearchConversationSummary,
    ResearchToolExecution,
)
from app.modules.research_copilot.schemas import (
    ContextChange,
    ContextSelection,
    ConversationalAnswer,
    ConversationCreate,
    CopilotConfiguration,
    Intent,
    MemorySummary,
    MessageSubmit,
    Preferences,
    ResolvedContext,
    ToolArguments,
    ToolName,
    ToolPlan,
    ToolRequest,
)
from app.modules.research_copilot.service import CopilotService
from app.modules.research_copilot.tools import ResearchToolRegistry
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_market_research import OBSERVATION, snapshot_fixture

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(scope="session", autouse=True)
def disposable_copilot_database(test_database_url: str) -> None:
    target = urlsplit(test_database_url)
    if (
        target.hostname not in {"localhost", "127.0.0.1", "postgres"}
        or "test" not in target.path.lower()
    ):
        pytest.fail("Copilot integration requires a disposable local test database")


@pytest.fixture
async def copilot(db_session, workspace, user, eurusd_symbol, json_data_source):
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
        research_copilot_enabled=True,
        openai_api_key=SecretStr("synthetic-test-key"),
        llm_default_provider="openai",
        llm_default_model="synthetic-copilot",
        billing_enabled=False,
    )
    service = CopilotService(db_session, settings, workspace.id, user.id)
    create = ConversationCreate(
        workspace_id=workspace.id, request_id=uuid4(), context=ContextSelection(snapshot_id=row.id)
    )
    conversation = await service.create(create)
    factory = async_sessionmaker(
        bind=db_session.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    return service, conversation, create, factory


async def enqueue(copilot, text="Explain the stored price structure."):
    service, conversation, _, _ = copilot
    message = await service.submit(
        conversation.id,
        MessageSubmit(request_id=uuid4(), context_id=conversation.current_context_id, text=text),
    )
    await service.session.commit()
    return message


async def claim(copilot, message):
    service, _, _, _ = copilot
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "research_copilot", "copilot-test-worker", 1
    )
    assert len(jobs) == 1 and jobs[0].id == message.job_id
    return jobs[0]


class RecordedCopilot:
    def __init__(self, fail=None, invalid=False, more=False):
        self.calls, self.fail, self.invalid, self.more = [], fail, invalid, more

    async def invoke(self, schema, instructions, payload):
        self.calls.append((schema.__name__, json.loads(payload), instructions))
        if self.fail:
            raise self.fail
        if schema is ToolPlan:
            parsed = ToolPlan(
                intent=Intent.INDICATORS,
                requests=(ToolRequest(name=ToolName.MOMENTUM, arguments=ToolArguments()),),
                needs_clarification=False,
                clarification="",
            )
        else:
            data = json.loads(payload)
            records = [EvidenceRecord.model_validate(record) for record in data["evidence"]]
            record = next(item for item in records if item.artifact_type == "snapshot")
            contradictory = tuple(
                item.id for item in records if item.payload.get("kind") == "contradiction"
            )
            parsed = ConversationalAnswer(
                summary="The stored structure supports further research.",
                observations=(
                    Claim(
                        kind="observation",
                        text="The stored frame identifies the observed structure.",
                        evidence_ids=("fabricated",) if self.invalid else (record.id,),
                        contradictory_evidence_ids=contradictory,
                        uncertainty="observed",
                    ),
                ),
                contradictions=(),
                education=(),
                limitations=("Historical associations are not forecasts.",),
                unresolved_questions=(),
                visualizations=(),
                additional_requests=(
                    ToolRequest(name=ToolName.STRUCTURE, arguments=ToolArguments()),
                )
                if self.more
                else (),
            )
        return StructuredReply(
            parsed=parsed, input_tokens=25, output_tokens=15, model="mock-provider-revision"
        )


async def execute(copilot, message, job, model):
    service, conversation, _, factory = copilot
    return await execute_message(
        factory,
        service.settings,
        message.id,
        conversation.id,
        service.workspace_id,
        service.user_id,
        job.id,
        job.locked_by,
        job.attempts,
        model,
    )


async def test_conversation_and_submission_are_idempotent_with_stable_order(copilot):
    service, conversation, create, _ = copilot
    assert (await service.create(create)).id == conversation.id
    payload = MessageSubmit(
        request_id=uuid4(),
        context_id=conversation.current_context_id,
        text="Explain the historical structure.",
    )
    first = await service.submit(conversation.id, payload)
    assert (await service.submit(conversation.id, payload)).id == first.id
    rows = (
        await service.session.scalars(
            select(ResearchConversationMessage)
            .where(ResearchConversationMessage.conversation_id == conversation.id)
            .order_by(ResearchConversationMessage.ordinal)
        )
    ).all()
    assert [row.role for row in rows] == ["user", "assistant"] and [
        row.ordinal for row in rows
    ] == [0, 1]
    with pytest.raises(AppError, match="another request"):
        await service.submit(
            conversation.id, payload.model_copy(update={"text": "Different question"})
        )


async def test_context_is_inherited_and_explicit_changes_are_versioned(copilot):
    service, conversation, create, _ = copilot
    old = conversation.current_context_id
    selected = ContextChange(
        request_id=uuid4(),
        selection=ContextSelection(
            snapshot_id=create.context.snapshot_id,
            mode="retrospective",
            evidence_cutoff=OBSERVATION + timedelta(days=1),
        ),
    )
    new = await service.select_context(conversation.id, selected)
    assert (await service.select_context(conversation.id, selected)).id == new.id
    assert (
        new.id != old
        and (await service.context(conversation.id, old)).context_json["selection"]["mode"]
        == "as_of"
    )
    message = await enqueue(copilot)
    assert message.context_id == new.id
    with pytest.raises(AppError, match="Cancel"):
        await service.select_context(
            conversation.id, ContextChange(request_id=uuid4(), selection=create.context)
        )


async def test_full_mock_workflow_persists_validated_evidence_and_actual_usage(copilot):
    service, conversation, _, _ = copilot
    message = await enqueue(copilot)
    job, model = await claim(copilot, message), RecordedCopilot()
    assert await execute(copilot, message, job, model) == "completed"
    await service.session.refresh(message)
    report = await service.read_message(message)
    assert report.response and report.response.validation.valid and report.response.citations
    assert len(report.usage) == 2 and sum(item.input_tokens or 0 for item in report.usage) == 50
    assert len(report.tool_executions) == 1
    assert all(item.model == "mock-provider-revision" for item in report.usage)
    assert await execute(copilot, message, job, model) == "completed" and len(model.calls) == 2
    reloaded = await service.conversation(conversation.id)
    assert reloaded.current_context_id == message.context_id
    followup = await enqueue(copilot, "What about MACD?")
    assert followup.context_id == message.context_id


async def test_completed_messages_and_selected_contexts_are_immutable(copilot):
    service, conversation, _, _ = copilot
    message = await enqueue(copilot)
    await service.cancel(conversation.id, message.id)
    await service.session.commit()
    for entity, identifier, values in (
        (ResearchConversationMessage, message.id, {"status": "queued"}),
        (
            ResearchConversationContext,
            conversation.current_context_id,
            {"context_json": {"forged": True}},
        ),
    ):
        with pytest.raises(DBAPIError):
            async with service.session.begin_nested():
                await service.session.execute(
                    update(entity).where(entity.id == identifier).values(**values)
                )


async def test_cancel_and_retry_preserve_original_and_never_repeat_old_calls(copilot):
    service, conversation, _, _ = copilot
    message = await enqueue(copilot)
    job = await claim(copilot, message)
    await service.cancel(conversation.id, message.id)
    await service.session.commit()
    model = RecordedCopilot()
    assert await execute(copilot, message, job, model) == "cancelled" and not model.calls
    parent = await service.message(conversation.id, message.reply_to_id)
    retry = await service.submit(
        conversation.id,
        MessageSubmit(request_id=uuid4(), context_id=message.context_id, text=parent.text),
        retry_of=message.id,
    )
    assert (
        retry.id != message.id
        and retry.retry_of_id == message.id
        and retry.reply_to_id == parent.id
    )


@pytest.mark.parametrize(
    "failure,invalid,expected",
    [
        (TimeoutError("synthetic timeout"), False, "failed"),
        (None, True, "blocked"),
        (AppError(422, "copilot_model_refusal", "Synthetic refusal"), False, "failed"),
    ],
)
async def test_failure_never_looks_like_validated_completion(copilot, failure, invalid, expected):
    service, _, _, _ = copilot
    message = await enqueue(copilot)
    job = await claim(copilot, message)
    assert (
        await execute(copilot, message, job, RecordedCopilot(fail=failure, invalid=invalid))
        == expected
    )
    await service.session.refresh(message)
    assert (await service.read_message(message)).response is None


async def test_entitlements_are_enforced_before_model_execution(copilot, monkeypatch):
    service, conversation, _, _ = copilot

    async def no_credit(*args):
        raise AppError(402, "subscription_required", "Synthetic quota rejection")

    monkeypatch.setattr("app.modules.research_copilot.service.reserve_credit", no_credit)
    with pytest.raises(AppError, match="quota rejection"):
        await service.submit(
            conversation.id,
            MessageSubmit(
                request_id=uuid4(),
                context_id=conversation.current_context_id,
                text="Explain research",
            ),
        )
    await service.session.rollback()
    assert not (await service.session.scalars(select(ResearchConversationCall))).all()


async def test_disabled_feature_allows_history_but_prevents_new_generation(copilot):
    service, conversation, _, _ = copilot
    service.settings = service.settings.model_copy(update={"research_copilot_enabled": False})
    assert (await service.conversation(conversation.id)).id == conversation.id
    with pytest.raises(AppError, match="disabled"):
        await enqueue(copilot)


async def test_workspace_and_personal_ownership_and_team_membership(copilot):
    service, conversation, _, _ = copilot
    second = User(
        workspace_id=service.workspace_id,
        email=f"other-{uuid4()}@example.test",
        name="Other researcher",
        role="user",
    )
    service.session.add(second)
    team = Workspace(name="Shared research workspace")
    service.session.add(team)
    await service.session.flush()
    other = CopilotService(service.session, service.settings, service.workspace_id, second.id)
    with pytest.raises(AppError, match="unavailable"):
        await other.conversation(conversation.id)
    with pytest.raises(AppError):
        await CopilotService(
            service.session, service.settings, uuid4(), service.user_id
        ).conversation(conversation.id)
    service.session.add(
        WorkspaceMembership(workspace_id=team.id, user_id=service.user_id, role="analyst")
    )
    await service.session.flush()
    shared = CopilotService(service.session, service.settings, team.id, service.user_id)
    created = await shared.create(ConversationCreate(workspace_id=team.id, request_id=uuid4()))
    assert created.user_id == service.user_id and created.workspace_id == team.id


async def test_explicit_preferences_edit_delete_without_inference(copilot):
    service, _, _, _ = copilot
    assert (await service.preferences()).explanation_depth == "standard"
    await service.save_preferences(
        Preferences(explanation_depth="detailed", terminology="technical")
    )
    assert (await service.preferences()).explanation_depth == "detailed"
    await service.save_preferences(None)
    assert (await service.preferences()).terminology == "plain"


async def test_asof_memory_excludes_retrospective_questions_summaries_and_tool_cache(copilot):
    service, conversation, create, _ = copilot
    old = await service.select_context(
        conversation.id,
        ContextChange(
            request_id=uuid4(),
            selection=ContextSelection(
                snapshot_id=create.context.snapshot_id,
                mode="retrospective",
                evidence_cutoff=OBSERVATION + timedelta(days=1),
            ),
        ),
    )
    past = await enqueue(copilot, "FutureOutcomeMarker was recorded later; explain hindsight.")
    from app.modules.research_copilot.schemas import ToolResult

    parent = await service.message(conversation.id, past.reply_to_id)
    future_context = ResolvedContext.model_validate(old.context_json)
    summary = MemorySummary(
        context_id=old.id,
        mode="retrospective",
        evidence_cutoff=future_context.evidence_cutoff,
        message_ids=(parent.id,),
        prior_questions=("FutureOutcomeMarker is hindsight.",),
        evidence_ids=("outcome:future-only",),
        unresolved_questions=(),
    )
    service.session.add(
        ResearchConversationSummary(
            id=uuid4(),
            workspace_id=service.workspace_id,
            context_id=old.id,
            through_ordinal=parent.ordinal,
            summary_json=summary.model_dump(mode="json"),
        )
    )
    service.session.add(
        ResearchToolExecution(
            id=uuid4(),
            workspace_id=service.workspace_id,
            message_id=past.id,
            identity_key=fingerprint({"mode": "retrospective", "marker": "FutureOutcomeMarker"}),
            name="get_research_outcomes",
            status="completed",
            scope_json=old.context_json,
            arguments_json={},
            result_json=ToolResult(
                name=ToolName.OUTCOMES,
                status="INSUFFICIENT_DATA",
                limitations=("FutureOutcomeMarker remains hindsight.",),
            ).model_dump(mode="json"),
        )
    )
    await service.session.flush()
    await service.cancel(conversation.id, past.id)
    await service.session.flush()
    await service.select_context(
        conversation.id, ContextChange(request_id=uuid4(), selection=create.context)
    )
    fresh = await enqueue(copilot, "What was originally observable?")
    selected = ResolvedContext.model_validate(
        (await service.context(conversation.id, fresh.context_id)).context_json
    )
    memory = await assemble_memory(
        service, fresh, selected, CopilotConfiguration.model_validate(fresh.configuration_json)
    )
    assert "FutureOutcomeMarker" not in json.dumps(memory) and str(old.id) not in json.dumps(memory)
    result = await ResearchToolRegistry(service.session, service.settings, selected).invoke(
        ToolRequest(name=ToolName.OUTCOMES, arguments=ToolArguments())
    )
    assert result.status == "TEMPORALLY_UNAVAILABLE"
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(ResearchToolExecution)
            .where(ResearchToolExecution.message_id == fresh.id)
        )
        == 0
    )


async def test_bounded_summary_cannot_reuse_other_context_message_ids(copilot):
    service, conversation, _, _ = copilot
    message = await enqueue(copilot)
    context = ResolvedContext.model_validate(
        (await service.context(conversation.id, message.context_id)).context_json
    )
    for index in range(5):
        await service.cancel(conversation.id, message.id)
        await service.session.commit()
        message = await enqueue(copilot, f"Educational question {index}")
    config = CopilotConfiguration.model_validate(message.configuration_json).model_copy(
        update={"recent_messages": 2}
    )
    memory = await assemble_memory(service, message, context, config)
    assert len(memory["recentMessages"]) <= 2
    assert memory["summary"]["kind"] == "conversation_artifact_not_market_evidence"
    assert len(memory["summary"]["message_ids"]) <= 2
    assert len(memory["previouslySelectedContexts"]) <= 12


async def test_lost_lease_and_expired_queue_never_start_provider(copilot):
    service, _, _, _ = copilot
    message = await enqueue(copilot)
    job, model = await claim(copilot, message), RecordedCopilot()
    job.locked_by = "reclaimed-worker"
    await service.session.commit()
    with pytest.raises(AssessmentStopped):
        await execute_message(
            copilot[3],
            service.settings,
            message.id,
            message.conversation_id,
            service.workspace_id,
            service.user_id,
            job.id,
            "old-worker",
            job.attempts,
            model,
        )
    assert not model.calls
    message.deadline_at = utc_now() - timedelta(seconds=1)
    await service.session.commit()
    assert await execute(copilot, message, job, model) == "failed" and not model.calls


async def test_interrupted_provider_checkpoint_needs_explicit_retry(copilot):
    service, _, _, _ = copilot
    message = await enqueue(copilot)
    job = await claim(copilot, message)
    await execute(copilot, message, job, RecordedCopilot(fail=TimeoutError()))
    calls = (
        await service.session.scalars(
            select(ResearchConversationCall).where(
                ResearchConversationCall.message_id == message.id
            )
        )
    ).all()
    assert len(calls) == 1 and calls[0].status == "interrupted" and calls[0].input_tokens is None
    await service.session.refresh(message)
    assert await execute(copilot, message, job, RecordedCopilot()) == "failed"


async def test_external_gateway_requires_revocable_narrow_read_key_and_audits(copilot):
    service, _, create, _ = copilot
    settings = service.settings.model_copy(
        update={
            "research_copilot_external_enabled": True,
            "research_copilot_external_per_minute": 1,
        }
    )
    key = AuthApiKey(
        workspace_id=service.workspace_id,
        name="Synthetic read key",
        key_hash=uuid4().hex,
        key_prefix="test",
        status="active",
        scopes_json=["analysis.read"],
    )
    service.session.add(key)
    await service.session.flush()
    identity = IdentityContext(source=IdentitySource.API_KEY, api_key=key, scopes=["analysis.read"])
    gateway = ReadOnlyResearchGateway(service.session, settings, identity)
    result = await gateway.invoke(
        create.context, ToolRequest(name=ToolName.MOMENTUM, arguments=ToolArguments())
    )
    assert result.status == "AVAILABLE"
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(ResearchToolExecution)
            .where(ResearchToolExecution.api_key_id == key.id)
        )
        == 1
    )
    with pytest.raises(AppError, match="limit"):
        await gateway.invoke(
            create.context, ToolRequest(name=ToolName.SNAPSHOT, arguments=ToolArguments())
        )
    key.status = "revoked"
    await service.session.commit()
    with pytest.raises(AppError, match="revoked"):
        await gateway.invoke(
            create.context, ToolRequest(name=ToolName.SNAPSHOT, arguments=ToolArguments())
        )


async def test_native_api_export_cancellation_and_owner_authorization(copilot, user, workspace):
    service, conversation, _, _ = copilot
    app = create_app(service.settings)

    async def database():
        yield service.session

    async def identity():
        return IdentityContext(source=IdentitySource.DEV, user=user, workspace=workspace)

    app.dependency_overrides[database_session] = database
    app.dependency_overrides[get_current_identity] = identity
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        base = f"/research-copilot/conversations/{conversation.id}"
        params = {"workspace_id": str(workspace.id)}
        response = await client.post(
            base + "/messages",
            params=params,
            json={
                "requestId": str(uuid4()),
                "contextId": str(conversation.current_context_id),
                "text": "Explain structure",
            },
        )
        assert response.status_code == 202
        message_id = response.json()["id"]
        events = await client.get(base + f"/messages/{message_id}/events", params=params)
        assert events.status_code == 200 and events.json()[0]["event"] == "request_accepted"
        cancelled = await client.post(base + f"/messages/{message_id}/cancel", params=params)
        assert cancelled.json()["status"] == "cancelled" and cancelled.json()["response"] is None
        exported = await client.get(base + "/export", params=params)
        assert exported.json()["contract"] == "research_conversation_export_v1"
        assert (
            exported.json()["messages"][0]["role"] == "user" and exported.json()["contextVersions"]
        )
        assert (await client.get(base, params={"workspace_id": str(uuid4())})).status_code == 403
        assert (await client.delete(base, params=params)).json()["deleted"]
        assert (await client.get(base, params=params)).status_code == 404
    app.dependency_overrides.clear()


async def running_client(copilot, message, job, model):
    service, conversation, _, factory = copilot
    message.status, message.stage, message.started_at, message.deadline_at = (
        "running",
        "context_resolved",
        utc_now(),
        utc_now() + timedelta(minutes=3),
    )
    context = ResolvedContext.model_validate(
        (await service.context(conversation.id, message.context_id)).context_json
    )
    config = CopilotConfiguration.model_validate(message.configuration_json)
    memory = await assemble_memory(service, message, context, config)
    question = await service.message(conversation.id, message.reply_to_id)
    message.input_json = {
        "question": question.text,
        "context": context.model_dump(mode="json"),
        "memory": memory,
    }
    await service.session.commit()
    return CopilotExecution(
        factory,
        service.settings,
        message.id,
        conversation.id,
        service.workspace_id,
        service.user_id,
        job.id,
        job.locked_by,
        job.attempts,
        config,
        context,
        frozenset({context.selection.snapshot_id}),
        model,
    ), memory


async def test_restart_reuses_exact_completed_planner_without_provider_repeat(copilot):
    from app.modules.research_copilot.prompts import TOOL_PURPOSES

    message = await enqueue(copilot)
    job, model = await claim(copilot, message), RecordedCopilot()
    runner, memory = await running_client(copilot, message, job, model)
    payload = {
        "question": message.input_json["question"],
        "context": runner.context.model_dump(mode="json"),
        "memory": memory,
        "approvedTools": TOOL_PURPOSES,
    }
    await runner.call("planner", ToolPlan, payload)
    assert len(model.calls) == 1
    assert await execute(copilot, message, job, model) == "completed"
    assert len(model.calls) == 2


@pytest.mark.parametrize(
    "settings,error",
    [
        ({"research_copilot_max_context_tokens": 4000}, "copilot_context_budget"),
        ({"research_copilot_max_total_tokens": 8000}, "copilot_model_budget"),
        ({"research_copilot_max_tool_calls": 1}, "copilot_tool_budget"),
        ({"research_copilot_max_model_calls": 2}, "copilot_model_budget"),
    ],
)
async def test_context_model_and_tool_budgets_never_publish_partial_answers(
    copilot, settings, error
):
    service, _, _, _ = copilot
    service.settings = service.settings.model_copy(update=settings)
    message = await enqueue(copilot)
    job = await claim(copilot, message)
    assert await execute(copilot, message, job, RecordedCopilot(more=True)) == "incomplete"
    await service.session.refresh(message)
    assert message.error_code == error and message.response_json is None


async def test_model_refusal_and_malformed_output_keep_provider_usage(copilot):
    service, _, _, _ = copilot

    class Refusal:
        async def invoke(self, *args):
            return StructuredReply(parsed=None, refused=True, input_tokens=17, output_tokens=3)

    message = await enqueue(copilot)
    job = await claim(copilot, message)
    assert await execute(copilot, message, job, Refusal()) == "failed"
    await service.session.refresh(message)
    report = await service.read_message(message)
    assert report.usage[0].input_tokens == 17 and report.response is None
    assert report.error_code == "copilot_model_refusal"


async def test_read_only_checkpoint_recovery_reuses_completed_receipt(copilot):
    service, _, _, _ = copilot
    message = await enqueue(copilot)
    job = await claim(copilot, message)
    runner, _ = await running_client(copilot, message, job, RecordedCopilot())
    request = ToolRequest(name=ToolName.STRUCTURE, arguments=ToolArguments())
    first = await runner.run(request)
    second = await runner.run(request)
    assert first == second
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(ResearchToolExecution)
            .where(ResearchToolExecution.message_id == message.id)
        )
        == 1
    )


async def test_native_snapshot_tools_and_missing_selected_research(copilot):
    service, conversation, _, _ = copilot
    selected = ResolvedContext.model_validate(
        (await service.context(conversation.id, conversation.current_context_id)).context_json
    )
    registry = ResearchToolRegistry(service.session, service.settings, selected)
    for name in (ToolName.SNAPSHOT, ToolName.STRUCTURE, ToolName.MOMENTUM, ToolName.VOLUME):
        result = await registry.invoke(ToolRequest(name=name, arguments=ToolArguments()))
        assert result.status == "AVAILABLE" and result.evidence
        assert all(item.available_at <= selected.evidence_cutoff for item in result.evidence)
    result = await registry.invoke(ToolRequest(name=ToolName.SUMMARY, arguments=ToolArguments()))
    assert result.status == "CLARIFICATION_REQUIRED" and not result.evidence
    result = await registry.invoke(ToolRequest(name=ToolName.ASSESSMENT, arguments=ToolArguments()))
    assert result.status == "NOT_FOUND"
    evidence = next(iter(registry.contexts.values())).evidence[0]
    found = await registry.invoke(
        ToolRequest(name=ToolName.EVIDENCE, arguments=ToolArguments(evidence_id=evidence.id))
    )
    assert found.evidence == (evidence,)


async def test_temporal_loader_rejects_later_snapshot_even_if_stored(copilot):
    service, _, create, _ = copilot
    with pytest.raises(AppError, match="unavailable at the active cutoff"):
        await SnapshotContextLoader(service.session, service.settings, service.workspace_id).load(
            create.context.snapshot_id, "as_of", OBSERVATION - timedelta(minutes=5)
        )


async def test_usage_reservation_and_first_call_debit_happen_once_per_attempt(copilot, monkeypatch):
    service, conversation, _, _ = copilot
    reservations, consumed, required = [], [], []

    async def reserve(session, settings, workspace_id, operation_id, kind):
        reservations.append(operation_id)

    async def require(session, settings, workspace_id, operation_id, *, allow_consumed=False):
        required.append(allow_consumed)

    async def consume(session, settings, workspace_id, operation_id):
        assert session.in_transaction()
        consumed.append(operation_id)

    monkeypatch.setattr("app.modules.research_copilot.service.reserve_credit", reserve)
    monkeypatch.setattr("app.modules.research_copilot.execution.require_reservation", require)
    monkeypatch.setattr(
        "app.modules.research_copilot.execution.consume_reservation_in_transaction", consume
    )
    payload = MessageSubmit(
        request_id=uuid4(), context_id=conversation.current_context_id, text="Explain momentum."
    )
    first = await service.submit(conversation.id, payload)
    assert (await service.submit(conversation.id, payload)).id == first.id
    await service.session.commit()
    job = await claim(copilot, first)
    assert await execute(copilot, first, job, RecordedCopilot()) == "completed"
    assert reservations == [first.id] and consumed == [first.id] and required == [False, True]


async def test_existing_worker_completes_mock_copilot_job(copilot, monkeypatch):
    from app.modules.research_copilot.jobs import handle_copilot_job

    service, _, _, factory = copilot
    message = await enqueue(copilot)
    job, model = await claim(copilot, message), RecordedCopilot()
    monkeypatch.setattr(
        "app.modules.research_copilot.execution.OpenAIStructuredChat", lambda *args, **kwargs: model
    )
    result = await handle_copilot_job(
        job, service.session, settings=service.settings, factory=factory
    )
    assert result.result_json["status"] == "completed" and len(model.calls) == 2
    await service.session.refresh(job)
    assert job.status == "completed"
