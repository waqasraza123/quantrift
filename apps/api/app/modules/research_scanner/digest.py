from collections import Counter
from datetime import datetime
from uuid import uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.time import utc_now
from app.modules.job_queue.models import JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.notifications.models import NotificationMessage
from app.modules.research_scanner.contracts import RESEARCH_QUEUE, ScheduleWrite
from app.modules.research_scanner.models import (
    HistoricalDiscoveryObservation,
    ResearchDiscoveryRun,
    ResearchSchedule,
)

RESEARCH_EVENTS = frozenset(
    {
        "daily_research_completed",
        "historical_digest_available",
        "historical_experiment_completed",
        "research_assessment_completed",
        "dataset_coverage_problem",
        "research_job_failure",
    }
)


async def finish_digest(
    session: AsyncSession, settings: Settings, run: ResearchDiscoveryRun
) -> None:
    observations = (
        await session.scalars(
            select(HistoricalDiscoveryObservation)
            .where(
                HistoricalDiscoveryObservation.run_id == run.id,
                HistoricalDiscoveryObservation.workspace_id == run.workspace_id,
                HistoricalDiscoveryObservation.user_id == run.user_id,
            )
            .order_by(
                HistoricalDiscoveryObservation.category,
                HistoricalDiscoveryObservation.symbol,
                HistoricalDiscoveryObservation.timeframe,
                HistoricalDiscoveryObservation.id,
            )
        )
    ).all()
    counts = Counter(item.category for item in observations)
    selected = {
        category: [
            {
                "id": str(item.id),
                "symbol": item.symbol,
                "timeframe": item.timeframe,
                "observation_at": item.observation_at.isoformat(),
                "explanation": item.explanation,
                "supporting_evidence": item.evidence_json["supporting_evidence"],
                "contradictory_evidence": item.evidence_json["contradictory_evidence"],
                "url": f"/terminal/research-scanner?workspaceId={run.workspace_id}&observationId={item.id}",
            }
            for item in observations
            if item.category == category
        ][: settings.scheduled_research_digest_items]
        for category in sorted(counts)
    }
    run.completed_at = utc_now()
    run.status = (
        "partial"
        if run.coverage_json.get("skipped")
        or run.coverage_json.get("problems")
        or run.coverage_json.get("truncated")
        or run.coverage_json.get("observation_limit_reached")
        or run.coverage_json.get("universe_problem")
        else "completed"
    )
    run.digest_json = {
        "observation_at": run.observation_at.isoformat(),
        "dataset_count": run.dataset_count,
        "examined": run.coverage_json.get("examined", 0),
        "observation_count": len(observations),
        "distribution": dict(counts),
        "categories": selected,
        "markets_examined": run.coverage_json.get("markets_examined", 0),
        "coverage": {key: value for key, value in run.coverage_json.items() if key != "frames"},
        "limitations": [
            "Historical observations are descriptive; no trade suitability or predictive probability is assigned.",
            "Only new observations are included; previously persisted matching observations are omitted.",
            "Unavailable or incomplete native timeframe data is reported rather than substituted.",
        ],
        "duration_seconds": (run.completed_at - run.started_at).total_seconds()
        if run.started_at
        else 0,
    }
    await session.flush()
    await queue_research_notification(session, settings, run, "daily_research_completed")
    if observations:
        await queue_research_notification(session, settings, run, "historical_digest_available")
    if run.status == "partial":
        await queue_research_notification(session, settings, run, "dataset_coverage_problem")


async def queue_research_notification(
    session: AsyncSession, settings: Settings, run: ResearchDiscoveryRun, event_type: str
) -> None:
    if not settings.research_notifications_enabled:
        return
    schedule = await session.get(ResearchSchedule, run.schedule_id)
    if schedule is None:
        return
    preferences = ScheduleWrite.model_validate(schedule.settings_json).notifications
    if not preferences.enabled or preferences.muted:
        return
    if preferences.daily_digest and event_type in {
        "historical_digest_available",
        "dataset_coverage_problem",
    }:
        return
    await enqueue_delivery(session, settings, run, event_type)
    if preferences.email_opt_in and preferences.email_channel_id is not None:
        await enqueue_delivery(session, settings, run, event_type, channel="email")


async def enqueue_delivery(
    session: AsyncSession,
    settings: Settings,
    run: ResearchDiscoveryRun,
    event_type: str,
    generation: int = 0,
    available_at: datetime | None = None,
    channel: str = "in_app",
) -> None:
    await JobQueueService(session, settings).enqueue_job(
        JobQueueJobCreate(
            workspace_id=run.workspace_id,
            queue_name=RESEARCH_QUEUE,
            job_type=JobQueueJobType.RESEARCH_DIGEST_DELIVERY,
            idempotency_key=f"research-digest:{run.id}:{event_type}:{channel}:{generation}",
            scheduled_at=available_at,
            max_attempts=settings.scheduled_research_retry_limit,
            payload_json={
                "runId": str(run.id),
                "userId": str(run.user_id),
                "eventType": event_type,
                "generation": generation,
                "channel": channel,
            },
        ),
        commit=False,
    )


def message_content(run: ResearchDiscoveryRun, event_type: str) -> tuple[str, str]:
    titles = {
        "daily_research_completed": "Daily historical research completed",
        "historical_digest_available": "Historical observation digest available",
        "dataset_coverage_problem": "Historical dataset coverage needs attention",
        "research_job_failure": "Historical research job failed",
        "historical_experiment_completed": "Historical experiment completed",
        "research_assessment_completed": "Historical research assessment completed",
    }
    digest = run.digest_json
    summary = f"Historical cutoff: {run.observation_at.isoformat()}. Examined {run.coverage_json.get('examined', 0)} of {run.dataset_count} datasets; {digest.get('observation_count', 0)} new descriptive observations. Status: {run.status}. Inspect the persisted digest for evidence, contradictions and coverage limitations."
    if event_type == "research_job_failure":
        return (
            titles[event_type],
            f"Historical research failed at cutoff {run.observation_at.isoformat()}. Completed checkpoints are retained, but a complete digest is unavailable. Inspect the owned run and delivery history.",
        )
    sections = [summary]
    for category, count in sorted(digest.get("distribution", {}).items()):
        sections.append(f"{category.replace('_', ' ')}: {count} historical observations.")
        for item in digest.get("categories", {}).get(category, [])[:2]:
            sections.append(f"{item['symbol']} ({item['timeframe']}): {item['explanation']}")
            sections.append("Supporting evidence: " + ", ".join(item["supporting_evidence"]))
            sections.append(
                "Contradictory evidence: "
                + (
                    " ".join(item["contradictory_evidence"])
                    or "None recorded; this does not establish certainty."
                )
            )
            sections.append(str(item["url"]))
    sections.extend(digest.get("limitations", []))
    if run.coverage_json.get("skipped") or run.coverage_json.get("problems"):
        sections.append(
            "Some datasets or native indicator measurements were unavailable; inspect the digest coverage records."
        )
    return titles[event_type], "\n\n".join(sections)


async def delivery_record(
    session: AsyncSession,
    settings: Settings,
    run: ResearchDiscoveryRun,
    event_type: str,
    channel: str = "in_app",
) -> NotificationMessage:
    key = f"research:{run.id}:{event_type}:{channel}"
    existing = await session.scalar(
        select(NotificationMessage).where(
            NotificationMessage.workspace_id == run.workspace_id,
            NotificationMessage.user_id == run.user_id,
            NotificationMessage.idempotency_key == key,
        )
    )
    if existing is not None:
        return existing
    title, body = message_content(run, event_type)
    message = NotificationMessage(
        id=uuid5(run.id, f"{event_type}:{channel}"),
        workspace_id=run.workspace_id,
        user_id=run.user_id,
        channel=channel,
        event_type=event_type,
        severity="info",
        status="queued",
        source_type="historical_research",
        source_id=run.id,
        title=title,
        body=body,
        payload_json={
            "run_id": str(run.id),
            "url": f"/terminal/research-scanner?workspaceId={run.workspace_id}&runId={run.id}",
            "research_cutoff": run.observation_at.isoformat(),
        },
        idempotency_key=key,
        blocked_terms_json=[],
        attempts=0,
        max_attempts=settings.scheduled_research_retry_limit,
        result_json={"history": []},
    )
    session.add(message)
    await session.flush()
    return message
