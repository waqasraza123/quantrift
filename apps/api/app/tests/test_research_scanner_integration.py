from datetime import timedelta
from decimal import Decimal
from functools import partial
from uuid import uuid4, uuid5

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.data_sources.models import DataSource
from app.modules.indicator_studio.service import StudioRuntime
from app.modules.job_queue.dispatcher import JobQueueDispatcher
from app.modules.job_queue.models import JobQueueItem
from app.modules.job_queue.service import JobQueueService
from app.modules.notifications.repository import NotificationRepository
from app.modules.research_scanner.contracts import (
    DeliveryPreferences,
    DiscoveryConfiguration,
    RunRequest,
    ScheduleWrite,
)
from app.modules.research_scanner.jobs import handle_digest_delivery, handle_discovery
from app.modules.research_scanner.models import HistoricalDiscoveryObservation, ResearchDiscoveryRun
from app.modules.research_scanner.service import ResearchScannerService, schedule_due_research
from app.modules.symbols.models import Symbol
from app.modules.users.models import User
from app.modules.workspaces.models import Workspace
from app.tests.unit.test_market_research import OBSERVATION, candle_fixture

pytestmark = pytest.mark.integration


def scanner_settings() -> Settings:
    return Settings(
        _env_file=None,
        scheduled_research_enabled=True,
        research_notifications_enabled=True,
        native_indicator_studio_enabled=True,
        scheduled_research_batch_size=1,
        job_queue_backend="database",
    )


async def seed_spot(
    session: AsyncSession, workspace: Workspace, source: DataSource, symbol: Symbol, user: User
) -> None:
    source.config_json = {"market": "spot", "public_dataset": True}
    symbol.market_type = "crypto"
    user.role = "admin"
    for timeframe in ("4h", "1h", "5m"):
        rows = candle_fixture([100 + index for index in range(300)], timeframe)
        rows[-1].volume = Decimal(1000)
        for row in rows:
            row.id = uuid5(source.id, f"scanner:{timeframe}:{row.timestamp.isoformat()}")
            row.workspace_id, row.symbol_id, row.source_id = workspace.id, symbol.id, source.id
            session.add(row)
    await session.flush()


async def test_manual_job_deduplication_checkpoint_persistence_and_private_inbox(
    db_session: AsyncSession,
    workspace: Workspace,
    user: User,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> None:
    await seed_spot(db_session, workspace, json_data_source, eurusd_symbol, user)
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    await service.save_schedule(ScheduleWrite(notifications=DeliveryPreferences(enabled=True)))
    request = RunRequest(idempotency_key=uuid4(), observation_at=OBSERVATION)
    run = await service.manual_run(request)
    assert (await service.manual_run(request)).id == run.id
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(JobQueueItem)
            .where(JobQueueItem.job_type == "research.discover")
        )
        == 1
    )
    await db_session.commit()
    queue = JobQueueService(db_session, settings)
    claimed = await queue.claim_jobs("research_discovery", "restartable-research-worker", limit=1)
    dispatcher = JobQueueDispatcher(db_session, queue)
    dispatcher.register_handler(
        "research.discover",
        partial(handle_discovery, settings=settings, runtime=StudioRuntime(settings)),
    )
    await dispatcher.dispatch_job(claimed[0].id, "restartable-research-worker")
    reloaded = await service.get_run(run.id)
    assert reloaded.status in {"completed", "partial"}
    assert reloaded.cursor == reloaded.dataset_count == 1
    assert reloaded.digest_json["distribution"] is not None
    pending = await queue.claim_jobs("research_discovery", "independent-delivery-worker", limit=10)
    dispatcher.register_handler(
        "research.digest_delivery", partial(handle_digest_delivery, settings=settings)
    )
    for job in pending:
        await dispatcher.dispatch_job(job.id, "independent-delivery-worker")
    inbox = await service.inbox(30, 0)
    assert inbox.unread_count == 1
    assert len(inbox.messages) == 1
    assert inbox.messages[0].status == "delivered"
    assert inbox.messages[0].result_json["history"]
    assert not await NotificationRepository(db_session).list_messages(workspace.id)
    assert await NotificationRepository(db_session).get_message(inbox.messages[0].id) is None
    foreign = ResearchScannerService(db_session, settings, workspace.id, uuid4())
    assert not (await foreign.inbox(30, 0)).messages
    with pytest.raises(AppError):
        await foreign.get_run(run.id)
    rows = (
        await db_session.scalars(
            select(HistoricalDiscoveryObservation).where(
                HistoricalDiscoveryObservation.run_id == run.id
            )
        )
    ).all()
    for row in rows:
        assert row.observation_at <= run.observation_at
        assert row.evidence_json["dataset"]["market"] == "spot"
        assert row.evidence_json["calculation_version"] == "native_indicators_v1"
        assert "supporting_evidence" in row.evidence_json


async def test_scheduler_idempotency_pause_and_seven_day_cutoff(
    db_session: AsyncSession, workspace: Workspace, user: User
) -> None:
    user.role = "admin"
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    schedule = await service.save_schedule(ScheduleWrite(enabled=True))
    due = utc_now() - timedelta(minutes=1)
    schedule.next_run_at = due
    await db_session.commit()
    assert await schedule_due_research(db_session, settings, utc_now()) == 1
    assert await schedule_due_research(db_session, settings, utc_now()) == 0
    runs = (
        await db_session.scalars(
            select(ResearchDiscoveryRun).where(ResearchDiscoveryRun.schedule_id == schedule.id)
        )
    ).all()
    assert len(runs) == 1
    assert runs[0].observation_at <= due - timedelta(days=7)
    assert runs[0].dataset_count == 0
    assert runs[0].idempotency_key.endswith(":Asia/Karachi")
    schedule.enabled = False
    schedule.next_run_at = due
    await db_session.commit()
    assert await schedule_due_research(db_session, settings, utc_now()) == 0


async def test_schedule_requires_current_revision_and_enforces_resource_limits(
    db_session: AsyncSession, workspace: Workspace, user: User
) -> None:
    service = ResearchScannerService(db_session, scanner_settings(), workspace.id, user.id)
    row = await service.save_schedule(ScheduleWrite())
    with pytest.raises(AppError) as stale:
        await service.save_schedule(ScheduleWrite(expected_revision=999))
    assert stale.value.code == "research_schedule_revision"
    updated = await service.save_schedule(
        ScheduleWrite(expected_revision=row.revision, notifications=DeliveryPreferences(muted=True))
    )
    assert updated.revision == 2
    with pytest.raises(AppError):
        await service.save_schedule(
            ScheduleWrite(
                expected_revision=2, configuration=DiscoveryConfiguration(max_datasets=200)
            )
        )


async def test_restart_resumes_next_dataset_and_reports_partial_native_coverage(
    db_session: AsyncSession,
    workspace: Workspace,
    user: User,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> None:
    await seed_spot(db_session, workspace, json_data_source, eurusd_symbol, user)
    second = Symbol(
        id=uuid4(),
        symbol=f"SECOND{uuid4().hex[:8]}",
        display_name="Historical synthetic spot",
        market_type="crypto",
        price_precision=4,
        quantity_precision=4,
        is_active=True,
    )
    db_session.add(second)
    await db_session.flush()
    for row in candle_fixture([100 + index % 10 for index in range(300)]):
        row.id = uuid5(second.id, row.timestamp.isoformat())
        row.workspace_id, row.symbol_id, row.source_id = (
            workspace.id,
            second.id,
            json_data_source.id,
        )
        db_session.add(row)
    await db_session.flush()
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    await service.save_schedule(ScheduleWrite())
    run = await service.manual_run(RunRequest(idempotency_key=uuid4(), observation_at=OBSERVATION))
    await db_session.commit()
    queue = JobQueueService(db_session, settings)
    for index in range(2):
        worker = f"restarted-worker-{index}"
        claimed = await queue.claim_jobs("research_discovery", worker, limit=1)
        assert len(claimed) == 1
        dispatcher = JobQueueDispatcher(db_session, queue)
        dispatcher.register_handler(
            "research.discover",
            partial(handle_discovery, settings=settings, runtime=StudioRuntime(settings)),
        )
        await dispatcher.dispatch_job(claimed[0].id, worker)
        persisted = await service.get_run(run.id)
        assert persisted.cursor == index + 1
    assert persisted.status == "partial"
    assert persisted.coverage_json["examined"] == 2
    assert persisted.coverage_json["problems"]
    assert persisted.completed_at is not None


async def test_expired_exhausted_lease_is_reconciled_without_inventing_a_digest(
    db_session: AsyncSession, workspace: Workspace, user: User
) -> None:
    from app.modules.research_scanner.jobs import reconcile_discovery_jobs

    user.role = "admin"
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    await service.save_schedule(ScheduleWrite())
    run = await service.manual_run(RunRequest(idempotency_key=uuid4(), observation_at=OBSERVATION))
    await db_session.commit()
    queue = JobQueueService(db_session, settings)
    job = (await queue.claim_jobs("research_discovery", "lost-worker", limit=1))[0]
    job.attempts = job.max_attempts
    job.locked_until = utc_now() - timedelta(seconds=1)
    await db_session.commit()
    await reconcile_discovery_jobs(db_session, settings)
    persisted = await service.get_run(run.id)
    assert persisted.status == "failed"
    assert "observation_count" not in persisted.digest_json
    assert not (await service.inbox(30, 0)).messages


async def test_delivery_retry_does_not_repeat_research_or_duplicate_inbox_message(
    db_session: AsyncSession, workspace: Workspace, user: User
) -> None:
    from app.modules.notifications.adapters.base import (
        NotificationAdapter,
        NotificationAdapterRequest,
        NotificationAdapterResult,
    )

    class RecoveringProvider(NotificationAdapter):
        channel_type = "in_app"

        def __init__(self) -> None:
            self.calls = 0

        async def deliver(self, request: NotificationAdapterRequest) -> NotificationAdapterResult:
            self.calls += 1
            return NotificationAdapterResult(delivered=self.calls > 1, skipped=False, blocked=False)

    user.role = "admin"
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    await service.save_schedule(ScheduleWrite(notifications=DeliveryPreferences(enabled=True)))
    run = await service.manual_run(RunRequest(idempotency_key=uuid4(), observation_at=OBSERVATION))
    await db_session.commit()
    queue = JobQueueService(db_session, settings)
    dispatcher = JobQueueDispatcher(db_session, queue)
    dispatcher.register_handler(
        "research.discover",
        partial(handle_discovery, settings=settings, runtime=StudioRuntime(settings)),
    )
    first = (await queue.claim_jobs("research_discovery", "research-worker", limit=1))[0]
    await dispatcher.dispatch_job(first.id, "research-worker")
    original_digest = dict((await service.get_run(run.id)).digest_json)
    provider = RecoveringProvider()
    dispatcher.register_handler(
        "research.digest_delivery",
        partial(handle_digest_delivery, settings=settings, adapters={"in_app": provider}),
    )
    delivery = (await queue.claim_jobs("research_discovery", "delivery-worker", limit=1))[0]
    await dispatcher.dispatch_job(delivery.id, "delivery-worker")
    assert delivery.status == "retrying"
    delivery.available_at = utc_now() - timedelta(seconds=1)
    await db_session.commit()
    restarted = (
        await queue.claim_jobs("research_discovery", "restarted-delivery-worker", limit=1)
    )[0]
    await dispatcher.dispatch_job(restarted.id, "restarted-delivery-worker")
    assert provider.calls == 2
    inbox = await service.inbox(30, 0)
    assert len(inbox.messages) == 1
    assert inbox.messages[0].status == "delivered"
    assert len(inbox.messages[0].result_json["history"]) == 2
    assert (await service.get_run(run.id)).digest_json == original_digest
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(JobQueueItem)
            .where(JobQueueItem.job_type == "research.discover")
        )
        == 1
    )


async def test_copilot_scanner_evidence_keeps_owner_dataset_and_selected_cutoff(
    db_session: AsyncSession,
    workspace: Workspace,
    user: User,
    eurusd_symbol: Symbol,
    json_data_source: DataSource,
) -> None:
    from app.modules.research_scanner.copilot import ScannerEvidenceReader
    from app.modules.research_copilot.schemas import (
        ContextSelection,
        ResolvedContext,
        ToolArguments,
        ToolName,
        ToolRequest,
    )

    await seed_spot(db_session, workspace, json_data_source, eurusd_symbol, user)
    settings = scanner_settings()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    await service.save_schedule(ScheduleWrite())
    run = await service.manual_run(RunRequest(idempotency_key=uuid4(), observation_at=OBSERVATION))
    await db_session.commit()
    queue = JobQueueService(db_session, settings)
    job = (await queue.claim_jobs("research_discovery", "evidence-worker", limit=1))[0]
    dispatcher = JobQueueDispatcher(db_session, queue)
    dispatcher.register_handler(
        "research.discover",
        partial(handle_discovery, settings=settings, runtime=StudioRuntime(settings)),
    )
    await dispatcher.dispatch_job(job.id, "evidence-worker")
    observation = await db_session.scalar(
        select(HistoricalDiscoveryObservation).where(
            HistoricalDiscoveryObservation.run_id == run.id
        )
    )
    assert observation is not None
    observation.notes = "Private researcher interpretation"
    await db_session.commit()
    context = ResolvedContext(
        selection=ContextSelection(snapshot_id=uuid4(), evidence_cutoff=OBSERVATION),
        workspace_id=workspace.id,
        symbol_id=eurusd_symbol.id,
        source_id=json_data_source.id,
        symbol=eurusd_symbol.symbol,
        exchange=json_data_source.provider,
        market_type="spot",
        observation_at=OBSERVATION,
        evidence_cutoff=OBSERVATION,
        higher_timeframe="4h",
        lower_timeframe="5m",
        snapshot_engine_version="fixture",
        configuration_version="fixture",
    )
    request = ToolRequest(name=ToolName.SCANNER_OBSERVATIONS, arguments=ToolArguments())
    eligible = await ScannerEvidenceReader(db_session, settings, context, user.id).invoke(request)
    assert eligible.evidence
    assert "Private researcher interpretation" not in eligible.model_dump_json()
    assert all(item.available_at <= context.evidence_cutoff for item in eligible.evidence)
    earlier = context.model_copy(
        update={"evidence_cutoff": OBSERVATION - timedelta(microseconds=1)}
    )
    assert not (
        await ScannerEvidenceReader(db_session, settings, earlier, user.id).invoke(request)
    ).evidence
    assert not (
        await ScannerEvidenceReader(db_session, settings, context, uuid4()).invoke(request)
    ).evidence
    foreign_dataset = context.model_copy(update={"source_id": uuid4()})
    assert not (
        await ScannerEvidenceReader(db_session, settings, foreign_dataset, user.id).invoke(request)
    ).evidence


async def test_email_preferences_require_owned_approved_channel_and_verified_account(
    db_session: AsyncSession, workspace: Workspace, user: User
) -> None:
    from pydantic import SecretStr
    from app.modules.auth.models import AuthPasswordCredential
    from app.modules.notifications.models import NotificationDeliveryChannel, NotificationMessage

    settings = scanner_settings().model_copy(
        update={
            "research_email_delivery_enabled": True,
            "auth_email_provider": "resend",
            "auth_email_from_address": "research@example.test",
            "resend_api_key": SecretStr("fixture-only"),
        }
    )
    foreign_workspace = Workspace(id=uuid4(), name="Foreign research workspace")
    db_session.add(foreign_workspace)
    await db_session.flush()
    channel = NotificationDeliveryChannel(
        id=uuid4(),
        workspace_id=foreign_workspace.id,
        name="Approved research channel",
        channel_type="email",
        status="active",
        config_json={"provider": "resend", "research_digest_enabled": True},
        event_types_json=[],
        severity_filter_json={},
        quiet_hours_json={},
        metadata_json={},
    )
    credential = AuthPasswordCredential(
        workspace_id=workspace.id,
        user_id=user.id,
        email=user.email,
        password_hash="fixture-only",
        status="active",
        failed_attempts=0,
    )
    db_session.add_all([channel, credential])
    await db_session.flush()
    service = ResearchScannerService(db_session, settings, workspace.id, user.id)
    preference = ScheduleWrite(
        notifications=DeliveryPreferences(
            enabled=True, email_opt_in=True, email_channel_id=channel.id
        )
    )
    with pytest.raises(AppError) as denied:
        await service.save_schedule(preference)
    assert denied.value.code == "research_email_channel"
    channel.workspace_id = workspace.id
    await db_session.flush()
    with pytest.raises(AppError):
        await service.save_schedule(preference)
    credential.email_verified_at = utc_now()
    await db_session.flush()
    saved = await service.save_schedule(preference)
    assert saved.settings_json["notifications"]["email_opt_in"] is True
    assert saved.enabled is False
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(NotificationMessage)
            .where(NotificationMessage.workspace_id == workspace.id)
        )
        == 0
    )
