import asyncio
from contextlib import suppress
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.execution import AssessmentStopped, execute_assessment
from app.modules.ai_research.models import ResearchAssessment
from app.modules.ai_research.schemas import TERMINAL_STATUSES
from app.modules.ai_research.service import ResearchAssessmentService
from app.modules.billing.models import BillingUsage
from app.modules.job_queue.dispatcher import JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService


async def handle_research_assessment_job(
    job: JobQueueItem,
    session: AsyncSession,
    *,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
) -> JobQueueHandlerResult:
    try:
        run_id = UUID(str(job.payload_json["assessmentId"]))
    except (KeyError, ValueError, TypeError) as error:
        raise AppError(
            422, "invalid_research_job", "Research assessment job payload is invalid."
        ) from error
    if job.workspace_id is None or job.locked_by is None:
        raise AppError(
            422,
            "invalid_research_job",
            "Research assessment requires a workspace and leased worker.",
        )
    workspace_id, job_id, worker_id, attempt = job.workspace_id, job.id, job.locked_by, job.attempts
    run = await ResearchAssessmentService(session, settings).get(workspace_id, run_id)
    if run.job_id != job_id:
        raise AppError(
            409, "research_job_superseded", "Research job no longer belongs to this assessment."
        )
    await session.commit()

    async def watch() -> None:
        heartbeat_elapsed = 0
        while True:
            await asyncio.sleep(1)
            heartbeat_elapsed += 1
            async with factory() as monitoring:
                leased = await monitoring.scalar(
                    select(JobQueueItem).where(JobQueueItem.id == job_id).with_for_update()
                )
                current = await monitoring.get(ResearchAssessment, run_id)
                if (
                    leased is None
                    or leased.status != "running"
                    or leased.locked_by != worker_id
                    or leased.attempts != attempt
                    or leased.locked_until is None
                    or leased.locked_until <= utc_now()
                ):
                    raise AssessmentStopped("Research worker lease was lost")
                if (
                    current is None
                    or current.job_id != job_id
                    or current.status == "cancelled"
                    or current.deadline_at <= utc_now()
                    or not settings.ai_research_enabled
                ):
                    raise AssessmentStopped("Assessment stopped or deadline exceeded")
                if heartbeat_elapsed >= max(1, settings.job_queue_lock_seconds // 3):
                    await JobQueueService(monitoring, settings).heartbeat(
                        job_id, worker_id, commit=False
                    )
                    heartbeat_elapsed = 0
                await monitoring.commit()

    watch_task = asyncio.create_task(watch())
    execution_task = asyncio.create_task(
        execute_assessment(factory, settings, run_id, workspace_id, job_id, worker_id, attempt)
    )
    try:
        done, _ = await asyncio.wait(
            {watch_task, execution_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if execution_task not in done:
            execution_task.cancel()
            with suppress(asyncio.CancelledError, AssessmentStopped):
                await execution_task
            async with factory() as stopped_session:
                current = await ResearchAssessmentService(stopped_session, settings).get(
                    workspace_id, run_id
                )
                if current.status in TERMINAL_STATUSES:
                    await ResearchAssessmentService(stopped_session, settings).settle(current)
                    status = current.status
                else:
                    try:
                        watch_task.result()
                    except Exception:
                        raise AssessmentStopped(
                            "Assessment monitoring stopped or its worker lease was lost."
                        ) from None
                    raise AssessmentStopped("Assessment monitoring ended before completion.")
        else:
            status = await execution_task
        leased = await session.scalar(
            select(JobQueueItem)
            .where(JobQueueItem.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            leased is None
            or leased.locked_by != worker_id
            or leased.attempts != attempt
            or leased.locked_until is None
            or leased.locked_until <= utc_now()
        ):
            raise AssessmentStopped("Research worker lease was lost before job completion")
        if status == "completed":
            from app.modules.research_scanner.artifacts import enqueue_completion

            await enqueue_completion(session, settings, workspace_id, "assessment", run_id)
        result = {"assessmentId": str(run_id), "status": status}
        await JobQueueService(session, settings).complete_job(
            job_id, result, completed_with_warnings=status != "completed", commit=True
        )
        return JobQueueHandlerResult(
            result_json=result, completed_with_warnings=status != "completed"
        )
    finally:
        watch_task.cancel()
        execution_task.cancel()
        await asyncio.gather(watch_task, execution_task, return_exceptions=True)


async def reconcile_research_assessments(session: AsyncSession, settings: Settings) -> None:
    rows = (
        await session.scalars(
            select(ResearchAssessment)
            .where(ResearchAssessment.status.in_(["queued", "running"]))
            .order_by(ResearchAssessment.deadline_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
    ).all()
    changed = []
    for run in rows:
        job = await session.get(JobQueueItem, run.job_id) if run.job_id else None
        exhausted = (
            job is None
            or job.status in {"failed", "dead_letter", "cancelled"}
            or (
                job.status == "running"
                and job.locked_until is not None
                and job.locked_until <= utc_now()
                and job.attempts >= job.max_attempts
            )
        )
        if run.deadline_at <= utc_now() or exhausted:
            run.status, run.stage = (
                ("cancelled" if job is not None and job.status == "cancelled" else "failed"),
                "worker_reconciliation",
            )
            run.error_code, run.error_message = (
                "research_worker_interrupted",
                "Assessment deadline or job recovery limit was reached; no reviewed conclusion is available.",
            )
            run.completed_at = utc_now()
            changed.append(run)
    await session.commit()
    manager = ResearchAssessmentService(session, settings)
    for run in changed:
        await manager.settle(run)

    if settings.billing_enabled:
        unsettled = (
            await session.scalars(
                select(ResearchAssessment)
                .join(
                    BillingUsage,
                    BillingUsage.operation_id == ResearchAssessment.billing_operation_id,
                )
                .where(
                    ResearchAssessment.status.in_(TERMINAL_STATUSES),
                    BillingUsage.status == "reserved",
                )
                .order_by(ResearchAssessment.created_at)
                .limit(20)
            )
        ).all()
        for run in unsettled:
            await manager.settle(run)
