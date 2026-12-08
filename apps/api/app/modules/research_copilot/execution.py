import asyncio
import json
import logging
import time
from datetime import timedelta
from uuid import UUID, uuid4

from openai import APITimeoutError, AuthenticationError, RateLimitError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.artifacts import artifact_object, artifact_rows
from app.modules.ai_research.execution import AssessmentStopped
from app.modules.ai_research.schemas import Contract, NumericClaim, ResearchContext
from app.modules.ai_research.service import fingerprint
from app.modules.ai_research.validation import models
from app.modules.billing.usage import consume_reservation_in_transaction, require_reservation
from app.modules.job_queue.models import JobQueueItem
from app.modules.llm_adapters.structured_chat import OpenAIStructuredChat, StructuredChat
from app.modules.research_copilot.context import eligible_memory_context
from app.modules.research_copilot.graph import ConversationState, build_conversation_graph
from app.modules.research_copilot.memory import assemble_memory
from app.modules.research_copilot.models import (
    ResearchConversationCall,
    ResearchConversationMessage,
    ResearchToolExecution,
)
from app.modules.research_copilot.prompts import ANSWER, PLANNER, TOOL_PURPOSES
from app.modules.research_copilot.schemas import (
    CompletedResponse,
    CopilotConfiguration,
    Intent,
    ResolvedContext,
    TERMINAL,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.service import CopilotService, availability
from app.modules.research_copilot.tools import ResearchToolRegistry
from app.modules.research_copilot.validation import build_citations, validate_answer


logger = logging.getLogger(__name__)


class CopilotExecution:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        message_id: UUID,
        conversation_id: UUID,
        workspace_id: UUID,
        user_id: UUID,
        job_id: UUID,
        worker_id: str,
        attempt: int,
        config: CopilotConfiguration,
        context: ResolvedContext,
        allowed_snapshots: frozenset[UUID],
        model: StructuredChat | None = None,
    ) -> None:
        self.factory, self.settings, self.message_id, self.conversation_id = (
            factory,
            settings,
            message_id,
            conversation_id,
        )
        self.workspace_id, self.user_id, self.job_id, self.worker_id, self.attempt = (
            workspace_id,
            user_id,
            job_id,
            worker_id,
            attempt,
        )
        self.config, self.context, self.allowed_snapshots, self.model = (
            config,
            context,
            allowed_snapshots,
            model,
        )
        self.contexts: dict[UUID, ResearchContext] = {}

    def service(self, session: AsyncSession) -> CopilotService:
        return CopilotService(session, self.settings, self.workspace_id, self.user_id)

    async def lease(
        self, session: AsyncSession, *, deadline: bool = True
    ) -> ResearchConversationMessage:
        manager = self.service(session)
        conversation = await manager.conversation(self.conversation_id, lock=True)
        message = await manager.message(self.conversation_id, self.message_id, lock=True)
        job = await session.get(
            JobQueueItem, self.job_id, with_for_update=True, populate_existing=True
        )
        if (
            message.status != "running"
            or message.job_id != self.job_id
            or job is None
            or job.workspace_id != self.workspace_id
            or job.status != "running"
            or job.attempts != self.attempt
            or job.locked_by != self.worker_id
            or job.locked_until is None
            or job.locked_until <= utc_now()
        ):
            raise AssessmentStopped("Copilot worker lease or message ownership was lost")
        if conversation.current_context_id != message.context_id:
            raise AssessmentStopped("The explicit conversation context changed")
        if deadline and (message.deadline_at is None or message.deadline_at <= utc_now()):
            raise AppError(
                408, "copilot_deadline", "Conversational response deadline was exceeded."
            )
        return message

    async def stage(self, stage: str) -> None:
        async with self.factory() as session:
            message = await self.lease(session)
            message.stage = stage
            await self.service(session).event(message, stage)
            await session.commit()
        logger.info(
            "research_copilot_stage",
            extra={
                "workspace_id": str(self.workspace_id),
                "message_id": str(self.message_id),
                "stage": stage,
            },
        )

    async def call(self, key: str, schema: type[Contract], payload: dict[str, object]) -> Contract:
        instructions = PLANNER if key == "planner" else ANSWER
        if self.config.prompt_hash != fingerprint(
            {"planner": PLANNER, "answer": ANSWER, "tools": TOOL_PURPOSES}
        ) or self.config.endpoint_hash != fingerprint(self.settings.openai_base_url):
            raise AppError(
                409,
                "copilot_configuration_changed",
                "Saved model instructions or endpoint changed; explicitly retry under the new configuration.",
            )
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        input_size = (
            len(serialized.encode())
            + len(instructions.encode())
            + len(json.dumps(schema.model_json_schema()).encode())
            + 1024
        )
        if (
            len(serialized.encode()) > self.config.max_context_bytes
            or input_size > self.config.max_context_tokens
        ):
            raise AppError(
                422,
                "copilot_context_budget",
                "Bounded conversation context exceeds the configured conservative token or byte limit.",
            )
        identity = fingerprint(
            {"input": payload, "instructions": instructions, "schema": schema.model_json_schema()}
        )
        if self.model is None:
            self.model = OpenAIStructuredChat(
                self.settings,
                model=self.config.model,
                temperature=self.config.temperature,
                timeout=self.config.call_timeout_seconds,
                max_output_tokens=self.config.max_output_tokens,
            )
        async with self.factory() as session:
            message = await self.lease(session)
            enabled, reason = availability(self.settings)
            if not enabled:
                raise AppError(503, "copilot_unavailable", reason or "Copilot is unavailable.")
            calls = list(
                (
                    await session.scalars(
                        select(ResearchConversationCall)
                        .where(ResearchConversationCall.message_id == message.id)
                        .order_by(ResearchConversationCall.created_at)
                    )
                ).all()
            )
            existing = next((call for call in calls if call.call_key == key), None)
            if existing:
                if existing.input_hash != identity:
                    raise AppError(
                        409,
                        "copilot_checkpoint_changed",
                        "Saved conversational model inputs differ from the requested checkpoint.",
                    )
                if existing.status == "completed" and existing.output_json is not None:
                    return schema.model_validate(existing.output_json)
                raise AppError(
                    409,
                    "copilot_call_interrupted",
                    "A previous provider attempt has an unknown or failed result; explicit retry is required.",
                )
            reserved = input_size + self.config.max_output_tokens
            used = sum(
                call.input_tokens + call.output_tokens
                if call.input_tokens is not None and call.output_tokens is not None
                else call.reserved_tokens
                for call in calls
            )
            if (
                len(calls) >= self.config.max_model_calls
                or used + reserved > self.config.max_total_tokens
            ):
                raise AppError(
                    422,
                    "copilot_model_budget",
                    "Model call or total token budget was exhausted before validation.",
                )
            await require_reservation(
                session, self.settings, self.workspace_id, message.id, allow_consumed=bool(calls)
            )
            if not calls:
                await consume_reservation_in_transaction(
                    session, self.settings, self.workspace_id, message.id
                )
            call = ResearchConversationCall(
                id=uuid4(),
                workspace_id=self.workspace_id,
                message_id=message.id,
                call_key=key,
                input_hash=identity,
                model=self.config.model,
                status="started",
                reserved_tokens=reserved,
            )
            session.add(call)
            await self.lease(session)
            await session.commit()
            identifier = call.id
            remaining = max(0.01, (message.deadline_at - utc_now()).total_seconds())
        started = time.perf_counter()
        reply = None
        try:
            async with asyncio.timeout(min(remaining, self.config.call_timeout_seconds)):
                reply = await self.model.invoke(schema, instructions, serialized)
            if reply.refused:
                raise AppError(
                    422, "copilot_model_refusal", "The model declined this conversational request."
                )
            if reply.parsed is None:
                raise AppError(
                    422,
                    "copilot_malformed_output",
                    "The provider returned malformed structured output.",
                )
            output = schema.model_validate(reply.parsed.model_dump())
        except BaseException:
            async with self.factory() as session:
                call = await session.get(ResearchConversationCall, identifier, with_for_update=True)
                if call and call.status == "started":
                    call.status = "interrupted" if reply is None else "failed"
                    call.latency_ms = int((time.perf_counter() - started) * 1000)
                    if reply:
                        call.input_tokens, call.output_tokens, call.model = (
                            reply.input_tokens,
                            reply.output_tokens,
                            (reply.model or self.config.model)[:120],
                        )
                    await session.commit()
            raise
        async with self.factory() as session:
            call = await session.get(ResearchConversationCall, identifier, with_for_update=True)
            if call is None or call.status != "started":
                raise AssessmentStopped("The provider invocation checkpoint is unavailable")
            call.output_json, call.status = output.model_dump(mode="json"), "completed"
            call.input_tokens, call.output_tokens, call.model = (
                reply.input_tokens,
                reply.output_tokens,
                (reply.model or self.config.model)[:120],
            )
            call.latency_ms = int((time.perf_counter() - started) * 1000)
            await session.commit()
        async with self.factory() as session:
            await self.lease(session)
            calls = (
                await session.scalars(
                    select(ResearchConversationCall).where(
                        ResearchConversationCall.message_id == self.message_id
                    )
                )
            ).all()
            used = sum(
                item.input_tokens + item.output_tokens
                if item.input_tokens is not None and item.output_tokens is not None
                else item.reserved_tokens
                for item in calls
            )
            if used > self.config.max_total_tokens:
                raise AppError(
                    422,
                    "copilot_model_budget",
                    "Provider-reported usage exceeded the configured total budget.",
                )
        return output

    async def run(self, request: ToolRequest) -> ToolResult:
        identity = fingerprint(
            {
                "context": self.context.model_dump(mode="json"),
                "request": request.model_dump(mode="json"),
            }
        )
        async with self.factory() as session:
            await self.lease(session)
            rows = (
                await session.scalars(
                    select(ResearchToolExecution).where(
                        ResearchToolExecution.message_id == self.message_id
                    )
                )
            ).all()
            existing = next((row for row in rows if row.identity_key == identity), None)
            if existing and existing.status == "completed" and existing.result_json:
                result = ToolResult.model_validate(existing.result_json)
                identifier = existing.id
            else:
                if existing:
                    identifier, result = existing.id, None
                    await session.commit()
                else:
                    if len(rows) >= self.config.max_tool_calls:
                        raise AppError(
                            422,
                            "copilot_tool_budget",
                            "The bounded read-only tool-call allowance was exhausted.",
                        )
                    row = ResearchToolExecution(
                        id=uuid4(),
                        workspace_id=self.workspace_id,
                        message_id=self.message_id,
                        identity_key=identity,
                        name=request.name.value,
                        status="started",
                        scope_json=self.context.model_dump(mode="json"),
                        arguments_json=request.arguments.model_dump(mode="json"),
                    )
                    session.add(row)
                    await session.commit()
                    identifier, result = row.id, None
        async with self.factory() as session:
            registry = ResearchToolRegistry(
                session,
                self.settings,
                self.context,
                allowed_snapshot_ids=self.allowed_snapshots,
                user_id=self.user_id,
            )
            if result is None:
                result = await registry.invoke(request)
            else:
                for snapshot in (
                    request.arguments.snapshot_id or self.context.selection.snapshot_id,
                    request.arguments.other_snapshot_id,
                ):
                    if snapshot:
                        _, _, loaded = await registry.loader.load(
                            snapshot, self.context.selection.mode, self.context.evidence_cutoff
                        )
                        registry.contexts[snapshot] = loaded
            self.contexts.update(registry.contexts)
        if len(result.model_dump_json().encode()) > self.config.max_context_bytes:
            result = ToolResult(
                name=request.name,
                snapshot_id=result.snapshot_id,
                status="BUDGET_EXCEEDED",
                limitations=(
                    "Retrieved research exceeded the bounded tool payload limit and was withheld.",
                ),
            )
        async with self.factory() as session:
            await self.lease(session)
            row = await session.get(ResearchToolExecution, identifier, with_for_update=True)
            if row is not None and row.status == "started":
                row.result_json, row.status = result.model_dump(mode="json"), "completed"
                await session.commit()
        return result


async def execute_message(
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    message_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    user_id: UUID,
    job_id: UUID,
    worker_id: str,
    attempt: int,
    model: StructuredChat | None = None,
) -> str:
    async with factory() as session:
        manager = CopilotService(session, settings, workspace_id, user_id)
        conversation = await manager.conversation(conversation_id, lock=True)
        message = await manager.message(conversation_id, message_id, lock=True)
        if message.status in TERMINAL:
            await manager.settle(message)
            return message.status
        job = await session.get(JobQueueItem, job_id, with_for_update=True, populate_existing=True)
        if (
            message.job_id != job_id
            or job is None
            or job.locked_by != worker_id
            or job.attempts != attempt
            or job.status != "running"
            or job.locked_until is None
            or job.locked_until <= utc_now()
        ):
            raise AssessmentStopped("Copilot job was superseded or its lease expired")
        config = CopilotConfiguration.model_validate(message.configuration_json)
        if message.status == "queued":
            if message.deadline_at is None or message.deadline_at <= utc_now():
                message.status, message.stage, message.completed_at = (
                    "failed",
                    "queue_expired",
                    utc_now(),
                )
                message.error_code, message.error_message = (
                    "copilot_queue_deadline",
                    "The response expired before a worker started.",
                )
                await manager.event(message, "failed")
                await session.commit()
                await manager.settle(message)
                return message.status
            message.status, message.stage, message.started_at = (
                "running",
                "context_resolved",
                utc_now(),
            )
            message.deadline_at = utc_now() + timedelta(seconds=config.deadline_seconds)
        context_row = await manager.context(conversation_id, message.context_id)
        context = ResolvedContext.model_validate(context_row.context_json)
        question = await manager.message(conversation_id, message.reply_to_id)
        if message.input_json is None:
            memory = await assemble_memory(manager, message, context, config)
            prepared = {
                "question": question.text,
                "context": context.model_dump(mode="json"),
                "memory": memory,
            }
            if (
                len(json.dumps(prepared, default=str, separators=(",", ":")).encode())
                > config.max_context_bytes
            ):
                message.status, message.stage, message.completed_at = (
                    "incomplete",
                    "context_budget",
                    utc_now(),
                )
                message.error_code, message.error_message = (
                    "copilot_context_budget",
                    "The conversation memory exceeds its bounded input allowance. Select a new explicit context or increase the operator-configured limit.",
                )
                await manager.event(message, "failed")
                await session.commit()
                await manager.settle(message)
                return message.status
            message.input_json = prepared
        inputs = message.input_json
        await session.commit()
        deadline, state_context_id = message.deadline_at, message.context_id
    saved_context = ResolvedContext.model_validate(inputs["context"])
    if not eligible_memory_context(saved_context, context, same_context=True):
        raise AppError(
            409,
            "copilot_memory_context",
            "Saved conversational inputs are ineligible for this immutable context.",
        )
    allowed = {context.selection.snapshot_id} if context.selection.snapshot_id else set()
    for item in artifact_rows(
        artifact_object(inputs.get("memory")).get("previouslySelectedContexts", [])
    ):
        allowed.add(UUID(str(item["snapshotId"])))
    runner = CopilotExecution(
        factory,
        settings,
        message_id,
        conversation_id,
        workspace_id,
        user_id,
        job_id,
        worker_id,
        attempt,
        config,
        context,
        frozenset(allowed),
        model,
    )
    state: ConversationState = {
        "context": context,
        "question": str(inputs["question"]),
        "memory": artifact_object(inputs["memory"]),
        "plan": None,
        "tools": (),
        "answer": None,
        "retrieval_round": 0,
        "status": "running",
    }
    status, code, diagnostic = "failed", None, None
    result = None
    response = None
    try:
        async with asyncio.timeout(max(0.01, (deadline - utc_now()).total_seconds())):
            result = await build_conversation_graph(runner, runner, runner.stage).ainvoke(
                state, {"recursion_limit": 24}
            )
        status = result["status"]
        if status == "completed" and result and result["answer"]:
            answer = result["answer"]
            limits = tuple(
                dict.fromkeys(
                    (
                        *answer.limitations,
                        *(limit for tool in result["tools"] for limit in tool.limitations),
                    )
                )
            )
            answer = answer.model_copy(
                update={
                    "summary": answer.observations[0].text
                    if answer.observations
                    else answer.education[0].text
                    if answer.education
                    else answer.summary
                }
            )
            validation = validate_answer(answer, context, runner.contexts, result["tools"])
            if not validation.valid:
                raise AppError(
                    422,
                    "copilot_evidence_validation",
                    "Completed response failed final evidence validation.",
                )
            citations = build_citations(answer, runner.contexts, result["tools"])
            intent = result["plan"].intent if result["plan"] else Intent.LIMITATIONS
            response = CompletedResponse(
                id=message_id,
                conversation_id=conversation_id,
                context_id=state_context_id,
                intent=intent,
                answer=answer,
                citations=citations,
                snapshot_ids=tuple(
                    sorted(
                        {item.snapshot_id for item in citations if item.snapshot_id is not None},
                        key=str,
                    )
                ),
                experiment_ids=tuple(
                    sorted(
                        {
                            item.evidence.artifact_id
                            for item in citations
                            if item.evidence.artifact_type == "experiment"
                        },
                        key=str,
                    )
                ),
                assessment_ids=tuple(
                    sorted(
                        {
                            item.evidence.artifact_id
                            for item in citations
                            if item.evidence.artifact_type in {"assessment", "review", "specialist"}
                        },
                        key=str,
                    )
                ),
                numeric_references=tuple(
                    item for item in models(answer) if isinstance(item, NumericClaim)
                ),
                mode=context.selection.mode,
                evidence_cutoff=context.evidence_cutoff,
                validation=validation,
                research_limitations=limits,
                configuration=config,
                completion_status="clarification"
                if result["plan"] and result["plan"].needs_clarification
                else "validated"
                if citations
                else "limitation",
            )
        if status == "incomplete":
            code, diagnostic = (
                "copilot_retrieval_incomplete",
                "Further evidence was requested after the bounded retrieval allowance. No unvalidated answer is published.",
            )
    except (asyncio.CancelledError, AssessmentStopped):
        raise
    except AppError as error:
        code, diagnostic = error.code, error.message
        status = (
            "blocked"
            if error.code
            in {
                "copilot_evidence_validation",
                "copilot_snapshot_scope",
                "copilot_configuration_changed",
            }
            else "incomplete"
            if "budget" in error.code
            else "failed"
        )
    except RateLimitError:
        code, diagnostic = (
            "copilot_provider_rate_limit",
            "The provider rate-limited this request; no call is automatically repeated.",
        )
    except AuthenticationError:
        code, diagnostic = (
            "copilot_provider_configuration",
            "The provider rejected the configured credentials.",
        )
    except (TimeoutError, APITimeoutError):
        code, diagnostic = "copilot_provider_timeout", "Provider or message deadline was exceeded."
    except ValueError:
        code, diagnostic = (
            "copilot_invalid_output",
            "Research context or structured model output failed validation.",
        )
    except Exception:
        code, diagnostic = (
            "copilot_provider_failure",
            "Response generation failed; inspect stage and usage before explicitly retrying.",
        )
    async with factory() as session:
        message = await runner.lease(session, deadline=False)
        manager = runner.service(session)
        if status == "completed" and response is None:
            status, code, diagnostic = (
                "blocked",
                "copilot_missing_response",
                "A complete validated response was not produced.",
            )
        if status == "completed" and message.deadline_at <= utc_now():
            status, code, diagnostic = (
                "failed",
                "copilot_deadline",
                "The response deadline expired before final persistence.",
            )
        if status == "completed" and response is not None:
            message.response_json = response.model_dump(mode="json")
        message.status, message.stage, message.completed_at = (
            status,
            "completed" if status == "completed" else message.stage,
            utc_now(),
        )
        message.error_code, message.error_message = code, diagnostic
        await manager.event(message, "completed" if status == "completed" else "failed")
        await session.commit()
        await manager.settle(message)
    logger.info(
        "research_copilot_finished",
        extra={
            "workspace_id": str(workspace_id),
            "message_id": str(message_id),
            "status": status,
            "error_code": code,
        },
    )
    return status
