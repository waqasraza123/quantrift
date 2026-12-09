from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.billing.usage import release_uncommitted_credits
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService, terminal_statuses

LEASE_FENCED_JOB_TYPES = frozenset(
    {
        "research.replay",
        "research.assess",
        "research.chat",
        "simulation.replay",
        "research.discover",
        "research.digest_delivery",
    }
)


@dataclass(frozen=True)
class JobQueueHandlerResult:
    result_json: dict[str, Any] = field(default_factory=dict)
    completed_with_warnings: bool = False


JobQueueHandler = Callable[[JobQueueItem, AsyncSession], Awaitable[JobQueueHandlerResult]]


class JobQueueDispatcher:
    def __init__(
        self,
        session: AsyncSession,
        service: JobQueueService | None = None,
        handlers: dict[str, JobQueueHandler] | None = None,
    ) -> None:
        self.session = session
        self.service = service or JobQueueService(session)
        self.handlers = handlers or {}

    def register_handler(self, job_type: str, handler: JobQueueHandler) -> None:
        self.handlers[job_type] = handler

    async def dispatch_job(self, job_id: UUID, worker_id: str) -> JobQueueItem:
        try:
            return await self.dispatch_leased_job(job_id, worker_id)
        finally:
            await release_uncommitted_credits(self.session)

    async def dispatch_leased_job(self, job_id: UUID, worker_id: str) -> JobQueueItem:
        job = await self.service.start_job(job_id, worker_id=worker_id, commit=False)
        handler = self.handlers.get(job.job_type)
        if handler is None:
            return await self.service.fail_job(
                job.id,
                "unsupported_job_type",
                f"No handler is registered for job type {job.job_type}",
                commit=True,
            )
        claimed_attempt, claimed_owner, claimed_type = job.attempts, job.locked_by, job.job_type
        try:
            result = await handler(job, self.session)
        except Exception as error:
            protected = claimed_type in LEASE_FENCED_JOB_TYPES
            if protected:
                job = await self.leased_record(job_id, claimed_attempt, claimed_owner)
            error_code = (
                error.code if protected and isinstance(error, AppError) else type(error).__name__
            )
            error_message = (
                "Research worker failed before completion; inspect its scoped execution status."
                if protected
                else str(error)
            )
            if job.attempts >= job.max_attempts:
                job.error_code = error_code[:120]
                job.error_message = error_message[:2000]
                return await self.service.move_to_dead_letter(job.id, commit=True)
            failed = await self.service.fail_job(
                job.id,
                error_code,
                error_message,
                commit=False,
            )
            failed.status = "running"
            await self.service.retry_job(failed.id, commit=True)
            return failed
        if claimed_type in LEASE_FENCED_JOB_TYPES:
            job = await self.leased_record(
                job_id, claimed_attempt, claimed_owner, allow_terminal=True
            )
        return await self.service.complete_job(
            job.id,
            result.result_json,
            completed_with_warnings=result.completed_with_warnings,
            commit=True,
        )

    async def leased_record(
        self,
        job_id: UUID,
        attempt: int,
        owner: str | None,
        *,
        allow_terminal: bool = False,
    ) -> JobQueueItem:
        if not self.session.is_active:
            await self.session.rollback()
        current = await self.session.scalar(
            select(JobQueueItem)
            .where(JobQueueItem.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if current is not None and current.attempts == attempt:
            if allow_terminal and current.status in terminal_statuses():
                return current
            if (
                owner is not None
                and current.locked_by == owner
                and current.status == "running"
                and current.locked_until is not None
                and current.locked_until > utc_now()
            ):
                return current
        await self.session.rollback()
        raise AppError(
            409,
            "research_lease_lost",
            "Research job ownership changed; stale worker cannot update it.",
        )
