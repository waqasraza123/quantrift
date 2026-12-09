import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import timedelta
from functools import partial
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.ai_research.jobs import (
    handle_research_assessment_job,
    reconcile_research_assessments,
)
from app.modules.paper_lab.jobs import handle_paper_replay, reconcile_paper_jobs
from app.modules.research_copilot.jobs import handle_copilot_job, reconcile_copilot
from app.modules.indicator_studio.service import StudioRuntime
from app.modules.research_scanner.jobs import (
    handle_discovery,
    handle_digest_delivery,
    reconcile_discovery_jobs,
)
from app.modules.research_scanner.service import schedule_due_research
from app.modules.research_scanner.retention import retain_research
from app.core.time import utc_now
from app.config import Settings
from app.modules.backtest_experiments.research.jobs import (
    handle_historical_research_job,
    reconcile_exhausted_research_jobs,
)
from app.modules.billing.jobs import handle_billing_job
from app.modules.equity_data.jobs import handle_equity_data_operation_job
from app.modules.job_queue.dispatcher import JobQueueDispatcher
from app.modules.job_queue.models import JobQueueItem, JobQueueJobType
from app.modules.job_queue.service import JobQueueService
from app.modules.runtime_supervisor.heartbeats import RuntimeWorkerHeartbeatClient
from app.modules.trade_agent.suggestions.jobs import handle_trade_suggestion_job


class JobQueueWorkerRuntime:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        queue_name: str,
        worker_id: str | None = None,
        logger: logging.Logger | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_concurrency: int = 4,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.queue_name = queue_name
        self.indicator_runtime = StudioRuntime(settings)
        self.worker_id = worker_id or f"job-queue-worker-{queue_name}-{uuid4()}"
        self.logger = logger or logging.getLogger(__name__)
        self.sleep = sleep
        queue_limit = {
            "research_discovery": settings.scheduled_research_worker_concurrency,
            "historical_research": settings.historical_research_worker_concurrency,
            "research_assessments": settings.ai_research_worker_concurrency,
            "research_copilot": settings.research_copilot_worker_concurrency,
            "paper_simulations": settings.paper_lab_worker_concurrency,
        }.get(queue_name, 50)
        self.max_concurrency = max(1, min(max_concurrency, queue_limit))
        self.stopping = asyncio.Event()
        self.heartbeat = RuntimeWorkerHeartbeatClient(
            session_factory=session_factory,
            settings=settings,
            worker_definition_key="job_queue_worker",
            worker_id=self.worker_id,
        )

    async def run_forever(self) -> None:
        self.logger.info(
            "job_queue_worker_started",
            extra={"worker_id": self.worker_id, "queue_name": self.queue_name},
        )
        await self.heartbeat.starting()
        try:
            while not self.stopping.is_set():
                claimed_count = 0
                try:
                    claimed_count = await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.logger.exception(
                        "job_queue_worker_poll_failed",
                        extra={"worker_id": self.worker_id, "queue_name": self.queue_name},
                    )
                await self.heartbeat.running(
                    {"queueName": self.queue_name, "claimedCount": claimed_count}
                )
                await self.sleep(self.next_sleep_seconds(claimed_count))
        finally:
            await self.heartbeat.stopped()
            self.logger.info(
                "job_queue_worker_stopped",
                extra={"worker_id": self.worker_id, "queue_name": self.queue_name},
            )

    async def poll_once(self) -> int:
        if self.queue_name == "research_discovery":
            async with self.session_factory() as session:
                await reconcile_discovery_jobs(session, self.settings)
                if (
                    not self.settings.scheduled_research_enabled
                    or not self.settings.native_indicator_studio_enabled
                ):
                    return 0
                await schedule_due_research(session, self.settings, utc_now())
                await retain_research(session, self.settings)
        if self.queue_name == "paper_simulations" and not self.settings.paper_lab_enabled:
            async with self.session_factory() as session:
                await reconcile_paper_jobs(session, self.settings)
            return 0
        if self.queue_name == "research_copilot" and not self.settings.research_copilot_enabled:
            async with self.session_factory() as session:
                await reconcile_copilot(session, self.settings)
            return 0
        if self.queue_name == "research_assessments" and (
            not self.settings.ai_research_enabled or not self.settings.market_research_enabled
        ):
            return 0
        if self.queue_name == "historical_research" and (
            not self.settings.historical_research_enabled
            or not self.settings.market_research_enabled
        ):
            return 0
        async with self.session_factory() as session:
            if self.queue_name == "paper_simulations":
                await reconcile_paper_jobs(session, self.settings)
            if self.queue_name == "research_copilot":
                await reconcile_copilot(session, self.settings)
            if self.queue_name == "research_assessments":
                await reconcile_research_assessments(session, self.settings)
            if self.queue_name == "historical_research":
                await reconcile_exhausted_research_jobs(session, self.settings)
            service = JobQueueService(session, settings=self.settings)
            discovery_capacity = self.max_concurrency
            if self.queue_name == "research_discovery":
                await session.execute(
                    text(
                        "select pg_advisory_xact_lock(hashtext('quantrift-research-discovery-admission'))"
                    )
                )
                active = await session.scalar(
                    select(func.count())
                    .select_from(JobQueueItem)
                    .where(
                        JobQueueItem.queue_name == self.queue_name,
                        JobQueueItem.status == "running",
                        JobQueueItem.locked_until > utc_now(),
                    )
                )
                discovery_capacity = max(
                    0, self.settings.scheduled_research_worker_concurrency - int(active or 0)
                )
                if discovery_capacity == 0:
                    await session.commit()
                    return 0
            jobs = await service.claim_jobs(
                queue_name=self.queue_name,
                worker_id=self.worker_id,
                commit=self.queue_name != "research_discovery",
                limit=(
                    min(
                        self.settings.job_queue_claim_batch_size,
                        self.max_concurrency,
                        discovery_capacity,
                    )
                    if self.queue_name
                    in {
                        "trade_suggestions",
                        "research_discovery",
                        "historical_research",
                        "research_assessments",
                        "research_copilot",
                        "paper_simulations",
                    }
                    else self.settings.job_queue_claim_batch_size
                ),
            )
            if self.queue_name == "research_discovery":
                lease_seconds = max(
                    self.settings.job_queue_lock_seconds,
                    self.settings.scheduled_research_job_deadline_seconds + 60,
                    self.settings.resend_timeout_seconds + 60,
                )
                for job in jobs:
                    job.locked_until = utc_now() + timedelta(seconds=lease_seconds)
                await session.commit()
            job_ids = [job.id for job in jobs]
        await self.dispatch_jobs(job_ids)
        return len(job_ids)

    async def dispatch_jobs(self, job_ids: list[UUID]) -> None:
        if not job_ids:
            return
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def run_one(job_id: UUID) -> None:
            async with semaphore, self.session_factory() as session:
                dispatcher = JobQueueDispatcher(session, JobQueueService(session, self.settings))
                dispatcher.register_handler(
                    JobQueueJobType.EQUITY_DATA_OPERATION.value,
                    handle_equity_data_operation_job,
                )
                dispatcher.register_handler(
                    JobQueueJobType.TRADE_AGENT_SUGGEST.value,
                    handle_trade_suggestion_job,
                )
                dispatcher.register_handler(
                    JobQueueJobType.BILLING_RECONCILE.value, handle_billing_job
                )
                dispatcher.register_handler(
                    JobQueueJobType.HISTORICAL_RESEARCH.value,
                    partial(handle_historical_research_job, settings=self.settings),
                )
                dispatcher.register_handler(
                    JobQueueJobType.RESEARCH_ASSESS.value,
                    partial(
                        handle_research_assessment_job,
                        settings=self.settings,
                        factory=self.session_factory,
                    ),
                )
                dispatcher.register_handler(
                    JobQueueJobType.RESEARCH_CHAT.value,
                    partial(
                        handle_copilot_job, settings=self.settings, factory=self.session_factory
                    ),
                )
                dispatcher.register_handler(
                    JobQueueJobType.PAPER_REPLAY.value,
                    partial(handle_paper_replay, settings=self.settings),
                )
                dispatcher.register_handler(
                    JobQueueJobType.RESEARCH_DISCOVERY.value,
                    partial(
                        handle_discovery, settings=self.settings, runtime=self.indicator_runtime
                    ),
                )
                dispatcher.register_handler(
                    JobQueueJobType.RESEARCH_DIGEST_DELIVERY.value,
                    partial(handle_digest_delivery, settings=self.settings),
                )
                await dispatcher.dispatch_job(job_id, self.worker_id)

        await asyncio.gather(*(run_one(job_id) for job_id in job_ids))

    def next_sleep_seconds(self, claimed_count: int) -> float:
        if claimed_count:
            return 0.1
        return 5.0 + random.uniform(0, 2)

    async def stop(self) -> None:
        self.stopping.set()
