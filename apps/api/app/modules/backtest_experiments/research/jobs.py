from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.aggregation import aggregate_research
from app.modules.backtest_experiments.research.replay import replay_observation
from app.modules.backtest_experiments.research.schemas import (
    FEATURES_VERSION,
    RESEARCH_EXPERIMENT_VERSION,
    RESEARCH_QUEUE,
    STATISTICS_VERSION,
    ResearchExperimentCreate,
)
from app.modules.backtest_experiments.research.service import (
    HistoricalResearchService,
    TERMINAL_RESEARCH_STATUSES,
    content_identity,
)
from app.modules.backtest_experiments.research.session_rules import timezone_fingerprints
from app.modules.job_queue.dispatcher import JobQueueHandlerResult
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.market_research.configuration import ENGINE_VERSION
from app.modules.market_research.engine import MarketResearchEngine
from app.modules.market_research.service import MarketResearchService


async def handle_historical_research_job(
    job: JobQueueItem, session: AsyncSession, *, settings: Settings | None = None
) -> JobQueueHandlerResult:
    settings = settings or get_settings()
    service = HistoricalResearchService(session, settings)
    service.require_enabled()
    try:
        run_id = UUID(str(job.payload_json.get("experimentId")))
    except ValueError as error:
        raise AppError(
            422, "research_job_payload", "Invalid research experiment identifier"
        ) from error
    workspace_id = job.workspace_id
    if workspace_id is None:
        raise AppError(422, "research_job_workspace", "Historical research requires a workspace")
    attempt, owner = job.attempts, job.locked_by
    locked_job = await session.scalar(
        select(JobQueueItem)
        .where(JobQueueItem.id == job.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        locked_job is None
        or locked_job.status != "running"
        or locked_job.locked_by != owner
        or locked_job.attempts != attempt
        or locked_job.locked_until is None
        or locked_job.locked_until <= utc_now()
    ):
        raise AppError(
            409, "research_job_lease_lost", "Research worker no longer owns this attempt"
        )
    locked_job.locked_until = utc_now() + timedelta(seconds=settings.job_queue_lock_seconds)
    try:
        async with session.begin_nested():
            run = await service.get(workspace_id, run_id, lock=True)
            if run.status == "cancelled":
                await JobQueueService(session, settings).cancel_job(job.id, commit=False)
            if run.status in TERMINAL_RESEARCH_STATUSES or run.status == "failed":
                return JobQueueHandlerResult(
                    result_json={"experimentId": str(run.id), "status": run.status}
                )
            state = dict(run.research_state_json or {})
            for key in ("cursor", "phase", "generation"):
                if str(job.payload_json.get(key)) != str(state.get(key, 0)):
                    return JobQueueHandlerResult(
                        result_json={
                            "experimentId": str(run.id),
                            "status": "superseded_checkpoint",
                        },
                        completed_with_warnings=True,
                    )
            manifest = run.filters_json
            if (
                manifest.get("engineVersion") != ENGINE_VERSION
                or manifest.get("statisticsVersion") != STATISTICS_VERSION
                or manifest.get("featureVersion") != FEATURES_VERSION
                or run.experiment_version != RESEARCH_EXPERIMENT_VERSION
            ):
                raise AppError(
                    409,
                    "unsupported_research_version",
                    "Recorded research engine versions are unavailable; no implicit upgrade is permitted",
                )
            request = ResearchExperimentCreate.model_validate(manifest["request"])
            if manifest.get("timezoneRuleFingerprints") != timezone_fingerprints(
                tuple(item.timezone for item in request.sessions)
            ):
                raise AppError(
                    409,
                    "unsupported_timezone_rules",
                    "Recorded session timezone rules differ from this worker",
                )
            if request.workspace_id != workspace_id:
                raise AppError(
                    403, "research_job_workspace", "Dataset workspace does not match job"
                )
            run.status = "running"
            run.error_message = None
            state["startedAt"] = state.get("startedAt") or utc_now().isoformat()
            if state["phase"] == "replay":
                metadata = manifest.get("series")
                execution = manifest.get("execution")
                if (
                    not isinstance(metadata, list)
                    or not all(isinstance(item, dict) for item in metadata)
                    or not isinstance(execution, dict)
                ):
                    raise ValueError("Dataset manifest is incomplete")
                cursor = int(str(state["cursor"]))
                stop = min(
                    request.total_observations,
                    cursor
                    + min(
                        settings.historical_research_batch_size, int(str(execution["batchSize"]))
                    ),
                )
                market_service = MarketResearchService(
                    session, settings, engine=MarketResearchEngine(frame_cache={})
                )
                for ordinal in range(cursor, stop):
                    observation, references, fingerprint = await replay_observation(
                        service, request, metadata, ordinal, run.id, market_service
                    )
                    state["processedObservations"] = ordinal + 1
                    state["qualityExcluded"] = int(str(state["qualityExcluded"])) + int(
                        observation.exclusion_reason is not None
                    )
                    state["eligibleOutcomes"] = int(str(state["eligibleOutcomes"])) + sum(
                        ref.status == "eligible" for ref in references
                    )
                    state["missingOutcomes"] = int(str(state["missingOutcomes"])) + sum(
                        ref.status == "insufficient_data" for ref in references
                    )
                    state["partitionExcludedOutcomes"] = int(
                        str(state["partitionExcludedOutcomes"])
                    ) + sum(
                        ref.exclusion_reason == "outcome_crosses_partition" for ref in references
                    )
                    state["datasetFingerprint"] = content_identity(
                        [state["datasetFingerprint"], fingerprint]
                    )
                state["cursor"] = stop
                state["phase"] = "statistics" if stop == request.total_observations else "replay"
                run.research_state_json = state
                run.summary = f"Processed {stop} of {request.total_observations} historical observations; statistics are pending."
                await service.enqueue_checkpoint(run)
            elif state["phase"] == "statistics":
                await finish_statistics(service, run, request, state)
            else:
                raise ValueError("Unknown research checkpoint phase")
            if locked_job.locked_until is None or locked_job.locked_until <= utc_now():
                raise AppError(
                    409, "research_job_lease_lost", "Replay lease expired during this batch"
                )
            await session.flush()
            return JobQueueHandlerResult(
                result_json={
                    "experimentId": str(run.id),
                    "status": run.status,
                    "cursor": state["cursor"],
                },
                completed_with_warnings=run.status == "completed_with_warnings",
            )
    except Exception as error:
        if isinstance(error, AppError) and error.code == "research_job_lease_lost":
            raise
        terminal = attempt >= job.max_attempts or isinstance(error, (ValueError, AppError))
        if terminal:
            failed = await service.get(workspace_id, run_id, lock=True)
            if failed.status not in TERMINAL_RESEARCH_STATUSES:
                failed.status = "failed"
                failed.error_message = str(error)[:2000]
                failed.summary = "Historical research failed; no partial statistics are published."
                failed.research_state_json = {
                    **(failed.research_state_json or {}),
                    "completedAt": utc_now().isoformat(),
                }
                await session.flush()
            if isinstance(error, (ValueError, AppError)):
                locked_job.error_code = (
                    error.code if isinstance(error, AppError) else type(error).__name__
                )
                locked_job.error_message = str(error)[:2000]
                locked_job.result_json = {"experimentId": str(run_id), "status": "failed"}
                await JobQueueService(session, settings).move_to_dead_letter(job.id, commit=False)
                return JobQueueHandlerResult(
                    result_json={"experimentId": str(run_id), "status": "failed"},
                    completed_with_warnings=True,
                )
        if not terminal:
            pending = await service.get(workspace_id, run_id, lock=True)
            if pending.status not in TERMINAL_RESEARCH_STATUSES:
                pending.error_message = (
                    f"Retry pending after {type(error).__name__}: {str(error)[:1500]}"
                )
                await session.flush()
        raise


async def finish_statistics(
    service: HistoricalResearchService,
    run: BacktestExperimentRun,
    request: ResearchExperimentCreate,
    state: dict[str, object],
) -> None:
    rows = []
    total = request.total_observations * len(request.horizons_minutes)
    for offset in range(0, total, 500):
        rows.extend(
            await service.repository.outcome_rows(
                run.workspace_id, run.id, offset, min(500, total - offset)
            )
        )
    if len(rows) != total:
        raise ValueError("Dataset reference count is incomplete; statistics cannot be published")
    execution = run.filters_json.get("execution")
    if not isinstance(execution, dict):
        raise ValueError("Execution configuration is missing")
    results = aggregate_research(rows, request, int(str(execution["maxCohorts"])))
    results["datasetFingerprint"] = state["datasetFingerprint"]
    results["datasetIdentity"] = run.filters_json["datasetIdentity"]
    results["outcomeDefinition"] = request.outcome_definition.model_dump(mode="json", by_alias=True)
    cohorts = results["cohorts"]
    if not isinstance(cohorts, list):
        raise ValueError("Cohort results are invalid")
    warning = (
        not cohorts
        or any(
            int(str(state[name])) > 0
            for name in ("qualityExcluded", "missingOutcomes", "partitionExcludedOutcomes")
        )
        or any(
            isinstance(item, dict) and item.get("evidenceStatus") == "INSUFFICIENT_EVIDENCE"
            for item in cohorts
        )
    )
    run.status = "completed_with_warnings" if warning else "completed"
    run.cohort_count = len(cohorts)
    run.outcome_count = int(str(state["eligibleOutcomes"]))
    run.summary = f"Completed historical research over {request.total_observations} observations and {len(cohorts)} cohorts. Frequencies are historical descriptions."
    run.error_message = None
    run.research_state_json = {
        **state,
        "phase": "completed",
        "completedAt": utc_now().isoformat(),
        "results": results,
    }

    from app.modules.research_scanner.artifacts import enqueue_completion

    await enqueue_completion(
        service.session, service.settings, run.workspace_id, "experiment", run.id
    )


async def reconcile_exhausted_research_jobs(session: AsyncSession, settings: Settings) -> None:
    jobs = list(
        (
            await session.scalars(
                select(JobQueueItem)
                .where(
                    JobQueueItem.queue_name == RESEARCH_QUEUE,
                    JobQueueItem.job_type == "research.replay",
                    JobQueueItem.status == "running",
                    JobQueueItem.locked_until <= utc_now(),
                    JobQueueItem.attempts >= JobQueueItem.max_attempts,
                )
                .order_by(JobQueueItem.locked_until)
                .limit(settings.historical_research_batch_size)
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    service = HistoricalResearchService(session, settings)
    for job in jobs:
        try:
            run_id = UUID(str(job.payload_json.get("experimentId")))
        except ValueError:
            await JobQueueService(session, settings).move_to_dead_letter(job.id, commit=False)
            continue
        run = (
            await service.repository.get(job.workspace_id, run_id, lock=True)
            if job.workspace_id
            else None
        )
        if run is not None and run.status not in TERMINAL_RESEARCH_STATUSES:
            state = dict(run.research_state_json or {})
            if str(state.get("jobId")) == str(job.id):
                run.status, run.error_message = (
                    "failed",
                    "Worker lease expired after the final allowed attempt",
                )
                run.research_state_json = {**state, "completedAt": utc_now().isoformat()}
        await JobQueueService(session, settings).move_to_dead_letter(job.id, commit=False)
    if jobs:
        await session.commit()
