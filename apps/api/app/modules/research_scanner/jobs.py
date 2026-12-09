import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.indicator_studio.service import StudioRuntime
from app.modules.job_queue.dispatcher import JobQueueDispatcher, JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.notifications.adapters.base import NotificationAdapter
from app.modules.notifications.models import NotificationMessage
from app.modules.research_scanner.calculation import calculate_dataset
from app.modules.research_scanner.channels import email_available
from app.modules.research_scanner.clock import delivery_available_at, enforced_cutoff
from app.modules.research_scanner.contracts import (
    DiscoveryConfiguration,
    FrameCoverage,
    FrameIndicator,
    ScheduleWrite,
)
from app.modules.research_scanner.delivery import deliver_message
from app.modules.research_scanner.digest import (
    RESEARCH_EVENTS,
    enqueue_delivery,
    finish_digest,
    queue_research_notification,
    delivery_record,
)
from app.modules.research_scanner.discovery import discover, evidence, observation_identity
from app.modules.research_scanner.models import (
    HistoricalDiscoveryObservation,
    ResearchDiscoveryRun,
    ResearchSchedule,
)
from app.modules.research_scanner.service import (
    ResearchScannerService,
    authorized_owner,
    calculation_request,
    enqueue_checkpoint,
)

TERMINAL = {"completed", "partial", "failed", "cancelled"}


async def lease(
    session: AsyncSession, job: JobQueueItem, attempt: int, owner: str | None
) -> JobQueueItem:
    return await JobQueueDispatcher(session).leased_record(job.id, attempt, owner)


async def handle_discovery(
    job: JobQueueItem, session: AsyncSession, *, settings: Settings, runtime: StudioRuntime
) -> JobQueueHandlerResult:
    async with asyncio.timeout(settings.scheduled_research_job_deadline_seconds):
        return await process_discovery(job, session, settings=settings, runtime=runtime)


async def handle_digest_delivery(
    job: JobQueueItem,
    session: AsyncSession,
    *,
    settings: Settings,
    adapters: dict[str, NotificationAdapter] | None = None,
) -> JobQueueHandlerResult:
    async with asyncio.timeout(settings.scheduled_research_job_deadline_seconds):
        return await process_digest_delivery(job, session, settings=settings, adapters=adapters)


async def process_discovery(
    job: JobQueueItem, session: AsyncSession, *, settings: Settings, runtime: StudioRuntime
) -> JobQueueHandlerResult:
    if job.workspace_id is None:
        raise AppError(422, "discovery_job_scope", "Historical research requires a workspace.")
    attempt, owner = job.attempts, job.locked_by
    await lease(session, job, attempt, owner)
    service = ResearchScannerService(
        session, settings, job.workspace_id, UUID(str(job.payload_json["userId"]))
    )
    run = await service.get_run(UUID(str(job.payload_json["runId"])), lock=True)
    if run.status in TERMINAL or run.cursor != job.payload_json.get("cursor"):
        return JobQueueHandlerResult(
            result_json={"runId": str(run.id), "status": run.status, "cursor": run.cursor}
        )
    if not await authorized_owner(session, run.workspace_id, run.user_id):
        run.status, run.completed_at = "cancelled", utc_now()
        return JobQueueHandlerResult(result_json={"runId": str(run.id), "status": "cancelled"})
    service.require_enabled()
    enforced_cutoff(utc_now(), run.timezone, run.observation_at)
    configuration = DiscoveryConfiguration.model_validate(run.configuration_json)
    run.status, run.started_at = "running", run.started_at or utc_now()
    job.locked_until = max(
        job.locked_until or utc_now(),
        utc_now()
        + timedelta(
            seconds=max(
                settings.job_queue_lock_seconds,
                settings.scheduled_research_job_deadline_seconds + 60,
                settings.scheduled_research_batch_size
                * len(configuration.timeframes)
                * (settings.native_indicator_deadline_seconds + 5)
                + 30,
            )
        ),
    )
    coverage = dict(run.coverage_json)
    coverage["skipped"] = list(coverage.get("skipped", []))
    coverage["problems"] = list(coverage.get("problems", []))
    coverage["frames"] = list(coverage.get("frames", []))
    stop = min(run.dataset_count, run.cursor + settings.scheduled_research_batch_size)
    for target in run.targets_json[run.cursor : stop]:
        coverage["examined"] += 1
        await lease(session, job, attempt, owner)
        request = calculation_request(
            run, UUID(target["source_id"]), UUID(target["symbol_id"]), configuration.timeframes[0]
        )
        try:
            async with session.begin_nested():
                results = await calculate_dataset(session, settings, runtime, request)
                for result in results:
                    frame_record = FrameCoverage(
                        dataset=result.dataset,
                        quality=result.quality,
                        indicators=tuple(
                            FrameIndicator(
                                indicator_id=item.indicator_id,
                                instance_id=item.instance_id,
                                calculation_version=item.calculation_version,
                                parameters=item.parameters,
                                status=item.status,
                                readings=item.readings,
                            )
                            for item in result.indicators
                        ),
                    )
                    coverage["frames"].append(frame_record.model_dump(mode="json"))
                    if any(item.status != "ready" for item in result.indicators):
                        coverage["problems"].append(
                            {
                                "symbol": target["symbol"],
                                "source_id": target["source_id"],
                                "timeframe": result.dataset.timeframe.value,
                                "quality": result.quality.status,
                                "unavailable_indicators": [
                                    item.indicator_id
                                    for item in result.indicators
                                    if item.status != "ready"
                                ],
                            }
                        )
                    if result.quality.status not in {"READY", "INSUFFICIENT_DATA"}:
                        coverage["skipped"].append(
                            {
                                "symbol": target["symbol"],
                                "source_id": target["source_id"],
                                "timeframe": result.dataset.timeframe.value,
                                "reason": result.quality.status,
                            }
                        )
                    for event in discover(result, configuration):
                        if (
                            coverage.get("observations", 0)
                            >= settings.scheduled_research_max_observations
                        ):
                            coverage["observation_limit_reached"] = True
                            break
                        key = observation_identity(result, event, configuration)
                        exists = await session.scalar(
                            select(HistoricalDiscoveryObservation.id).where(
                                HistoricalDiscoveryObservation.workspace_id == run.workspace_id,
                                HistoricalDiscoveryObservation.user_id == run.user_id,
                                HistoricalDiscoveryObservation.discovery_key == key,
                            )
                        )
                        if exists is not None:
                            continue
                        coverage["observations"] = coverage.get("observations", 0) + 1
                        session.add(
                            HistoricalDiscoveryObservation(
                                id=uuid4(),
                                workspace_id=run.workspace_id,
                                user_id=run.user_id,
                                run_id=run.id,
                                symbol_id=result.dataset.symbol_id,
                                source_id=result.dataset.source_id,
                                symbol=result.dataset.symbol,
                                timeframe=result.dataset.timeframe.value,
                                observation_at=run.observation_at,
                                category=event.category.value,
                                discovery_key=key,
                                explanation=event.explanation,
                                evidence_json=evidence(result, event, configuration),
                                quality=result.quality.status,
                                notes="",
                                saved=False,
                            )
                        )
                    coverage["cache_hits"] += result.numerical_cache_hits
                    coverage["calculations"] += result.dependency_calculations
                await session.flush()
        except (AppError, TimeoutError) as error:
            coverage["skipped"].append(
                {
                    "symbol": target["symbol"],
                    "source_id": target["source_id"],
                    "reason": error.code if isinstance(error, AppError) else "calculation_timeout",
                }
            )
        await lease(session, job, attempt, owner)
    coverage["markets_examined"] = len({item["symbol_id"] for item in run.targets_json[:stop]})
    run.cursor, run.coverage_json = stop, coverage
    if run.cursor < run.dataset_count:
        await enqueue_checkpoint(session, settings, run)
    else:
        await finish_digest(session, settings, run)
    await lease(session, job, attempt, owner)
    await session.flush()
    return JobQueueHandlerResult(
        result_json={"runId": str(run.id), "status": run.status, "cursor": run.cursor},
        completed_with_warnings=run.status == "partial",
    )


async def process_digest_delivery(
    job: JobQueueItem,
    session: AsyncSession,
    *,
    settings: Settings,
    adapters: dict[str, NotificationAdapter] | None = None,
) -> JobQueueHandlerResult:
    if job.payload_json.get("phase") in {"fanout", "artifact"}:
        from app.modules.research_scanner.artifacts import handle_artifact_delivery

        return await handle_artifact_delivery(job, session, settings, adapters)
    attempt, owner = job.attempts, job.locked_by
    await lease(session, job, attempt, owner)
    if job.workspace_id is None:
        raise AppError(422, "discovery_job_scope", "Digest delivery requires a workspace.")
    user_id = UUID(str(job.payload_json["userId"]))
    service = ResearchScannerService(session, settings, job.workspace_id, user_id)
    run = await service.get_run(UUID(str(job.payload_json["runId"])), lock=True)
    event_type = str(job.payload_json["eventType"])
    if event_type not in RESEARCH_EVENTS:
        raise AppError(
            422, "research_delivery_category", "Unsupported research notification category."
        )
    schedule = await session.get(ResearchSchedule, run.schedule_id)
    current = ScheduleWrite.model_validate(schedule.settings_json) if schedule else ScheduleWrite()
    preference = current.notifications
    enabled = (
        settings.scheduled_research_enabled
        and settings.research_notifications_enabled
        and preference.enabled
        and not preference.muted
        and await authorized_owner(session, run.workspace_id, run.user_id)
    )
    channel_name = str(job.payload_json.get("channel", "in_app"))
    if channel_name not in {"in_app", "email"}:
        raise AppError(422, "research_delivery_channel", "Unsupported research delivery channel.")
    if channel_name == "email":
        enabled = enabled and preference.email_opt_in and email_available(settings)
    if not enabled or run.status == "cancelled":
        return JobQueueHandlerResult(result_json={"runId": str(run.id), "delivery": "disabled"})
    if run.status not in TERMINAL:
        raise AppError(
            409, "research_digest_pending", "Persist research results before delivering the digest."
        )
    available = delivery_available_at(utc_now(), current)
    generation = int(str(job.payload_json.get("generation", 0)))
    if available > utc_now():
        if generation >= settings.scheduled_research_delivery_deferrals:
            raise AppError(
                409,
                "research_delivery_deferrals",
                "Digest exceeded its bounded quiet-hour deferrals.",
            )
        await enqueue_delivery(
            session, settings, run, event_type, generation + 1, available, channel_name
        )
        return JobQueueHandlerResult(
            result_json={
                "runId": str(run.id),
                "delivery": "quiet_hours",
                "availableAt": available.isoformat(),
            }
        )
    message = await delivery_record(session, settings, run, event_type, channel_name)
    await deliver_message(session, settings, job, message, current, run.schedule_id, adapters)
    return JobQueueHandlerResult(
        result_json={
            "runId": str(run.id),
            "notificationId": str(message.id),
            "delivery": channel_name,
        }
    )


async def reconcile_discovery_jobs(session: AsyncSession, settings: Settings) -> None:
    jobs = (
        await session.scalars(
            select(JobQueueItem)
            .where(
                JobQueueItem.job_type.in_(["research.discover", "research.digest_delivery"]),
                or_(
                    JobQueueItem.status.in_(["dead_letter", "failed", "cancelled"]),
                    and_(
                        JobQueueItem.status == "running",
                        JobQueueItem.attempts >= JobQueueItem.max_attempts,
                        JobQueueItem.locked_until <= utc_now(),
                    ),
                ),
                JobQueueItem.result_json.is_(None),
            )
            .order_by(JobQueueItem.updated_at, JobQueueItem.id)
            .with_for_update(skip_locked=True)
            .limit(settings.scheduled_research_scheduler_batch)
        )
    ).all()
    for job in jobs:
        if job.status == "running":
            await JobQueueService(session, settings).move_to_dead_letter(job.id, commit=False)
        if job.workspace_id is None:
            continue
        if job.job_type == "research.digest_delivery" and job.payload_json.get("phase") != "fanout":
            source_id = UUID(
                str(job.payload_json.get("artifactId") or job.payload_json.get("runId"))
            )
            user_id = UUID(str(job.payload_json["userId"]))
            messages = (
                await session.scalars(
                    select(NotificationMessage)
                    .where(
                        NotificationMessage.workspace_id == job.workspace_id,
                        NotificationMessage.user_id == user_id,
                        NotificationMessage.source_type == "historical_research",
                        NotificationMessage.source_id == source_id,
                        NotificationMessage.event_type
                        == str(
                            job.payload_json.get("eventType")
                            or (
                                "research_assessment_completed"
                                if job.payload_json.get("artifactType") == "assessment"
                                else "historical_experiment_completed"
                            )
                        ),
                        NotificationMessage.channel
                        == str(job.payload_json.get("channel", "in_app")),
                        NotificationMessage.status != "delivered",
                    )
                    .with_for_update()
                )
            ).all()
            for message in messages:
                message.status = "cancelled" if job.status == "cancelled" else "failed"
                message.error_message = "Research delivery stopped after cancellation or bounded retries; inspect delivery history before attempting another send."
        if job.payload_json.get("phase") in {"fanout", "artifact"}:
            job.result_json = {
                "reconciled": True,
                "artifactId": str(job.payload_json.get("artifactId")),
                "deliveryFailed": True,
            }
            continue
        service = ResearchScannerService(
            session, settings, job.workspace_id, UUID(str(job.payload_json["userId"]))
        )
        try:
            run = await service.get_run(UUID(str(job.payload_json["runId"])), lock=True)
        except AppError:
            job.result_json = {"reconciled": True, "status": "unavailable"}
            continue
        if job.job_type == "research.discover" and run.status not in TERMINAL:
            run.status = "cancelled" if job.status == "cancelled" else "failed"
            run.completed_at = utc_now()
            run.digest_json = {
                "limitations": [
                    "Research processing was interrupted or exhausted its bounded retries. Persisted checkpoints are retained; no complete digest is claimed."
                ]
            }
            if run.status == "failed":
                await queue_research_notification(session, settings, run, "research_job_failure")
        job.result_json = {
            "reconciled": True,
            "runId": str(run.id),
            "status": run.status,
            "deliveryFailed": job.job_type == "research.digest_delivery",
        }
    await session.commit()
