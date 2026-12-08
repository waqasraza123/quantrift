import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, secret_is_empty
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.service import fingerprint
from app.modules.billing.usage import finish_credit, reserve_credit
from app.modules.memberships.models import WorkspaceMembership
from app.modules.memberships.service import MembershipService
from app.modules.users.models import User
from app.modules.job_queue.models import JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.models import (
    ResearchConversation,
    ResearchConversationCall,
    ResearchConversationContext,
    ResearchConversationEvent,
    ResearchConversationMessage,
    ResearchConversationPreference,
    ResearchToolExecution,
)
from app.modules.research_copilot.privacy import safe_user_text
from app.modules.research_copilot.prompts import ANSWER, PLANNER, TOOL_PURPOSES
from app.modules.research_copilot.schemas import (
    ToolExecutionRead,
    CallUsage,
    CompletedResponse,
    ContextSelection,
    ContextChange,
    ContextRead,
    ConversationCreate,
    ConversationRead,
    CopilotConfiguration,
    MessageRead,
    MessageSubmit,
    Preferences,
    ResolvedContext,
    TERMINAL,
    QUEUE_NAME,
)


logger = logging.getLogger(__name__)


def availability(settings: Settings) -> tuple[bool, str | None]:
    if not settings.research_copilot_enabled:
        return (
            False,
            "Historical research copilot is disabled. Deterministic research remains available.",
        )
    if settings.llm_default_provider not in {
        "openai",
        "openai_compatible",
        "openai-compatible",
    } or secret_is_empty(settings.openai_api_key):
        return False, "Configure the existing OpenAI-compatible structured model provider."
    return True, None


def configuration(settings: Settings) -> CopilotConfiguration:
    return CopilotConfiguration(
        provider=settings.llm_default_provider,
        model=settings.llm_default_model,
        temperature=settings.llm_temperature,
        endpoint_hash=fingerprint(settings.openai_base_url),
        prompt_hash=fingerprint({"planner": PLANNER, "answer": ANSWER, "tools": TOOL_PURPOSES}),
        max_model_calls=settings.research_copilot_max_model_calls,
        max_tool_calls=settings.research_copilot_max_tool_calls,
        max_context_tokens=settings.research_copilot_max_context_tokens,
        max_context_bytes=settings.research_copilot_max_context_bytes,
        max_total_tokens=settings.research_copilot_max_total_tokens,
        max_output_tokens=settings.research_copilot_max_output_tokens,
        deadline_seconds=settings.research_copilot_deadline_seconds,
        call_timeout_seconds=settings.research_copilot_call_timeout_seconds,
        queue_timeout_seconds=settings.research_copilot_queue_timeout_seconds,
        recent_messages=settings.research_copilot_recent_messages,
        history_entry_chars=settings.research_copilot_history_entry_chars,
    )


class CopilotService:
    def __init__(
        self, session: AsyncSession, settings: Settings, workspace_id: UUID, user_id: UUID
    ) -> None:
        self.session, self.settings, self.workspace_id, self.user_id = (
            session,
            settings,
            workspace_id,
            user_id,
        )

    async def active_user(self) -> None:
        user = await self.session.get(User, self.user_id)
        member = await self.session.get(
            WorkspaceMembership, (self.workspace_id, self.user_id), populate_existing=True
        )
        if (
            user is None
            or (member is not None and member.removed_at is not None)
            or (member is None and user.workspace_id != self.workspace_id)
        ):
            raise AppError(
                403,
                "copilot_user_access",
                "This user no longer has access to the research workspace.",
            )
        if member is not None:
            await MembershipService(self.session, self.settings).require_member(
                self.user_id, self.workspace_id
            )

    async def owner_lock(self) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {"scope": f"copilot:{self.workspace_id}"},
        )

    async def conversation(self, identifier: UUID, *, lock: bool = False) -> ResearchConversation:
        await self.active_user()
        query = select(ResearchConversation).where(
            ResearchConversation.id == identifier,
            ResearchConversation.workspace_id == self.workspace_id,
            ResearchConversation.user_id == self.user_id,
            ResearchConversation.deleted_at.is_(None),
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        result = await self.session.scalar(query)
        if result is None:
            raise AppError(
                404,
                "copilot_conversation_missing",
                "Conversation is unavailable for this user and workspace.",
            )
        return result

    async def validate_simulation_context(self, selection: ContextSelection) -> None:
        if selection.simulation_id is None:
            return
        from app.modules.paper_lab.service import PaperLabService

        run = await PaperLabService(
            self.session, self.settings, self.workspace_id, self.user_id
        ).run(selection.simulation_id)
        if (
            run.status != "completed"
            or run.completed_at is None
            or selection.mode != "retrospective"
            or selection.evidence_cutoff is None
            or selection.evidence_cutoff < max(run.completed_at, run.replay_at)
        ):
            raise AppError(
                409,
                "paper_reflection_context",
                "Select a completed owned simulation with explicit retrospective cutoff after completion.",
            )

    async def create(self, payload: ConversationCreate) -> ResearchConversation:
        await self.owner_lock()
        await self.active_user()
        if payload.workspace_id != self.workspace_id:
            raise AppError(
                403,
                "copilot_workspace_scope",
                "Conversation creation must use the authorized workspace.",
            )
        title = safe_user_text(payload.title, 120)
        identity = fingerprint(payload.model_dump(mode="json", exclude={"request_id"}))
        previous = await self.session.scalar(
            select(ResearchConversation).where(
                ResearchConversation.workspace_id == self.workspace_id,
                ResearchConversation.user_id == self.user_id,
                ResearchConversation.request_id == payload.request_id,
            )
        )
        if previous:
            if previous.deleted_at is not None or previous.request_hash != identity:
                raise AppError(
                    409,
                    "copilot_request_conflict",
                    "Conversation request identifier was already used.",
                )
            return previous
        if not self.settings.research_copilot_enabled:
            raise AppError(503, "copilot_disabled", "Historical research copilot is disabled.")
        await self.validate_simulation_context(payload.context)
        resolved = await SnapshotContextLoader(
            self.session, self.settings, self.workspace_id
        ).resolve(payload.context)
        conversation = ResearchConversation(
            id=uuid4(),
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            request_id=payload.request_id,
            request_hash=identity,
            title=title,
            next_ordinal=0,
            next_context_ordinal=0,
        )
        self.session.add(conversation)
        await self.session.flush()
        await self.add_context(
            conversation,
            payload.request_id,
            resolved,
            fingerprint(payload.context.model_dump(mode="json")),
        )
        return conversation

    async def add_context(
        self,
        conversation: ResearchConversation,
        request_id: UUID,
        context: ResolvedContext,
        selection_identity: str | None = None,
    ) -> ResearchConversationContext:
        identity = selection_identity or fingerprint(context.selection.model_dump(mode="json"))
        row = ResearchConversationContext(
            id=uuid4(),
            workspace_id=self.workspace_id,
            conversation_id=conversation.id,
            request_id=request_id,
            ordinal=conversation.next_context_ordinal,
            identity_key=identity,
            context_json=context.model_dump(mode="json"),
        )
        self.session.add(row)
        await self.session.flush()
        conversation.current_context_id = row.id
        conversation.next_context_ordinal += 1
        conversation.updated_at = utc_now()
        return row

    async def select_context(
        self, identifier: UUID, change: ContextChange
    ) -> ResearchConversationContext:
        conversation = await self.conversation(identifier, lock=True)
        existing = await self.session.scalar(
            select(ResearchConversationContext).where(
                ResearchConversationContext.conversation_id == identifier,
                ResearchConversationContext.request_id == change.request_id,
            )
        )
        if existing:
            if existing.identity_key != fingerprint(change.selection.model_dump(mode="json")):
                raise AppError(
                    409,
                    "copilot_context_request_conflict",
                    "Context change identifier was used for another selection.",
                )
            return existing
        active = await self.session.scalar(
            select(ResearchConversationMessage.id)
            .where(
                ResearchConversationMessage.conversation_id == identifier,
                ResearchConversationMessage.status.in_(["queued", "running"]),
            )
            .limit(1)
        )
        if active:
            raise AppError(
                409,
                "copilot_context_busy",
                "Cancel the active response before changing historical context.",
            )
        await self.validate_simulation_context(change.selection)
        resolved = await SnapshotContextLoader(
            self.session, self.settings, self.workspace_id
        ).resolve(change.selection)
        return await self.add_context(
            conversation,
            change.request_id,
            resolved,
            fingerprint(change.selection.model_dump(mode="json")),
        )

    async def context(self, conversation_id: UUID, context_id: UUID) -> ResearchConversationContext:
        await self.conversation(conversation_id)
        row = await self.session.scalar(
            select(ResearchConversationContext).where(
                ResearchConversationContext.id == context_id,
                ResearchConversationContext.conversation_id == conversation_id,
                ResearchConversationContext.workspace_id == self.workspace_id,
            )
        )
        if row is None:
            raise AppError(
                404, "copilot_context_missing", "Historical conversation context is unavailable."
            )
        return row

    async def message(
        self, conversation_id: UUID, identifier: UUID, *, lock: bool = False
    ) -> ResearchConversationMessage:
        await self.conversation(conversation_id)
        query = select(ResearchConversationMessage).where(
            ResearchConversationMessage.id == identifier,
            ResearchConversationMessage.conversation_id == conversation_id,
            ResearchConversationMessage.workspace_id == self.workspace_id,
        )
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        row = await self.session.scalar(query)
        if row is None:
            raise AppError(404, "copilot_message_missing", "Conversation message is unavailable.")
        return row

    async def submit(
        self, conversation_id: UUID, payload: MessageSubmit, *, retry_of: UUID | None = None
    ) -> ResearchConversationMessage:
        await self.owner_lock()
        conversation = await self.conversation(conversation_id, lock=True)
        question = safe_user_text(payload.text, self.settings.research_copilot_max_message_chars)
        identity = fingerprint(
            {
                "context": str(payload.context_id),
                "text": question,
                "retryOf": str(retry_of) if retry_of else None,
            }
        )
        previous = await self.session.scalar(
            select(ResearchConversationMessage).where(
                ResearchConversationMessage.conversation_id == conversation_id,
                ResearchConversationMessage.request_id == payload.request_id,
            )
        )
        if previous:
            if previous.request_hash != identity:
                raise AppError(
                    409,
                    "copilot_message_request_conflict",
                    "Message identifier already refers to another request.",
                )
            return previous
        if conversation.current_context_id != payload.context_id:
            raise AppError(
                409,
                "copilot_context_changed",
                "Explicitly select this historical context before asking or retrying the question.",
            )
        await self.context(conversation_id, payload.context_id)
        enabled, reason = availability(self.settings)
        if not enabled:
            raise AppError(503, "copilot_unavailable", reason or "Copilot is unavailable.")
        active = await self.session.scalar(
            select(func.count())
            .select_from(ResearchConversationMessage)
            .where(
                ResearchConversationMessage.workspace_id == self.workspace_id,
                ResearchConversationMessage.status.in_(["queued", "running"]),
            )
        )
        conversation_active = await self.session.scalar(
            select(ResearchConversationMessage.id)
            .where(
                ResearchConversationMessage.conversation_id == conversation_id,
                ResearchConversationMessage.status.in_(["queued", "running"]),
            )
            .limit(1)
        )
        hourly = await self.session.scalar(
            select(func.count())
            .select_from(ResearchConversationMessage)
            .where(
                ResearchConversationMessage.workspace_id == self.workspace_id,
                ResearchConversationMessage.role == "assistant",
                ResearchConversationMessage.created_at >= utc_now() - timedelta(hours=1),
            )
        )
        if (
            conversation_active
            or (active or 0) >= self.settings.research_copilot_workspace_active_limit
            or (hourly or 0) >= self.settings.research_copilot_workspace_hourly_limit
        ):
            raise AppError(
                429,
                "copilot_request_limit",
                "Conversation or workspace generation limit was reached.",
            )
        parent_id = None
        if retry_of:
            old = await self.message(conversation_id, retry_of)
            if (
                old.role != "assistant"
                or old.status not in {"failed", "blocked", "incomplete", "cancelled"}
                or old.context_id != payload.context_id
            ):
                raise AppError(
                    409,
                    "copilot_retry_unavailable",
                    "Only a failed, incomplete or cancelled response in the active context can be retried.",
                )
            parent_id = old.reply_to_id
        if parent_id is None:
            user_message = ResearchConversationMessage(
                id=uuid4(),
                workspace_id=self.workspace_id,
                conversation_id=conversation_id,
                context_id=payload.context_id,
                ordinal=conversation.next_ordinal,
                role="user",
                text=question,
                status="completed",
                stage="recorded",
                completed_at=utc_now(),
                event_sequence=0,
            )
            self.session.add(user_message)
            await self.session.flush()
            conversation.next_ordinal += 1
            parent_id = user_message.id
        config = configuration(self.settings)
        response = ResearchConversationMessage(
            id=uuid4(),
            workspace_id=self.workspace_id,
            conversation_id=conversation_id,
            context_id=payload.context_id,
            reply_to_id=parent_id,
            retry_of_id=retry_of,
            request_id=payload.request_id,
            request_hash=identity,
            ordinal=conversation.next_ordinal,
            role="assistant",
            status="queued",
            stage="request_accepted",
            configuration_json=config.model_dump(mode="json"),
            deadline_at=utc_now() + timedelta(seconds=config.queue_timeout_seconds),
            event_sequence=0,
        )
        self.session.add(response)
        conversation.next_ordinal += 1
        conversation.updated_at = utc_now()
        await self.session.flush()
        await reserve_credit(
            self.session, self.settings, self.workspace_id, response.id, "research_conversation"
        )
        self.session.info.setdefault("copilot_reservations", set()).add(response.id)
        await self.event(response, "request_accepted")
        job = await JobQueueService(self.session, self.settings).enqueue_job(
            JobQueueJobCreate(
                workspace_id=self.workspace_id,
                queue_name=QUEUE_NAME,
                job_type=JobQueueJobType.RESEARCH_CHAT,
                idempotency_key=f"copilot:{response.id}",
                payload_json={
                    "messageId": str(response.id),
                    "conversationId": str(conversation_id),
                },
                max_attempts=3,
            ),
            commit=False,
        )
        response.job_id = job.id
        logger.info(
            "research_copilot_accepted",
            extra={
                "workspace_id": str(self.workspace_id),
                "conversation_id": str(conversation_id),
                "message_id": str(response.id),
                "context_id": str(response.context_id),
            },
        )
        return response

    async def event(self, message: ResearchConversationMessage, event: str) -> None:
        message.event_sequence += 1
        self.session.add(
            ResearchConversationEvent(
                id=uuid4(),
                workspace_id=self.workspace_id,
                message_id=message.id,
                ordinal=message.event_sequence,
                event=event,
                status=message.status,
                stage=message.stage,
            )
        )
        await self.session.flush()

    async def cancel(self, conversation_id: UUID, identifier: UUID) -> ResearchConversationMessage:
        message = await self.message(conversation_id, identifier, lock=True)
        if message.status not in TERMINAL:
            message.status, message.stage, message.completed_at = (
                "cancelled",
                "cancelled",
                utc_now(),
            )
            message.error_code, message.error_message = (
                "copilot_cancelled",
                "Response generation was cancelled.",
            )
            await self.event(message, "cancelled")
        return message

    async def settle(self, message: ResearchConversationMessage) -> None:
        count = await self.session.scalar(
            select(func.count())
            .select_from(ResearchConversationCall)
            .where(ResearchConversationCall.message_id == message.id)
        )
        await finish_credit(self.session, self.settings, message.id, success=bool(count))

    async def preferences(self) -> Preferences:
        await self.active_user()
        row = await self.session.scalar(
            select(ResearchConversationPreference).where(
                ResearchConversationPreference.workspace_id == self.workspace_id,
                ResearchConversationPreference.user_id == self.user_id,
            )
        )
        return Preferences.model_validate(row.preferences_json) if row else Preferences()

    async def save_preferences(self, payload: Preferences | None) -> Preferences:
        await self.owner_lock()
        await self.active_user()
        row = await self.session.scalar(
            select(ResearchConversationPreference).where(
                ResearchConversationPreference.workspace_id == self.workspace_id,
                ResearchConversationPreference.user_id == self.user_id,
            )
        )
        if payload is None:
            if row:
                await self.session.delete(row)
            return Preferences()
        if row:
            row.preferences_json = payload.model_dump(mode="json")
            row.updated_at = utc_now()
        else:
            self.session.add(
                ResearchConversationPreference(
                    id=uuid4(),
                    workspace_id=self.workspace_id,
                    user_id=self.user_id,
                    preferences_json=payload.model_dump(mode="json"),
                )
            )
        return payload

    async def read_messages(self, rows: Sequence[ResearchConversationMessage]) -> list[MessageRead]:
        identifiers = [row.id for row in rows]
        if not identifiers:
            return []
        calls = (
            await self.session.scalars(
                select(ResearchConversationCall)
                .where(
                    ResearchConversationCall.workspace_id == self.workspace_id,
                    ResearchConversationCall.message_id.in_(identifiers),
                )
                .order_by(ResearchConversationCall.created_at, ResearchConversationCall.id)
            )
        ).all()
        tools = (
            await self.session.scalars(
                select(ResearchToolExecution)
                .where(
                    ResearchToolExecution.workspace_id == self.workspace_id,
                    ResearchToolExecution.message_id.in_(identifiers),
                )
                .order_by(ResearchToolExecution.created_at, ResearchToolExecution.id)
            )
        ).all()
        by_message_calls: dict[UUID, list[ResearchConversationCall]] = defaultdict(list)
        by_message_tools: dict[UUID, list[ResearchToolExecution]] = defaultdict(list)
        for call in calls:
            by_message_calls[call.message_id].append(call)
        for tool in tools:
            if tool.message_id is not None:
                by_message_tools[tool.message_id].append(tool)
        return [
            await self.read_message(
                row, calls=by_message_calls[row.id], tools=by_message_tools[row.id]
            )
            for row in rows
        ]

    async def read_message(
        self,
        message: ResearchConversationMessage,
        *,
        calls: Sequence[ResearchConversationCall] | None = None,
        tools: Sequence[ResearchToolExecution] | None = None,
    ) -> MessageRead:
        if (
            message.status in {"queued", "running"}
            and message.deadline_at is not None
            and message.deadline_at <= utc_now()
        ):
            message = await self.message(message.conversation_id, message.id, lock=True)
            if (
                message.status in {"queued", "running"}
                and message.deadline_at is not None
                and message.deadline_at <= utc_now()
            ):
                message.status, message.stage, message.completed_at = (
                    "failed",
                    "deadline_exceeded",
                    utc_now(),
                )
                message.error_code, message.error_message = (
                    "copilot_deadline",
                    "Response deadline expired; no unvalidated answer is published.",
                )
                await self.event(message, "failed")
                await self.session.commit()
                await self.settle(message)
        if calls is None:
            calls = (
                await self.session.scalars(
                    select(ResearchConversationCall)
                    .where(ResearchConversationCall.message_id == message.id)
                    .order_by(ResearchConversationCall.created_at, ResearchConversationCall.id)
                )
            ).all()
        if tools is None:
            tools = (
                await self.session.scalars(
                    select(ResearchToolExecution)
                    .where(
                        ResearchToolExecution.message_id == message.id,
                        ResearchToolExecution.workspace_id == self.workspace_id,
                    )
                    .order_by(ResearchToolExecution.created_at, ResearchToolExecution.id)
                    .limit(10)
                )
            ).all()
        return MessageRead(
            tool_executions=tuple(
                ToolExecutionRead(id=row.id, name=row.name, status=row.status) for row in tools
            ),
            id=message.id,
            conversation_id=message.conversation_id,
            context_id=message.context_id,
            reply_to_id=message.reply_to_id,
            retry_of_id=message.retry_of_id,
            ordinal=message.ordinal,
            role=message.role,
            text=message.text if message.role == "user" else None,
            status=message.status,
            stage=message.stage,
            response=CompletedResponse.model_validate(message.response_json)
            if message.status == "completed" and message.response_json
            else None,
            error_code=message.error_code,
            error_message=message.error_message,
            configuration=CopilotConfiguration.model_validate(message.configuration_json)
            if message.configuration_json
            else None,
            usage=tuple(
                CallUsage(
                    stage=call.call_key,
                    status=call.status,
                    input_tokens=call.input_tokens,
                    output_tokens=call.output_tokens,
                    latency_ms=call.latency_ms,
                    model=call.model,
                )
                for call in calls
            ),
            created_at=message.created_at,
            deadline_at=message.deadline_at,
        )

    @staticmethod
    def read_conversation(row: ResearchConversation) -> ConversationRead:
        return ConversationRead.model_validate(
            {
                "id": row.id,
                "workspace_id": row.workspace_id,
                "user_id": row.user_id,
                "title": row.title,
                "current_context_id": row.current_context_id,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )

    @staticmethod
    def read_context(row: ResearchConversationContext) -> ContextRead:
        return ContextRead(
            id=row.id,
            conversation_id=row.conversation_id,
            ordinal=row.ordinal,
            context=ResolvedContext.model_validate(row.context_json),
            created_at=row.created_at,
        )
