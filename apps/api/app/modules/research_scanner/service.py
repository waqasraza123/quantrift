import hashlib
import json
from datetime import datetime
from urllib.parse import urlencode
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import CalculationRequest, StudioConfiguration
from app.modules.indicator_studio.service import IndicatorStudioService, StudioRuntime
from app.modules.indicator_studio.templates import template
from app.modules.job_queue.models import JobQueueJobType
from app.modules.job_queue.schemas import JobQueueJobCreate
from app.modules.job_queue.service import JobQueueService
from app.modules.memberships.models import WorkspaceMembership
from app.modules.notifications.models import NotificationMessage
from app.modules.permissions.registry import Permission, permissions_for_role
from app.modules.research_scanner.channels import authorized_email_channel, email_available
from app.modules.research_scanner.clock import enforced_cutoff, next_daily_run
from app.modules.research_scanner.contracts import (
    RESEARCH_QUEUE,
    DiscoveryConfiguration,
    InboxMessage,
    InboxRead,
    ObservationDetail,
    ObservationRead,
    RunRequest,
    ScheduleRead,
    ScheduleWrite,
)
from app.modules.research_scanner.models import (
    HistoricalDiscoveryObservation,
    ResearchDiscoveryRun,
    ResearchSchedule,
)
from app.modules.research_scanner.universe import select_universe
from app.modules.users.models import User


async def authorized_owner(session: AsyncSession, workspace_id: UUID, user_id: UUID) -> bool:
    user = await session.get(User, user_id)
    member = await session.get(WorkspaceMembership, (workspace_id, user_id))
    if user is None or (member is not None and member.removed_at is not None):
        return False
    role = member.role if member is not None else user.role
    return (
        member is not None or user.workspace_id == workspace_id
    ) and Permission.ANALYSIS_WRITE in permissions_for_role("admin" if role == "owner" else role)


def calculation_request(
    run: ResearchDiscoveryRun, source_id: UUID, symbol_id: UUID, timeframe: Timeframe | str
) -> CalculationRequest:
    config = DiscoveryConfiguration.model_validate(run.configuration_json)
    configuration = StudioConfiguration.model_validate(run.native_configuration_json)
    return CalculationRequest(
        workspace_id=run.workspace_id,
        source_id=source_id,
        symbol_id=symbol_id,
        timeframe=Timeframe(timeframe),
        observation_at=run.observation_at,
        configuration=configuration,
        candle_limit=config.history_candles,
        warmup_candles=0,
    )


class ResearchScannerService:
    def __init__(
        self, session: AsyncSession, settings: Settings, workspace_id: UUID, user_id: UUID
    ) -> None:
        self.session, self.settings, self.workspace_id, self.user_id = (
            session,
            settings,
            workspace_id,
            user_id,
        )

    def require_enabled(self) -> None:
        if (
            not self.settings.scheduled_research_enabled
            or not self.settings.native_indicator_studio_enabled
        ):
            raise AppError(
                409,
                "research_scanner_disabled",
                "Historical research discovery and Native Indicator Studio must be enabled.",
            )

    async def owner_lock(self) -> None:
        key = int.from_bytes(
            hashlib.sha256(
                f"research-scanner:{self.workspace_id}:{self.user_id}".encode()
            ).digest()[:8],
            signed=True,
        )
        await self.session.execute(text("select pg_advisory_xact_lock(:key)"), {"key": key})

    async def schedule(self, lock: bool = False) -> ResearchSchedule | None:
        query = select(ResearchSchedule).where(
            ResearchSchedule.workspace_id == self.workspace_id,
            ResearchSchedule.user_id == self.user_id,
        )
        return await self.session.scalar(
            query.with_for_update().execution_options(populate_existing=True) if lock else query
        )

    async def read_schedule(self) -> ScheduleRead:
        row = await self.schedule()
        available = True
        error_code = row.last_error_code if row else None
        try:
            settings = ScheduleWrite.model_validate(row.settings_json) if row else ScheduleWrite()
        except ValidationError:
            settings, available, error_code = (
                ScheduleWrite(),
                False,
                "unsupported_research_configuration",
            )
        if row is not None:
            settings = settings.model_copy(update={"enabled": row.enabled})
        return ScheduleRead(
            id=row.id if row else None,
            revision=row.revision if row else None,
            settings=settings,
            next_run_at=row.next_run_at if row else None,
            last_error_code=error_code,
            configuration_available=available,
            email_available=email_available(self.settings),
        )

    async def save_schedule(self, payload: ScheduleWrite) -> ResearchSchedule:
        self.require_enabled()
        if (
            payload.notifications.email_opt_in
            and payload.notifications.enabled
            and not payload.notifications.muted
        ):
            if not email_available(self.settings) or payload.notifications.email_channel_id is None:
                raise AppError(
                    409,
                    "research_email_unavailable",
                    "Research email delivery requires a configured server provider and explicit opt-in.",
                )
            await authorized_email_channel(
                self.session,
                self.workspace_id,
                self.user_id,
                payload.notifications.email_channel_id,
            )
        if (
            payload.configuration.max_datasets > self.settings.scheduled_research_max_datasets
            or payload.configuration.history_candles
            > self.settings.scheduled_research_history_limit
        ):
            raise AppError(
                422,
                "research_scanner_limits",
                "Research configuration exceeds the server resource limits.",
            )
        if (
            payload.notifications.enabled
            and not payload.notifications.muted
            and not self.settings.research_notifications_enabled
        ):
            raise AppError(
                409,
                "research_notifications_disabled",
                "Research notification delivery is disabled by the server.",
            )
        await self.owner_lock()
        row = await self.schedule(lock=True)
        if row and payload.expected_revision != row.revision:
            raise AppError(
                409,
                "research_schedule_revision",
                "Research settings changed; reload before saving.",
            )
        if row is None and payload.expected_revision is not None:
            raise AppError(409, "research_schedule_revision", "Research schedule no longer exists.")
        await select_universe(
            self.session,
            self.workspace_id,
            payload.configuration,
            enforced_cutoff(utc_now(), payload.timezone),
        )
        if row is None:
            row = ResearchSchedule(
                id=uuid4(), workspace_id=self.workspace_id, user_id=self.user_id, revision=1
            )
            self.session.add(row)
        else:
            row.revision += 1
        row.last_error_code = None
        row.enabled = payload.enabled
        row.settings_json = payload.model_copy(update={"expected_revision": None}).model_dump(
            mode="json"
        )
        row.next_run_at = next_daily_run(utc_now(), payload) if payload.enabled else None
        await self.session.flush()
        return row

    async def manual_run(self, payload: RunRequest) -> ResearchDiscoveryRun:
        self.require_enabled()
        await self.owner_lock()
        row = await self.schedule(lock=True)
        if row is None:
            raise AppError(
                409,
                "research_schedule_missing",
                "Save your research configuration before starting a run.",
            )
        if not (await self.read_schedule()).configuration_available:
            raise AppError(
                409,
                "unsupported_research_configuration",
                "Save a supported research configuration before starting a run.",
            )
        now = utc_now()
        return await self.enqueue_run(
            row, now, f"manual:{payload.idempotency_key}", payload.observation_at
        )

    async def enqueue_run(
        self,
        schedule: ResearchSchedule,
        scheduled_for: datetime,
        key: str,
        selected: datetime | None = None,
    ) -> ResearchDiscoveryRun:
        existing = await self.session.scalar(
            select(ResearchDiscoveryRun).where(
                ResearchDiscoveryRun.workspace_id == self.workspace_id,
                ResearchDiscoveryRun.user_id == self.user_id,
                ResearchDiscoveryRun.idempotency_key == key,
            )
        )
        if existing is not None:
            return existing
        active = await self.session.scalar(
            select(ResearchDiscoveryRun.id).where(
                ResearchDiscoveryRun.workspace_id == self.workspace_id,
                ResearchDiscoveryRun.user_id == self.user_id,
                ResearchDiscoveryRun.status.in_(["pending", "running"]),
            )
        )
        if active is not None:
            raise AppError(
                409,
                "research_run_active",
                "A historical discovery run is already active for this user.",
            )
        settings = ScheduleWrite.model_validate(schedule.settings_json)
        cutoff = enforced_cutoff(scheduled_for, settings.timezone, selected)
        config = settings.configuration
        if (
            config.max_datasets > self.settings.scheduled_research_max_datasets
            or config.history_candles > self.settings.scheduled_research_history_limit
        ):
            raise AppError(
                422,
                "research_scanner_limits",
                "Stored research settings exceed the current server limits.",
            )
        universe_problem = None
        try:
            targets, truncated = await select_universe(
                self.session, self.workspace_id, config, cutoff
            )
        except AppError as error:
            if error.code not in {"research_watchlist_missing", "research_watchlist_paused"}:
                raise
            targets, truncated, universe_problem = [], False, error.code
        run = ResearchDiscoveryRun(
            id=uuid4(),
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            schedule_id=schedule.id,
            idempotency_key=key,
            status="pending",
            observation_at=cutoff,
            scheduled_for=scheduled_for,
            timezone=settings.timezone,
            configuration_json=config.model_dump(mode="json"),
            native_configuration_json=template("complete_intelligence")
            .model_copy(
                update={
                    "comparison_timeframes": config.timeframes,
                    "history_candles": config.history_candles,
                    "warmup_candles": 0,
                }
            )
            .model_dump(mode="json"),
            targets_json=targets,
            coverage_json={
                "universe_problem": universe_problem,
                "truncated": truncated,
                "examined": 0,
                "skipped": [],
                "problems": [],
                "cache_hits": 0,
                "calculations": 0,
            },
            digest_json={},
            cursor=0,
            dataset_count=len(targets),
        )
        self.session.add(run)
        await self.session.flush()
        await enqueue_checkpoint(self.session, self.settings, run)
        return run

    async def get_run(self, run_id: UUID, lock: bool = False) -> ResearchDiscoveryRun:
        query = select(ResearchDiscoveryRun).where(
            ResearchDiscoveryRun.id == run_id,
            ResearchDiscoveryRun.workspace_id == self.workspace_id,
            ResearchDiscoveryRun.user_id == self.user_id,
        )
        row = await self.session.scalar(
            query.with_for_update().execution_options(populate_existing=True) if lock else query
        )
        if row is None:
            raise AppError(404, "research_run_missing", "Historical research run not found.")
        return row

    async def get_observation(
        self, observation_id: UUID, lock: bool = False
    ) -> HistoricalDiscoveryObservation:
        query = select(HistoricalDiscoveryObservation).where(
            HistoricalDiscoveryObservation.id == observation_id,
            HistoricalDiscoveryObservation.workspace_id == self.workspace_id,
            HistoricalDiscoveryObservation.user_id == self.user_id,
        )
        row = await self.session.scalar(
            query.with_for_update().execution_options(populate_existing=True) if lock else query
        )
        if row is None:
            raise AppError(404, "research_observation_missing", "Historical observation not found.")
        return row

    async def lock_observation_context(
        self, observation_id: UUID
    ) -> HistoricalDiscoveryObservation:
        candidate = await self.get_observation(observation_id)
        await self.get_run(candidate.run_id, lock=True)
        return await self.get_observation(observation_id, lock=True)

    async def detail(self, observation_id: UUID) -> ObservationDetail:
        row = await self.get_observation(observation_id)
        run = await self.get_run(row.run_id)
        payload = calculation_request(run, row.source_id, row.symbol_id, row.timeframe)
        parameters = {
            "workspaceId": str(row.workspace_id),
            "sourceId": str(row.source_id),
            "symbolId": str(row.symbol_id),
            "timeframe": row.timeframe,
            "nativeObservation": run.observation_at.isoformat(),
            "researchDiscovery": str(row.id),
        }
        if row.snapshot_id:
            parameters["researchSnapshotId"] = str(row.snapshot_id)
        return ObservationDetail(
            observation=ObservationRead.model_validate(row),
            configuration=payload.configuration,
            chart_url="/terminal?" + urlencode(parameters),
        )

    async def save_snapshot(self, observation_id: UUID, runtime: StudioRuntime) -> UUID:
        self.require_enabled()
        row = await self.lock_observation_context(observation_id)
        if row.snapshot_id:
            return row.snapshot_id
        run = await self.get_run(row.run_id)
        from app.modules.research_scanner.calculation import verify_recorded_inputs

        payload = calculation_request(run, row.source_id, row.symbol_id, row.timeframe)
        await verify_recorded_inputs(self.session, row.evidence_json, payload)
        saved = await IndicatorStudioService(self.session, self.settings, runtime).save_observation(
            payload, self.user_id
        )
        row.snapshot_id, row.saved = saved.id, True
        await self.session.flush()
        return saved.id

    async def inbox(self, limit: int, offset: int) -> InboxRead:
        scope = (
            NotificationMessage.workspace_id == self.workspace_id,
            NotificationMessage.user_id == self.user_id,
            NotificationMessage.source_type == "historical_research",
        )
        unread = await self.session.scalar(
            select(func.count())
            .select_from(NotificationMessage)
            .where(
                *scope,
                NotificationMessage.channel == "in_app",
                NotificationMessage.status == "delivered",
                NotificationMessage.read_at.is_(None),
            )
        )
        rows = (
            await self.session.scalars(
                select(NotificationMessage)
                .where(*scope)
                .order_by(NotificationMessage.created_at.desc(), NotificationMessage.id)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        return InboxRead(
            unread_count=unread or 0, messages=[InboxMessage.model_validate(row) for row in rows]
        )


async def enqueue_checkpoint(
    session: AsyncSession, settings: Settings, run: ResearchDiscoveryRun
) -> None:
    await JobQueueService(session, settings).enqueue_job(
        JobQueueJobCreate(
            workspace_id=run.workspace_id,
            queue_name=RESEARCH_QUEUE,
            job_type=JobQueueJobType.RESEARCH_DISCOVERY,
            idempotency_key=f"research-discovery:{run.id}:{run.cursor}",
            payload_json={"runId": str(run.id), "userId": str(run.user_id), "cursor": run.cursor},
            max_attempts=settings.scheduled_research_retry_limit,
        ),
        commit=False,
    )


async def schedule_due_research(session: AsyncSession, settings: Settings, now: datetime) -> int:
    if not settings.scheduled_research_enabled or not settings.native_indicator_studio_enabled:
        return 0
    rows = (
        await session.scalars(
            select(ResearchSchedule)
            .where(ResearchSchedule.enabled.is_(True), ResearchSchedule.next_run_at <= now)
            .order_by(ResearchSchedule.next_run_at, ResearchSchedule.id)
            .with_for_update(skip_locked=True)
            .limit(settings.scheduled_research_scheduler_batch)
        )
    ).all()
    for row in rows:
        scheduled_for = row.next_run_at
        if scheduled_for is None:
            continue
        if not await authorized_owner(session, row.workspace_id, row.user_id):
            row.enabled, row.next_run_at, row.last_error_code = (
                False,
                None,
                "research_owner_permission_revoked",
            )
            continue
        try:
            config = ScheduleWrite.model_validate(row.settings_json)
        except ValidationError:
            row.enabled, row.next_run_at, row.last_error_code = (
                False,
                None,
                "unsupported_research_configuration",
            )
            continue
        local_date = scheduled_for.astimezone(ZoneInfo(config.timezone)).date()
        identity_configuration = config.configuration.model_dump(mode="json")
        identity_configuration["timeframes"] = sorted(identity_configuration["timeframes"])
        identity_configuration["datasets"] = sorted(
            identity_configuration["datasets"],
            key=lambda item: (item["source_id"], item["symbol_id"]),
        )
        identity = hashlib.sha256(
            json.dumps(identity_configuration, sort_keys=True).encode()
        ).hexdigest()[:32]
        key = f"daily:{row.workspace_id}:{row.user_id}:{identity}:{local_date}:{config.timezone}"
        try:
            async with session.begin_nested():
                await ResearchScannerService(
                    session, settings, row.workspace_id, row.user_id
                ).enqueue_run(row, scheduled_for, key)
        except AppError as error:
            row.last_error_code = error.code[:80]
        else:
            row.last_error_code = None
        row.next_run_at = next_daily_run(now, config)
    await session.commit()
    return len(rows)
