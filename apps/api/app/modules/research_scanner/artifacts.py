from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.models import ResearchAssessment
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.job_queue.dispatcher import JobQueueDispatcher, JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem, JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.notifications.adapters.base import NotificationAdapter
from app.modules.notifications.models import NotificationMessage
from app.modules.research_scanner.channels import email_available
from app.modules.research_scanner.clock import delivery_available_at
from app.modules.research_scanner.contracts import RESEARCH_QUEUE, ScheduleWrite
from app.modules.research_scanner.delivery import deliver_message
from app.modules.research_scanner.models import ResearchSchedule
from app.modules.research_scanner.service import authorized_owner


async def enqueue_completion(
    session: AsyncSession,
    settings: Settings,
    workspace_id: UUID,
    artifact_type: str,
    artifact_id: UUID,
    cursor: UUID | None = None,
) -> None:
    if not settings.scheduled_research_enabled or not settings.research_notifications_enabled:
        return
    await JobQueueService(session, settings).enqueue_job(
        JobQueueJobCreate(
            workspace_id=workspace_id,
            queue_name=RESEARCH_QUEUE,
            job_type=JobQueueJobType.RESEARCH_DIGEST_DELIVERY,
            idempotency_key=f"research-artifact:{artifact_type}:{artifact_id}:fanout:{cursor}",
            max_attempts=settings.scheduled_research_retry_limit,
            payload_json={
                "phase": "fanout",
                "artifactType": artifact_type,
                "artifactId": str(artifact_id),
                "recipientCursor": str(cursor) if cursor else None,
            },
        ),
        commit=False,
    )


async def enqueue_artifact_delivery(
    session: AsyncSession,
    settings: Settings,
    workspace_id: UUID,
    artifact_type: str,
    artifact_id: UUID,
    schedule: ResearchSchedule,
    channel: str,
    generation: int = 0,
    available_at: datetime | None = None,
) -> None:
    await JobQueueService(session, settings).enqueue_job(
        JobQueueJobCreate(
            workspace_id=workspace_id,
            queue_name=RESEARCH_QUEUE,
            job_type=JobQueueJobType.RESEARCH_DIGEST_DELIVERY,
            idempotency_key=f"research-artifact:{artifact_type}:{artifact_id}:{schedule.user_id}:{channel}:{generation}",
            scheduled_at=available_at,
            max_attempts=settings.scheduled_research_retry_limit,
            payload_json={
                "phase": "artifact",
                "artifactType": artifact_type,
                "artifactId": str(artifact_id),
                "scheduleId": str(schedule.id),
                "userId": str(schedule.user_id),
                "channel": channel,
                "generation": generation,
            },
        ),
        commit=False,
    )


async def artifact_content(
    session: AsyncSession, workspace_id: UUID, artifact_type: str, artifact_id: UUID
) -> tuple[str, str, str]:
    if artifact_type == "assessment":
        row = await session.scalar(
            select(ResearchAssessment).where(
                ResearchAssessment.id == artifact_id,
                ResearchAssessment.workspace_id == workspace_id,
                ResearchAssessment.status == "completed",
            )
        )
        if row is None:
            raise AppError(
                404, "research_artifact_missing", "Completed historical assessment is unavailable."
            )
        snapshot = await session.scalar(
            select(MarketResearchSnapshot).where(
                MarketResearchSnapshot.id == row.snapshot_id,
                MarketResearchSnapshot.workspace_id == workspace_id,
            )
        )
        if snapshot is None:
            raise AppError(
                404, "research_artifact_missing", "Assessment historical context is unavailable."
            )
        params = {
            "workspaceId": str(workspace_id),
            "sourceId": str(snapshot.source_id),
            "symbolId": str(snapshot.symbol_id),
            "nativeObservation": snapshot.observation_at.isoformat(),
            "researchSnapshotId": str(snapshot.id),
            "researchAction": "Copilot",
        }
        return (
            "Research assessment completed",
            "An explicitly requested historical assessment completed. Its interpretation remains separate from deterministic indicator evidence; inspect its original research context.",
            "/terminal?" + urlencode(params),
        )
    if artifact_type == "experiment":
        experiment = await session.scalar(
            select(BacktestExperimentRun).where(
                BacktestExperimentRun.id == artifact_id,
                BacktestExperimentRun.workspace_id == workspace_id,
                BacktestExperimentRun.status.in_(["completed", "completed_with_warnings"]),
            )
        )
        if experiment is None:
            raise AppError(
                404, "research_artifact_missing", "Completed historical experiment is unavailable."
            )
        configuration = ResearchExperimentCreate.model_validate(experiment.filters_json["request"])
        first = configuration.series[0]
        params = {
            "workspaceId": str(workspace_id),
            "researchAction": "Experiments",
            "researchExperimentId": str(artifact_id),
            "nativeObservation": configuration.data_cutoff_at.isoformat(),
            "sourceId": str(first.source_id),
            "symbolId": str(first.symbol_id),
            "timeframe": configuration.research_configuration.lower_timeframe.value,
        }
        return (
            "Historical experiment completed",
            "An explicitly requested historical experiment completed. Subsequent outcomes belong to retrospective research; inspect the stored configuration and cohort limitations.",
            "/terminal?" + urlencode(params),
        )
    raise AppError(422, "research_artifact_type", "Unsupported historical research artifact.")


async def handle_artifact_delivery(
    job: JobQueueItem,
    session: AsyncSession,
    settings: Settings,
    adapters: dict[str, NotificationAdapter] | None = None,
) -> JobQueueHandlerResult:
    attempt, owner = job.attempts, job.locked_by
    await JobQueueDispatcher(session).leased_record(job.id, attempt, owner)
    if job.workspace_id is None:
        raise AppError(
            403, "research_artifact_scope", "Research notification requires a workspace."
        )
    workspace_id = job.workspace_id
    if not settings.scheduled_research_enabled or not settings.research_notifications_enabled:
        return JobQueueHandlerResult(result_json={"delivery": "disabled"})
    artifact_type, artifact_id = (
        str(job.payload_json["artifactType"]),
        UUID(str(job.payload_json["artifactId"])),
    )
    title, body, url = await artifact_content(session, workspace_id, artifact_type, artifact_id)
    if job.payload_json.get("phase") == "fanout":
        query = select(ResearchSchedule).where(
            ResearchSchedule.workspace_id == workspace_id,
            ResearchSchedule.settings_json["notifications"]["enabled"].as_boolean().is_(True),
        )
        cursor = job.payload_json.get("recipientCursor")
        if cursor:
            query = query.where(ResearchSchedule.id > UUID(str(cursor)))
        rows = (
            await session.scalars(
                query.order_by(ResearchSchedule.id).limit(
                    settings.scheduled_research_scheduler_batch + 1
                )
            )
        ).all()
        for schedule in rows[: settings.scheduled_research_scheduler_batch]:
            preference = ScheduleWrite.model_validate(schedule.settings_json).notifications
            if preference.muted:
                continue
            await enqueue_artifact_delivery(
                session, settings, workspace_id, artifact_type, artifact_id, schedule, "in_app"
            )
            if preference.email_opt_in:
                await enqueue_artifact_delivery(
                    session, settings, workspace_id, artifact_type, artifact_id, schedule, "email"
                )
        if len(rows) > settings.scheduled_research_scheduler_batch:
            await enqueue_completion(
                session,
                settings,
                workspace_id,
                artifact_type,
                artifact_id,
                rows[settings.scheduled_research_scheduler_batch - 1].id,
            )
        await JobQueueDispatcher(session).leased_record(job.id, attempt, owner)
        return JobQueueHandlerResult(
            result_json={
                "artifactId": str(artifact_id),
                "recipients": min(len(rows), settings.scheduled_research_scheduler_batch),
            }
        )
    user_id = UUID(str(job.payload_json["userId"]))
    schedule = await session.scalar(
        select(ResearchSchedule).where(
            ResearchSchedule.id == UUID(str(job.payload_json["scheduleId"])),
            ResearchSchedule.workspace_id == workspace_id,
            ResearchSchedule.user_id == user_id,
        )
    )
    current = ScheduleWrite.model_validate(schedule.settings_json) if schedule else ScheduleWrite()
    channel = str(job.payload_json.get("channel", "in_app"))
    if channel not in {"in_app", "email"}:
        raise AppError(
            422, "research_artifact_channel", "Unsupported research notification channel."
        )
    eligible = (
        current.notifications.enabled
        and not current.notifications.muted
        and await authorized_owner(session, workspace_id, user_id)
    )
    if channel == "email":
        eligible = eligible and current.notifications.email_opt_in and email_available(settings)
    if not eligible or schedule is None:
        return JobQueueHandlerResult(
            result_json={"artifactId": str(artifact_id), "delivery": "disabled"}
        )
    available = delivery_available_at(utc_now(), current)
    generation = int(str(job.payload_json.get("generation", 0)))
    if available > utc_now():
        if generation >= settings.scheduled_research_delivery_deferrals:
            raise AppError(
                409,
                "research_delivery_deferrals",
                "Research notification exceeded quiet-hour deferrals.",
            )
        await enqueue_artifact_delivery(
            session,
            settings,
            workspace_id,
            artifact_type,
            artifact_id,
            schedule,
            channel,
            generation + 1,
            available,
        )
        return JobQueueHandlerResult(
            result_json={"artifactId": str(artifact_id), "delivery": "quiet_hours"}
        )
    identifier = uuid5(artifact_id, f"{workspace_id}:{user_id}:{channel}")
    message = await session.scalar(
        select(NotificationMessage).where(
            NotificationMessage.id == identifier,
            NotificationMessage.workspace_id == workspace_id,
            NotificationMessage.user_id == user_id,
        )
    )
    if message is None:
        message = NotificationMessage(
            id=identifier,
            workspace_id=workspace_id,
            user_id=user_id,
            channel=channel,
            event_type="research_assessment_completed"
            if artifact_type == "assessment"
            else "historical_experiment_completed",
            severity="info",
            status="queued",
            source_type="historical_research",
            source_id=artifact_id,
            title=title,
            body=body,
            payload_json={
                "artifact_type": artifact_type,
                "artifact_id": str(artifact_id),
                "url": url,
            },
            idempotency_key=f"research-artifact:{identifier}",
            blocked_terms_json=[],
            attempts=0,
            max_attempts=settings.scheduled_research_retry_limit,
            result_json={"history": []},
        )
        session.add(message)
        await session.flush()
    await deliver_message(session, settings, job, message, current, schedule.id, adapters)
    return JobQueueHandlerResult(
        result_json={
            "artifactId": str(artifact_id),
            "notificationId": str(message.id),
            "delivery": channel,
        }
    )
