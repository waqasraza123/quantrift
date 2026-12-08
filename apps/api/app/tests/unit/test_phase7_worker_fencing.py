from datetime import timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.job_queue.dispatcher import LEASE_FENCED_JOB_TYPES, JobQueueDispatcher
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService


def leased_job() -> JobQueueItem:
    return JobQueueItem(
        id=uuid4(),
        job_type="research.replay",
        status="running",
        attempts=2,
        max_attempts=3,
        locked_by="original-worker",
        locked_until=utc_now() + timedelta(seconds=60),
        payload_json={},
    )


def dispatcher_for(job: JobQueueItem | None) -> tuple[JobQueueDispatcher, SimpleNamespace]:
    session = SimpleNamespace(
        is_active=True,
        scalar=AsyncMock(return_value=job),
        rollback=AsyncMock(),
    )
    dispatcher = JobQueueDispatcher(
        cast(AsyncSession, session),
        service=cast(JobQueueService, object()),
    )
    return dispatcher, session


def test_all_new_research_and_accounting_jobs_require_lease_fences() -> None:
    assert {"research.replay", "research.assess", "research.chat", "simulation.replay"}.issubset(
        LEASE_FENCED_JOB_TYPES
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["missing", "owner", "attempt", "expired", "no_deadline", "cancelled"]
)
async def test_dispatcher_rejects_stale_worker_results(failure: str) -> None:
    job = leased_job()
    job_id = job.id
    if failure == "owner":
        job.locked_by = "replacement-worker"
    elif failure == "attempt":
        job.attempts += 1
    elif failure == "expired":
        job.locked_until = utc_now() - timedelta(seconds=1)
    elif failure == "no_deadline":
        job.locked_until = None
    elif failure == "cancelled":
        job.status = "cancelled"
    dispatcher, session = dispatcher_for(None if failure == "missing" else job)
    with pytest.raises(AppError) as error:
        await dispatcher.leased_record(job_id, 2, "original-worker")
    assert error.value.code == "research_lease_lost"
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_dispatcher_preserves_cancelled_terminal_status_without_completing_it() -> None:
    job = leased_job()
    job.status, job.locked_by, job.locked_until = "cancelled", None, None
    dispatcher, session = dispatcher_for(job)
    result = await dispatcher.leased_record(job.id, 2, "original-worker", allow_terminal=True)
    assert result.status == "cancelled"
    session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatcher_recovers_failed_transaction_before_checking_owner() -> None:
    job = leased_job()
    dispatcher, session = dispatcher_for(job)
    session.is_active = False
    assert await dispatcher.leased_record(job.id, 2, "original-worker") is job
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_protected_failure_diagnostics_do_not_persist_raw_exception_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.job_queue.dispatcher import JobQueueHandlerResult

    job = leased_job()
    service = SimpleNamespace(
        start_job=AsyncMock(return_value=job),
        fail_job=AsyncMock(return_value=job),
        retry_job=AsyncMock(return_value=job),
    )
    dispatcher, _ = dispatcher_for(job)
    dispatcher.service = cast(JobQueueService, service)
    monkeypatch.setattr(dispatcher, "leased_record", AsyncMock(return_value=job))

    async def failing_handler(
        current: JobQueueItem, session: AsyncSession,
    ) -> JobQueueHandlerResult:
        raise RuntimeError("PRIVATE_NOTE_SENTINEL provider payload")

    dispatcher.register_handler("research.replay", failing_handler)
    await dispatcher.dispatch_leased_job(job.id, "original-worker")
    arguments = service.fail_job.await_args.args
    assert arguments[1] == "RuntimeError"
    assert "PRIVATE_NOTE_SENTINEL" not in arguments[2]
    assert "provider payload" not in arguments[2]


@pytest.mark.asyncio
async def test_successful_handler_cannot_complete_after_ownership_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.job_queue.dispatcher import JobQueueHandlerResult

    job = leased_job()
    service = SimpleNamespace(
        start_job=AsyncMock(return_value=job), complete_job=AsyncMock(),
    )
    dispatcher, _ = dispatcher_for(job)
    dispatcher.service = cast(JobQueueService, service)
    monkeypatch.setattr(
        dispatcher, "leased_record",
        AsyncMock(side_effect=AppError(409, "research_lease_lost", "Ownership changed")),
    )

    async def successful_handler(
        current: JobQueueItem, session: AsyncSession,
    ) -> JobQueueHandlerResult:
        return JobQueueHandlerResult(result_json={"status": "completed"})

    dispatcher.register_handler("research.replay", successful_handler)
    with pytest.raises(AppError):
        await dispatcher.dispatch_leased_job(job.id, "original-worker")
    service.complete_job.assert_not_awaited()
