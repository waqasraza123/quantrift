import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.execution import AssessmentStopped
from app.modules.job_queue.dispatcher import JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.paper_lab.models import HistoricalValuation, PaperSimulationRun, VirtualPortfolio
from app.modules.paper_lab.accounting import value_account
from app.modules.paper_lab.schemas import Account, RunConfiguration
from app.modules.paper_lab.service import PaperLabService
from app.modules.paper_lab.replay import advance_batch, prepare_batch

logger = logging.getLogger(__name__)


async def handle_paper_replay(
    job: JobQueueItem, session: AsyncSession, *, settings: Settings
) -> JobQueueHandlerResult:
    try:
        run_id, purpose = UUID(str(job.payload_json["runId"])), str(job.payload_json["purpose"])
    except (KeyError, ValueError):
        raise AppError(422, "paper_job_payload", "Invalid historical simulation job.") from None
    if purpose not in {"prepare", "advance"} or job.workspace_id is None:
        raise AppError(
            422, "paper_job_scope", "A scoped simulation job and explicit purpose are required."
        )
    owner, attempt, job_id, workspace_id = job.locked_by, job.attempts, job.id, job.workspace_id
    await session.commit()
    while True:
        run = await session.scalar(
            select(PaperSimulationRun)
            .where(PaperSimulationRun.id == run_id, PaperSimulationRun.workspace_id == workspace_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        current_job = await session.scalar(
            select(JobQueueItem)
            .where(JobQueueItem.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            current_job is None
            or current_job.status != "running"
            or current_job.locked_by != owner
            or current_job.attempts != attempt
            or current_job.locked_until is None
            or current_job.locked_until <= utc_now()
        ):
            await session.rollback()
            raise AssessmentStopped("Historical simulation worker lease was lost")
        if run is None:
            raise AppError(404, "paper_job_missing", "Historical simulation no longer exists.")
        if run.job_id != job_id or run.status not in {"running", "preparing"}:
            await JobQueueService(session, settings).complete_job(
                job_id, {"runId": str(run.id), "status": run.status}, completed_with_warnings=True
            )
            return JobQueueHandlerResult(
                result_json={"runId": str(run.id), "status": run.status},
                completed_with_warnings=True,
            )
        portfolio = await session.get(VirtualPortfolio, run.portfolio_id)
        service = PaperLabService(session, settings, workspace_id, portfolio.user_id)
        try:
            await service.authorize()
            service.enabled()
            if run.deadline_at is None or run.deadline_at <= utc_now():
                raise AppError(
                    408,
                    "paper_job_deadline",
                    "Replay deadline expired; explicitly resume from the last committed checkpoint.",
                )
            async with session.begin_nested():
                finished = await (
                    prepare_batch(session, run, settings.paper_lab_batch_size)
                    if purpose == "prepare"
                    else advance_batch(session, run, settings.paper_lab_batch_size)
                )
                if current_job.locked_until <= utc_now() or run.deadline_at <= utc_now():
                    raise AssessmentStopped(
                        "Simulation lease or deadline expired during the atomic batch"
                    )
                if finished:
                    if run.status == "completed":
                        run.completed_at = utc_now()
                    run.error_code, run.error_message = None, None
                    run.job_id = None
            if finished:
                await JobQueueService(session, settings).complete_job(
                    job_id, {"runId": str(run.id), "status": run.status}
                )
                return JobQueueHandlerResult(
                    result_json={"runId": str(run.id), "status": run.status}
                )
            current_job.locked_until = utc_now() + timedelta(
                seconds=settings.job_queue_lock_seconds
            )
            await session.commit()
            logger.info(
                "paper_replay_checkpoint",
                extra={
                    "run_id": str(run.id),
                    "workspace_id": str(workspace_id),
                    "purpose": purpose,
                },
            )
        except AppError as error:
            await session.refresh(run)
            run.status, run.error_code, run.error_message, run.job_id = (
                "incomplete",
                error.code,
                error.message,
                None,
            )
            if purpose == "advance":
                config = RunConfiguration.model_validate(run.configuration_json)
                from app.modules.candles.timeframes import timeframe_duration

                at = run.replay_at + timeframe_duration(config.timeframe)
                exists = await session.scalar(
                    select(HistoricalValuation.id).where(
                        HistoricalValuation.run_id == run.id,
                        HistoricalValuation.at == at,
                        HistoricalValuation.complete.is_(False),
                    )
                )
                if exists is None:
                    account = Account.model_validate(run.account_json)
                    point = value_account(account, at, {}).model_copy(
                        update={
                            "complete": False,
                            "equity": None,
                            "holdings_value": None,
                            "unrealized": None,
                            "warnings": (error.message,),
                        }
                    )
                    session.add(
                        HistoricalValuation(
                            workspace_id=workspace_id,
                            run_id=run.id,
                            at=at,
                            complete=False,
                            equity=None,
                            input_hash=run.dataset_hash,
                            result_json=point.model_dump(mode="json"),
                        )
                    )
            await JobQueueService(session, settings).complete_job(
                job_id,
                {"runId": str(run.id), "status": "incomplete", "code": error.code},
                completed_with_warnings=True,
            )
            return JobQueueHandlerResult(
                result_json={"runId": str(run.id), "status": "incomplete"},
                completed_with_warnings=True,
            )
        await asyncio.sleep(0)


async def reconcile_paper_jobs(session: AsyncSession, settings: Settings) -> None:
    runs = (
        await session.scalars(
            select(PaperSimulationRun)
            .where(PaperSimulationRun.status.in_(["running", "preparing"]))
            .order_by(PaperSimulationRun.deadline_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for run in runs:
        job = await session.get(JobQueueItem, run.job_id) if run.job_id else None
        if (
            not settings.paper_lab_enabled
            or run.deadline_at is None
            or run.deadline_at <= utc_now()
            or job is None
            or job.status in {"failed", "dead_letter", "cancelled"}
            or (
                job.status == "running"
                and job.locked_until is not None
                and job.locked_until <= utc_now()
                and job.attempts >= job.max_attempts
            )
        ):
            run.status, run.error_code, run.error_message, run.job_id = (
                "incomplete",
                "paper_worker_interrupted",
                "Explicitly resume the last committed checkpoint; earlier accounting remains unchanged.",
                None,
            )
    await session.commit()
