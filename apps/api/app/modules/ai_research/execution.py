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
from app.modules.ai_research.artifacts import artifact_object
from app.modules.ai_research.graph import ResearchState, build_research_graph
from app.modules.ai_research.models import ResearchAssessment, ResearchAssessmentCall
from app.modules.ai_research.prompts import PROMPTS
from app.modules.ai_research.provider import OpenAIResearchModel, ResearchModel
from app.modules.ai_research.schemas import (
    AgentConfiguration,
    AgentRole,
    Contract,
    ResearchContext,
    TERMINAL_STATUSES,
    GRAPH_VERSION,
    PROMPT_VERSION,
    CONFIGURATION_VERSION,
)
from app.modules.ai_research.service import ResearchAssessmentService, availability, fingerprint
from app.modules.billing.usage import consume_reservation_in_transaction, require_reservation
from app.modules.job_queue.models import JobQueueItem


logger = logging.getLogger(__name__)


class AssessmentStopped(Exception):
    pass


class DurableResearchClient:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        run_id: UUID,
        workspace_id: UUID,
        job_id: UUID,
        worker_id: str,
        attempt: int,
        configuration: AgentConfiguration,
        model: ResearchModel | None,
    ) -> None:
        self.factory, self.settings, self.run_id, self.workspace_id = (
            factory,
            settings,
            run_id,
            workspace_id,
        )
        self.job_id, self.worker_id, self.attempt = job_id, worker_id, attempt
        self.configuration, self.model = configuration, model

    async def require_lease(
        self, session: AsyncSession, check_deadline: bool = True, check_availability: bool = True
    ) -> ResearchAssessment:
        run = await ResearchAssessmentService(session, self.settings).get(
            self.workspace_id, self.run_id, lock=True
        )
        job = await session.get(
            JobQueueItem, self.job_id, populate_existing=True, with_for_update=True
        )
        if run.status != "running" or run.job_id != self.job_id:
            raise AssessmentStopped("Assessment is no longer running")
        if (
            job is None
            or job.status != "running"
            or job.locked_by != self.worker_id
            or job.attempts != self.attempt
            or job.locked_until is None
            or job.locked_until <= utc_now()
        ):
            raise AssessmentStopped("Worker lease is no longer valid")
        if check_deadline and run.deadline_at <= utc_now():
            raise AppError(408, "research_deadline", "Research assessment deadline was exceeded.")
        if check_availability and not availability(self.settings)[0]:
            raise AppError(
                503,
                "ai_research_unavailable",
                "AI research was disabled or the provider became unavailable.",
            )
        return run

    async def stage(self, name: str, revision: int) -> None:
        async with self.factory() as session:
            run = await self.require_lease(session)
            run.stage = name
            await session.commit()

    async def validation_checkpoint(self, revision: int, validation: Contract) -> None:
        async with self.factory() as session:
            run = await self.require_lease(session)
            result = dict(run.result_json or {})
            history = dict(artifact_object(result.get("validationHistory", {})))
            history[str(revision)] = validation.model_dump(mode="json")
            run.result_json = {**result, "validationHistory": history}
            await session.commit()

    async def evaluate(
        self, role: AgentRole, revision: int, schema: type[Contract], payload: dict[str, object]
    ) -> Contract:
        if (
            self.configuration.prompt_version != PROMPT_VERSION
            or self.configuration.prompt_versions.get(role.value) != PROMPTS[role].version
            or schema is not PROMPTS[role].output_schema
            or self.configuration.graph_version != GRAPH_VERSION
            or self.configuration.version != CONFIGURATION_VERSION
            or self.configuration.provider_endpoint_hash
            != fingerprint(self.settings.openai_base_url)
            or self.configuration.prompt_hashes.get(role.value)
            != fingerprint(PROMPTS[role].identity_payload)
        ):
            raise AppError(
                409,
                "research_configuration_changed",
                "Saved graph, prompt or provider configuration is unavailable; request explicit reassessment.",
            )
        if self.model is None:
            self.model = OpenAIResearchModel(self.settings, self.configuration)
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        input_hash = fingerprint(
            {
                "payload": payload,
                "role": role,
                "schema": schema.model_json_schema(),
                "prompt": PROMPTS[role].instructions,
            }
        )
        reserved_tokens = (
            len(serialized.encode())
            + len(PROMPTS[role].instructions.encode())
            + len(json.dumps(schema.model_json_schema()).encode())
            + self.configuration.max_output_tokens
            + 1024
        )
        async with self.factory() as session:
            run = await self.require_lease(session)
            calls = list(
                (
                    await session.scalars(
                        select(ResearchAssessmentCall)
                        .where(ResearchAssessmentCall.assessment_id == self.run_id)
                        .order_by(ResearchAssessmentCall.created_at)
                    )
                ).all()
            )
            existing = next(
                (c for c in calls if c.role == role.value and c.revision == revision), None
            )
            if existing:
                if existing.input_hash != input_hash:
                    raise AppError(
                        409,
                        "research_checkpoint_changed",
                        "Saved role inputs differ from the replayed graph inputs.",
                    )
                if existing.status == "completed" and existing.output_json is not None:
                    return schema.model_validate(existing.output_json)
                raise AppError(
                    409,
                    "research_call_interrupted",
                    "A provider call has an uncertain or failed result; explicit reassessment is required.",
                )
            if len(calls) >= self.configuration.max_calls:
                raise AppError(
                    409,
                    "research_call_budget",
                    "Model call budget was exhausted before required review completed.",
                )
            consumed = sum(
                c.input_tokens + c.output_tokens
                if c.input_tokens is not None and c.output_tokens is not None
                else c.reserved_tokens
                for c in calls
            )
            if consumed + reserved_tokens > self.configuration.max_total_tokens:
                raise AppError(
                    409,
                    "research_token_budget",
                    "Conservative total token budget was exhausted before required review completed.",
                )
            await require_reservation(
                session,
                self.settings,
                self.workspace_id,
                run.billing_operation_id,
                allow_consumed=bool(calls),
            )
            if not calls:
                await consume_reservation_in_transaction(
                    session, self.settings, self.workspace_id, run.billing_operation_id
                )
            call = ResearchAssessmentCall(
                id=uuid4(),
                workspace_id=self.workspace_id,
                assessment_id=self.run_id,
                role=role.value,
                revision=revision,
                status="started",
                input_hash=input_hash,
                model=self.configuration.model,
                reserved_tokens=reserved_tokens,
                output_json=None,
            )
            session.add(call)
            await self.require_lease(session)
            await session.commit()
            call_id = call.id
            remaining = max(0.01, (run.deadline_at - utc_now()).total_seconds())
        started = time.perf_counter()
        reply = None
        try:
            async with asyncio.timeout(min(remaining, self.configuration.call_timeout_seconds)):
                reply = await self.model.invoke(role, schema, serialized)
            if reply.refused:
                raise AppError(
                    422, "research_model_refusal", "The provider declined the research assessment."
                )
            if reply.parsed is None:
                raise AppError(
                    422,
                    "research_malformed_output",
                    "The provider returned an invalid structured research output.",
                )
            result = schema.model_validate(reply.parsed.model_dump())
        except BaseException:
            async with self.factory() as session:
                call = await session.get(ResearchAssessmentCall, call_id, with_for_update=True)
                if call is not None:
                    call.status = "interrupted" if reply is None else "failed"
                    call.latency_ms = int((time.perf_counter() - started) * 1000)
                    if reply:
                        call.model = (reply.model or self.configuration.model)[:120]
                        call.input_tokens, call.output_tokens = (
                            reply.input_tokens,
                            reply.output_tokens,
                        )
                    await session.commit()
            raise
        async with self.factory() as session:
            call = await session.get(ResearchAssessmentCall, call_id, with_for_update=True)
            if call is None:
                raise AssessmentStopped("Provider invocation record is unavailable")
            call.input_tokens, call.output_tokens = reply.input_tokens, reply.output_tokens
            call.model = (reply.model or self.configuration.model)[:120]
            call.latency_ms = int((time.perf_counter() - started) * 1000)
            call.output_json, call.status = result.model_dump(mode="json"), "completed"
            await session.commit()
        async with self.factory() as session:
            await self.require_lease(session)
            usage = (
                await session.scalars(
                    select(ResearchAssessmentCall).where(
                        ResearchAssessmentCall.assessment_id == self.run_id
                    )
                )
            ).all()
            total = sum(
                item.input_tokens + item.output_tokens
                if item.input_tokens is not None and item.output_tokens is not None
                else item.reserved_tokens
                for item in usage
            )
            if total > self.configuration.max_total_tokens:
                raise AppError(
                    409,
                    "research_token_budget",
                    "Provider-reported total usage exceeded the assessment token budget.",
                )
        return result


async def execute_assessment(
    factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    run_id: UUID,
    workspace_id: UUID,
    job_id: UUID,
    worker_id: str,
    attempt: int,
    model: ResearchModel | None = None,
) -> str:
    async with factory() as session:
        service = ResearchAssessmentService(session, settings)
        run = await service.get(workspace_id, run_id, lock=True)
        if run.status in TERMINAL_STATUSES:
            await service.settle(run)
            return run.status
        leased = await session.scalar(
            select(JobQueueItem).where(JobQueueItem.id == job_id).with_for_update()
        )
        if (
            run.job_id != job_id
            or leased is None
            or leased.workspace_id != workspace_id
            or leased.status != "running"
            or leased.locked_by != worker_id
            or leased.attempts != attempt
            or leased.locked_until is None
            or leased.locked_until <= utc_now()
        ):
            raise AssessmentStopped("The worker no longer owns this assessment job")
        configuration = AgentConfiguration.model_validate(run.configuration_json)
        context = ResearchContext.model_validate(run.context_json)
        if run.status == "queued":
            if run.deadline_at <= utc_now():
                run.status, run.error_code, run.error_message = (
                    "failed",
                    "research_queue_deadline",
                    "Assessment expired before a worker started.",
                )
                run.completed_at, run.stage = utc_now(), "failed"
                await session.commit()
                await service.settle(run)
                return run.status
            run.status, run.stage, run.started_at = "running", "building_graph", utc_now()
            run.deadline_at = utc_now() + timedelta(seconds=configuration.deadline_seconds)
        await session.commit()
        deadline = run.deadline_at
    client = DurableResearchClient(
        factory, settings, run_id, workspace_id, job_id, worker_id, attempt, configuration, model
    )
    result: ResearchState | None = None
    status = "failed"
    code: str | None = None
    message: str | None = None
    try:
        graph = build_research_graph(
            client, configuration, client.stage, client.validation_checkpoint
        )
        initial: ResearchState = {
            "context": context,
            "specialists": (),
            "assessment": None,
            "contrarian": None,
            "reviewer": None,
            "validation": None,
            "revision": 0,
            "status": "running",
        }
        async with asyncio.timeout(max(0.01, (deadline - utc_now()).total_seconds())):
            result = await graph.ainvoke(initial, {"recursion_limit": 40})
        status = result["status"]
        if status != "completed":
            code, message = (
                "research_review_not_approved",
                "The assessment did not pass every required evidence and review stage.",
            )
    except asyncio.CancelledError:
        raise
    except AssessmentStopped:
        raise
    except AppError as error:
        code, message = error.code, error.message
        status = (
            "blocked"
            if code
            in {
                "research_call_budget",
                "research_token_budget",
                "research_checkpoint_changed",
                "research_evidence_validation",
                "research_configuration_changed",
            }
            else "failed"
        )
    except RateLimitError:
        code, message = (
            "research_provider_rate_limit",
            "Provider rate limit was reached. No provider call will be repeated automatically.",
        )
    except AuthenticationError:
        code, message = (
            "research_provider_configuration",
            "The configured provider rejected authentication.",
        )
    except (TimeoutError, APITimeoutError):
        code, message = "research_provider_timeout", "Provider or assessment deadline was exceeded."
    except ValueError:
        code, message = (
            "research_invalid_output",
            "Structured output or specialist evidence validation failed.",
        )
    except Exception:
        code, message = (
            "research_provider_failure",
            "Research provider execution failed. Inspect role status and retry through explicit reassessment.",
        )
    async with factory() as session:
        service = ResearchAssessmentService(session, settings)
        run = await client.require_lease(session, check_deadline=False, check_availability=False)
        run.status, run.stage, run.completed_at = (
            status,
            "finished" if status == "completed" else run.stage,
            utc_now(),
        )
        run.error_code, run.error_message = code, message
        if result:
            run.result_json = {
                **(run.result_json or {}),
                "assessment": result["assessment"].model_dump(mode="json")
                if result["assessment"]
                else None,
                "contrarian": result["contrarian"].model_dump(mode="json")
                if result["contrarian"]
                else None,
                "reviewer": result["reviewer"].model_dump(mode="json")
                if result["reviewer"]
                else None,
                "validation": result["validation"].model_dump(mode="json")
                if result["validation"]
                else None,
                "revision": result["revision"],
            }
        await session.commit()
        await service.settle(run)
        logger.log(
            logging.INFO if status == "completed" else logging.WARNING,
            "ai_research_assessment_finished",
            extra={
                "assessment_id": str(run.id),
                "workspace_id": str(run.workspace_id),
                "assessment_status": status,
                "graph_stage": run.stage,
                "error_code": code,
            },
        )
    return status
