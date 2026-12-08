import asyncio
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.execution import AssessmentStopped
from app.modules.job_queue.dispatcher import JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.research_copilot.execution import execute_message
from app.modules.research_copilot.models import (
    ResearchConversation,
    ResearchConversationMessage,
    ResearchToolExecution,
)
from app.modules.research_copilot.schemas import TERMINAL
from app.modules.research_copilot.service import CopilotService


async def handle_copilot_job(
    job: JobQueueItem,
    session: AsyncSession,
    *,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
) -> JobQueueHandlerResult:
    try:
        message_id, conversation_id = (
            UUID(str(job.payload_json["messageId"])),
            UUID(str(job.payload_json["conversationId"])),
        )
    except (ValueError, KeyError, TypeError):
        raise AppError(422, "copilot_job_invalid", "Copilot job payload is invalid.") from None
    conversation = await session.scalar(
        select(ResearchConversation).where(
            ResearchConversation.id == conversation_id,
            ResearchConversation.workspace_id == job.workspace_id,
        )
    )
    message = await session.scalar(
        select(ResearchConversationMessage).where(
            ResearchConversationMessage.id == message_id,
            ResearchConversationMessage.workspace_id == job.workspace_id,
            ResearchConversationMessage.conversation_id == conversation_id,
        )
    )
    if (
        conversation is None
        or message is None
        or message.job_id != job.id
        or job.workspace_id is None
        or job.locked_by is None
    ):
        raise AppError(
            409,
            "copilot_job_scope",
            "Copilot job no longer owns the requested conversation response.",
        )
    workspace_id, user_id, worker_id, attempt, job_id = (
        job.workspace_id,
        conversation.user_id,
        job.locked_by,
        job.attempts,
        job.id,
    )
    if conversation.deleted_at is not None:
        return JobQueueHandlerResult(
            result_json={"messageId": str(message_id), "status": "cancelled"},
            completed_with_warnings=True,
        )
    await session.commit()

    async def monitor() -> None:
        elapsed = 0
        while True:
            await asyncio.sleep(1)
            elapsed += 1
            async with factory() as monitoring:
                current_job = await monitoring.scalar(
                    select(JobQueueItem).where(JobQueueItem.id == job_id).with_for_update()
                )
                current = await monitoring.get(ResearchConversationMessage, message_id)
                parent = await monitoring.get(ResearchConversation, conversation_id)
                if (
                    current_job is None
                    or current_job.locked_by != worker_id
                    or current_job.attempts != attempt
                    or current_job.status != "running"
                    or current_job.locked_until is None
                    or current_job.locked_until <= utc_now()
                ):
                    raise AssessmentStopped("Copilot job lease was lost")
                if (
                    parent is None
                    or parent.deleted_at is not None
                    or current is None
                    or current.status in TERMINAL
                    or current.deadline_at is None
                    or current.deadline_at <= utc_now()
                    or not settings.research_copilot_enabled
                ):
                    raise AssessmentStopped("Copilot response stopped, expired or was cancelled")
                if elapsed >= max(1, settings.job_queue_lock_seconds // 3):
                    await JobQueueService(monitoring, settings).heartbeat(
                        job_id, worker_id, commit=False
                    )
                    elapsed = 0
                await monitoring.commit()

    monitor_task = asyncio.create_task(monitor())
    generation = asyncio.create_task(
        execute_message(
            factory,
            settings,
            message_id,
            conversation_id,
            workspace_id,
            user_id,
            job_id,
            worker_id,
            attempt,
        )
    )
    try:
        done, _ = await asyncio.wait(
            {monitor_task, generation}, return_when=asyncio.FIRST_COMPLETED
        )
        if generation in done:
            status = await generation
        else:
            generation.cancel()
            await asyncio.gather(generation, return_exceptions=True)
            async with factory() as reading:
                current = await reading.get(ResearchConversationMessage, message_id)
                if current is None or current.status not in TERMINAL:
                    raise AssessmentStopped(
                        "Copilot monitoring or worker lease ended before response completion"
                    )
                status = current.status
                await CopilotService(reading, settings, workspace_id, user_id).settle(current)
        current_job = await session.scalar(
            select(JobQueueItem)
            .where(JobQueueItem.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            current_job is None
            or current_job.locked_by != worker_id
            or current_job.attempts != attempt
            or current_job.locked_until is None
            or current_job.locked_until <= utc_now()
        ):
            raise AssessmentStopped("Stale copilot worker cannot complete a reclaimed job")
        result = {"messageId": str(message_id), "status": status}
        await JobQueueService(session, settings).complete_job(
            job_id, result, completed_with_warnings=status != "completed"
        )
        return JobQueueHandlerResult(
            result_json=result, completed_with_warnings=status != "completed"
        )
    except (asyncio.CancelledError, AssessmentStopped, AppError):
        raise
    except Exception:
        raise AppError(
            503,
            "copilot_worker_failure",
            "Copilot worker execution failed; no unvalidated response is available.",
        ) from None
    finally:
        monitor_task.cancel()
        generation.cancel()
        await asyncio.gather(monitor_task, generation, return_exceptions=True)


async def reconcile_copilot(session: AsyncSession, settings: Settings) -> None:
    rows = (
        await session.scalars(
            select(ResearchConversationMessage)
            .where(ResearchConversationMessage.status.in_(["queued", "running"]))
            .order_by(ResearchConversationMessage.deadline_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
    ).all()
    changed = []
    for message in rows:
        job = await session.get(JobQueueItem, message.job_id) if message.job_id else None
        parent = await session.get(ResearchConversation, message.conversation_id)
        lost = (
            not settings.research_copilot_enabled
            or job is None
            or job.status in {"failed", "dead_letter", "cancelled"}
            or (
                job.status == "running"
                and job.locked_until is not None
                and job.locked_until <= utc_now()
                and job.attempts >= job.max_attempts
            )
        )
        if (
            parent is None
            or parent.deleted_at is not None
            or lost
            or message.deadline_at is None
            or message.deadline_at <= utc_now()
        ):
            message.status, message.stage, message.completed_at = (
                "failed",
                "worker_reconciliation",
                utc_now(),
            )
            message.error_code, message.error_message = (
                "copilot_worker_interrupted",
                "Conversation response expired or its worker recovery allowance ended. Explicit retry preserves the original record.",
            )
            if parent:
                manager = CopilotService(session, settings, message.workspace_id, parent.user_id)
                await manager.event(message, "failed")
            changed.append((message, parent.user_id if parent else None))
    await session.commit()
    for message, user_id in changed:
        if user_id:
            await CopilotService(session, settings, message.workspace_id, user_id).settle(message)
    cutoff = utc_now() - timedelta(days=settings.research_copilot_retention_days)
    parents = (
        await session.scalars(
            select(ResearchConversation)
            .where(
                or_(
                    ResearchConversation.updated_at < cutoff,
                    ResearchConversation.deleted_at
                    < utc_now()
                    - timedelta(
                        seconds=settings.research_copilot_deadline_seconds
                        + settings.research_copilot_queue_timeout_seconds
                    ),
                )
            )
            .order_by(ResearchConversation.updated_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for parent in parents:
        active = await session.scalar(
            select(ResearchConversationMessage.id)
            .where(
                ResearchConversationMessage.conversation_id == parent.id,
                ResearchConversationMessage.status.in_(["queued", "running"]),
            )
            .limit(1)
        )
        if active is None:
            await session.delete(parent)
    await session.commit()
    audits = (
        await session.scalars(
            select(ResearchToolExecution.id)
            .where(
                ResearchToolExecution.message_id.is_(None),
                ResearchToolExecution.created_at < cutoff,
            )
            .order_by(ResearchToolExecution.created_at)
            .limit(100)
        )
    ).all()
    if audits:
        await session.execute(
            delete(ResearchToolExecution).where(ResearchToolExecution.id.in_(audits))
        )
        await session.commit()
