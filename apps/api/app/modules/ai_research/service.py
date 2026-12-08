import hashlib
import json
from datetime import timedelta
from uuid import UUID, uuid4
from typing import Literal

from app.modules.ai_research.artifacts import artifact_object

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, secret_is_empty
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.context import ResearchContextBuilder
from app.modules.ai_research.prompts import PROMPTS
from app.modules.ai_research.models import (
    ResearchAssessment,
    ResearchAssessmentCall,
    ResearchAssessmentRequest,
)
from app.modules.ai_research.validation import validate_output
from app.modules.ai_research.schemas import (
    AgentConfiguration,
    AssessmentRead,
    AssessmentRequest,
    Consolidation,
    ContextSelection,
    CriticalReview,
    ResearchContext,
    RoleUsage,
    SpecialistBundle,
    SpecialistFinding,
    TERMINAL_STATUSES,
    ValidationResult,
    QUEUE_NAME,
)
from app.modules.billing.usage import finish_credit, reserve_credit
from app.modules.job_queue.models import JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService


def fingerprint(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


def availability(settings: Settings) -> tuple[bool, str | None]:
    if not settings.ai_research_enabled or not settings.market_research_enabled:
        return (
            False,
            "AI historical research is disabled. Deterministic research remains available.",
        )
    if settings.llm_default_provider not in {"openai", "openai_compatible", "openai-compatible"}:
        return (
            False,
            "Configure the existing OpenAI-compatible provider for cancellable structured research calls.",
        )
    if secret_is_empty(settings.openai_api_key):
        return False, "The AI provider is not configured."
    return True, None


def agent_configuration(
    settings: Settings, execution_mode: Literal["compact", "detailed"]
) -> AgentConfiguration:
    return AgentConfiguration(
        context_selection=ContextSelection.model_validate_json(
            settings.ai_research_context_selection_json
        ),
        prompt_versions={role.value: prompt.version for role, prompt in PROMPTS.items()},
        prompt_hashes={
            role.value: fingerprint(prompt.identity_payload) for role, prompt in PROMPTS.items()
        },
        provider=settings.llm_default_provider,
        model=settings.llm_default_model,
        provider_endpoint_hash=fingerprint(settings.openai_base_url),
        temperature=settings.llm_temperature,
        execution_mode=execution_mode,
        max_calls=settings.ai_research_max_calls,
        max_output_tokens=settings.ai_research_max_output_tokens,
        max_total_tokens=settings.ai_research_max_total_tokens,
        max_context_bytes=settings.ai_research_max_context_bytes,
        specialist_concurrency=settings.ai_research_specialist_concurrency,
        revisions=settings.ai_research_revision_allowance,
        deadline_seconds=settings.ai_research_deadline_seconds,
        call_timeout_seconds=settings.ai_research_call_timeout_seconds,
        queue_timeout_seconds=settings.ai_research_queue_timeout_seconds,
    )


class ResearchAssessmentService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session, self.settings = session, settings

    async def get(
        self, workspace_id: UUID, assessment_id: UUID, lock: bool = False
    ) -> ResearchAssessment:
        query = select(ResearchAssessment).where(
            ResearchAssessment.workspace_id == workspace_id, ResearchAssessment.id == assessment_id
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        run = await self.session.scalar(query)
        if run is None:
            raise AppError(
                404,
                "research_assessment_not_found",
                "Research assessment was not found in this workspace.",
            )
        return run

    async def submit(self, request: AssessmentRequest) -> ResearchAssessment:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"),
            {"scope": f"ai_research:{request.workspace_id}"},
        )
        request_hash = fingerprint(request.model_dump(mode="json", exclude={"request_id"}))
        previous = await self.session.scalar(
            select(ResearchAssessmentRequest).where(
                ResearchAssessmentRequest.workspace_id == request.workspace_id,
                ResearchAssessmentRequest.request_id == request.request_id,
            )
        )
        if previous is not None:
            if previous.request_hash != request_hash:
                raise AppError(
                    409,
                    "research_request_conflict",
                    "Request identifier already refers to a different assessment request.",
                )
            return await self.get(request.workspace_id, previous.assessment_id)
        enabled, reason = availability(self.settings)
        if not enabled:
            raise AppError(503, "ai_research_unavailable", reason or "AI research is unavailable.")
        configuration = agent_configuration(self.settings, request.execution_mode)
        required_calls = 4 if request.execution_mode == "compact" else 7
        if configuration.max_calls < required_calls:
            raise AppError(
                422,
                "research_call_budget",
                "Configured call budget cannot cover every required review stage.",
            )
        if request.reassessment_of:
            parent = await self.get(request.workspace_id, request.reassessment_of)
            if parent.snapshot_id != request.snapshot_id:
                raise AppError(
                    422,
                    "reassessment_snapshot_mismatch",
                    "Reassessment must refer to the same immutable snapshot.",
                )
        context = await ResearchContextBuilder(
            self.session, configuration.max_context_bytes, self.settings
        ).build(request)
        identity = fingerprint(
            {
                "context": context.model_dump(mode="json"),
                "configuration": configuration.model_dump(mode="json"),
                "reassessment": str(request.request_id) if request.reassessment_of else None,
            }
        )
        existing = await self.session.scalar(
            select(ResearchAssessment).where(
                ResearchAssessment.workspace_id == request.workspace_id,
                ResearchAssessment.identity_key == identity,
            )
        )
        if existing is not None:
            self.session.add(
                ResearchAssessmentRequest(
                    id=uuid4(),
                    workspace_id=request.workspace_id,
                    request_id=request.request_id,
                    request_hash=request_hash,
                    assessment_id=existing.id,
                )
            )
            await self.session.flush()
            return existing
        active = await self.session.scalar(
            select(func.count())
            .select_from(ResearchAssessment)
            .where(
                ResearchAssessment.workspace_id == request.workspace_id,
                ResearchAssessment.status.in_(["queued", "running"]),
            )
        )
        hourly = await self.session.scalar(
            select(func.count())
            .select_from(ResearchAssessment)
            .where(
                ResearchAssessment.workspace_id == request.workspace_id,
                ResearchAssessment.created_at >= utc_now() - timedelta(hours=1),
            )
        )
        if (active or 0) >= self.settings.ai_research_workspace_active_limit or (
            hourly or 0
        ) >= self.settings.ai_research_workspace_hourly_limit:
            raise AppError(
                429,
                "research_workspace_limit",
                "Workspace research assessment limit has been reached.",
            )
        quality_ok = all(value == "READY" for value in context.quality.values())
        run = ResearchAssessment(
            id=uuid4(),
            workspace_id=request.workspace_id,
            snapshot_id=request.snapshot_id,
            reassessment_of=request.reassessment_of,
            identity_key=identity,
            status="queued" if quality_ok else "insufficient_evidence",
            stage="queued" if quality_ok else "context_quality",
            context_json=context.model_dump(mode="json"),
            configuration_json=configuration.model_dump(mode="json"),
            result_json=None,
            deadline_at=utc_now() + timedelta(seconds=configuration.queue_timeout_seconds),
            completed_at=None if quality_ok else utc_now(),
            error_code=None if quality_ok else "research_quality_insufficient",
            error_message=None
            if quality_ok
            else "Both historical timeframe windows must be READY before AI interpretation.",
        )
        run.billing_operation_id = run.id
        self.session.add(run)
        await self.session.flush()
        self.session.add(
            ResearchAssessmentRequest(
                id=uuid4(),
                workspace_id=request.workspace_id,
                request_id=request.request_id,
                request_hash=request_hash,
                assessment_id=run.id,
            )
        )
        if quality_ok:
            await reserve_credit(
                self.session, self.settings, request.workspace_id, run.id, "research_assessment"
            )
            self.session.info.setdefault("research_credit_reservations", set()).add(
                run.billing_operation_id
            )
            try:
                await self.enqueue(run)
            except BaseException:
                await finish_credit(self.session, self.settings, run.id, success=False)
                raise
        await self.session.flush()
        return run

    async def enqueue(self, run: ResearchAssessment) -> None:
        job = await JobQueueService(self.session, self.settings).enqueue_job(
            JobQueueJobCreate(
                workspace_id=run.workspace_id,
                queue_name=QUEUE_NAME,
                job_type=JobQueueJobType.RESEARCH_ASSESS,
                idempotency_key=f"research_assessment:{run.id}:{uuid4()}",
                payload_json={"assessmentId": str(run.id)},
                max_attempts=3,
            ),
            commit=False,
        )
        run.job_id = job.id

    async def cancel(self, workspace_id: UUID, assessment_id: UUID) -> ResearchAssessment:
        run = await self.get(workspace_id, assessment_id, lock=True)
        if run.status not in TERMINAL_STATUSES:
            run.status, run.stage, run.completed_at = "cancelled", "cancelled", utc_now()
            run.error_code, run.error_message = "research_cancelled", "Assessment was cancelled."
        return run

    async def retry(self, workspace_id: UUID, assessment_id: UUID) -> ResearchAssessment:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"),
            {"scope": f"ai_research:{workspace_id}"},
        )
        active = await self.session.scalar(
            select(func.count())
            .select_from(ResearchAssessment)
            .where(
                ResearchAssessment.workspace_id == workspace_id,
                ResearchAssessment.status.in_(["queued", "running"]),
            )
        )
        if (active or 0) >= self.settings.ai_research_workspace_active_limit:
            raise AppError(
                429,
                "research_workspace_limit",
                "Workspace active assessment limit has been reached.",
            )
        run = await self.get(workspace_id, assessment_id, lock=True)
        count = await self.session.scalar(
            select(func.count())
            .select_from(ResearchAssessmentCall)
            .where(ResearchAssessmentCall.assessment_id == run.id)
        )
        if run.status != "failed" or count:
            raise AppError(
                409,
                "research_retry_requires_reassessment",
                "Only failures before any provider call can be retried. Explicit reassessment preserves prior results and uncertain provider usage.",
            )
        enabled, reason = availability(self.settings)
        if not enabled:
            raise AppError(503, "ai_research_unavailable", reason or "AI research is unavailable.")
        configuration = AgentConfiguration.model_validate(run.configuration_json)
        await finish_credit(self.session, self.settings, run.billing_operation_id, success=False)
        run.billing_operation_id = uuid4()
        await reserve_credit(
            self.session,
            self.settings,
            workspace_id,
            run.billing_operation_id,
            "research_assessment",
        )
        self.session.info.setdefault("research_credit_reservations", set()).add(
            run.billing_operation_id
        )
        run.status, run.stage, run.error_code, run.error_message = "queued", "queued", None, None
        run.started_at, run.completed_at = None, None
        run.deadline_at = utc_now() + timedelta(seconds=configuration.queue_timeout_seconds)
        await self.enqueue(run)
        return run

    async def settle(self, run: ResearchAssessment) -> None:
        count = await self.session.scalar(
            select(func.count())
            .select_from(ResearchAssessmentCall)
            .where(ResearchAssessmentCall.assessment_id == run.id)
        )
        await finish_credit(
            self.session, self.settings, run.billing_operation_id, success=bool(count)
        )

    async def read(self, run: ResearchAssessment) -> AssessmentRead:
        if run.status in {"queued", "running"} and run.deadline_at <= utc_now():
            run = await self.get(run.workspace_id, run.id, lock=True)
            if run.status in {"queued", "running"} and run.deadline_at <= utc_now():
                run.status, run.stage, run.completed_at = "failed", "deadline_exceeded", utc_now()
                run.error_code, run.error_message = (
                    "research_deadline",
                    "Assessment deadline expired; no reviewed conclusion is available.",
                )
                await self.session.commit()
                await self.settle(run)
        calls = list(
            (
                await self.session.scalars(
                    select(ResearchAssessmentCall)
                    .where(
                        ResearchAssessmentCall.assessment_id == run.id,
                        ResearchAssessmentCall.workspace_id == run.workspace_id,
                    )
                    .order_by(ResearchAssessmentCall.created_at, ResearchAssessmentCall.id)
                )
            ).all()
        )
        specialists: list[SpecialistFinding] = []
        for call in calls:
            if call.status != "completed" or call.output_json is None:
                continue
            if call.role == "specialists":
                specialists.extend(SpecialistBundle.model_validate(call.output_json).findings)
            elif call.role in {"structure", "momentum", "volume_volatility", "statistics"}:
                finding = SpecialistFinding.model_validate(call.output_json)
                if finding.role == call.role:
                    specialists.append(finding)
        context = ResearchContext.model_validate(run.context_json)
        specialists = [item for item in specialists if validate_output(item, context).valid]
        result = run.result_json or {}
        validation_payload = result.get("validation")
        if validation_payload is None:
            history = artifact_object(result.get("validationHistory", {}))
            if history:
                validation_payload = history[max(history, key=int)]
        published = run.status == "completed"
        contrarian = (
            CriticalReview.model_validate(result["contrarian"])
            if result.get("contrarian")
            else None
        )
        reviewer = (
            CriticalReview.model_validate(result["reviewer"]) if result.get("reviewer") else None
        )
        if contrarian is not None and not validate_output(contrarian, context).valid:
            contrarian = None
        if reviewer is not None and not validate_output(reviewer, context).valid:
            reviewer = None
        return AssessmentRead(
            id=run.id,
            workspace_id=run.workspace_id,
            snapshot_id=run.snapshot_id,
            status=run.status,
            stage=run.stage,
            context=ResearchContext.model_validate(run.context_json),
            configuration=AgentConfiguration.model_validate(run.configuration_json),
            specialists=tuple(specialists),
            assessment=Consolidation.model_validate(result["assessment"])
            if published and result.get("assessment")
            else None,
            contrarian=contrarian,
            reviewer=reviewer,
            validation=ValidationResult.model_validate(validation_payload)
            if validation_payload is not None
            else None,
            usage=tuple(
                RoleUsage(
                    role=c.role,
                    revision=c.revision,
                    status=c.status,
                    input_tokens=c.input_tokens,
                    output_tokens=c.output_tokens,
                    latency_ms=c.latency_ms,
                    model=c.model,
                )
                for c in calls
            ),
            revision=int(
                str(result.get("revision", max((call.revision for call in calls), default=0)))
            ),
            deadline_at=run.deadline_at,
            total_latency_ms=int(
                ((run.completed_at or utc_now()) - run.started_at).total_seconds() * 1000
            )
            if run.started_at
            else None,
            validation_failures=sum(
                len(ValidationResult.model_validate(value).errors)
                for value in artifact_object(result.get("validationHistory", {})).values()
            )
            + int(run.error_code == "research_invalid_output"),
            error_code=run.error_code,
            error_message=run.error_message,
            created_at=run.created_at,
            started_at=run.started_at,
            completed_at=run.completed_at,
        )
