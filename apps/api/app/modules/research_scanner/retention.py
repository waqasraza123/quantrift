from datetime import timedelta

from sqlalchemy import String, delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.time import utc_now
from app.modules.job_queue.models import JobQueueItem
from app.modules.notifications.models import NotificationMessage
from app.modules.research_scanner.models import HistoricalDiscoveryObservation, ResearchDiscoveryRun


async def retain_research(session: AsyncSession, settings: Settings) -> None:
    if not settings.scheduled_research_enabled:
        return
    cutoff = utc_now() - timedelta(days=settings.scheduled_research_retention_days)
    saved = exists(
        select(HistoricalDiscoveryObservation.id).where(
            HistoricalDiscoveryObservation.run_id == ResearchDiscoveryRun.id,
            (
                HistoricalDiscoveryObservation.saved.is_(True)
                | HistoricalDiscoveryObservation.snapshot_id.is_not(None)
            ),
        )
    )
    pending = exists(
        select(JobQueueItem.id).where(
            JobQueueItem.job_type.in_(["research.discover", "research.digest_delivery"]),
            JobQueueItem.payload_json["runId"].astext == ResearchDiscoveryRun.id.cast(String),
            JobQueueItem.status.in_(["pending", "scheduled", "retrying", "running"]),
        )
    )
    rows = (
        await session.scalars(
            select(ResearchDiscoveryRun)
            .where(
                ResearchDiscoveryRun.created_at < cutoff,
                ResearchDiscoveryRun.status.in_(["completed", "partial", "failed", "cancelled"]),
                ~saved,
                ~pending,
            )
            .order_by(ResearchDiscoveryRun.created_at, ResearchDiscoveryRun.id)
            .with_for_update(skip_locked=True)
            .limit(settings.scheduled_research_scheduler_batch)
        )
    ).all()
    for run in rows:
        pinned = await session.scalar(
            select(HistoricalDiscoveryObservation.id)
            .where(
                HistoricalDiscoveryObservation.run_id == run.id,
                (
                    HistoricalDiscoveryObservation.saved.is_(True)
                    | HistoricalDiscoveryObservation.snapshot_id.is_not(None)
                ),
            )
            .limit(1)
        )
        active = await session.scalar(
            select(JobQueueItem.id)
            .where(
                JobQueueItem.workspace_id == run.workspace_id,
                JobQueueItem.payload_json["runId"].astext == str(run.id),
                JobQueueItem.status.in_(["pending", "scheduled", "retrying", "running"]),
            )
            .limit(1)
        )
        if pinned is not None or active is not None:
            continue
        await session.execute(
            delete(NotificationMessage).where(
                NotificationMessage.workspace_id == run.workspace_id,
                NotificationMessage.user_id == run.user_id,
                NotificationMessage.source_type == "historical_research",
                NotificationMessage.source_id == run.id,
                NotificationMessage.payload_json["run_id"].astext == str(run.id),
            )
        )
        await session.delete(run)
    retained_run = exists(
        select(ResearchDiscoveryRun.id).where(
            ResearchDiscoveryRun.workspace_id == NotificationMessage.workspace_id,
            ResearchDiscoveryRun.user_id == NotificationMessage.user_id,
            ResearchDiscoveryRun.id.cast(String)
            == NotificationMessage.payload_json["run_id"].astext,
        )
    )
    pending_delivery = exists(
        select(JobQueueItem.id).where(
            JobQueueItem.workspace_id == NotificationMessage.workspace_id,
            JobQueueItem.job_type == "research.digest_delivery",
            JobQueueItem.payload_json["userId"].astext == NotificationMessage.user_id.cast(String),
            (
                (
                    JobQueueItem.payload_json["runId"].astext
                    == NotificationMessage.payload_json["run_id"].astext
                )
                | (
                    JobQueueItem.payload_json["artifactId"].astext
                    == NotificationMessage.payload_json["artifact_id"].astext
                )
            ),
            JobQueueItem.status.in_(["pending", "scheduled", "retrying", "running"]),
        )
    )
    messages = (
        await session.scalars(
            select(NotificationMessage)
            .where(
                NotificationMessage.source_type == "historical_research",
                NotificationMessage.created_at < cutoff,
                ~retained_run,
                ~pending_delivery,
            )
            .order_by(NotificationMessage.created_at, NotificationMessage.id)
            .with_for_update(skip_locked=True)
            .limit(settings.scheduled_research_scheduler_batch)
        )
    ).all()
    for message in messages:
        await session.delete(message)
    await session.commit()
