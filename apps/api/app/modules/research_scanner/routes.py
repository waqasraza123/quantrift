from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.rate_limit import RateLimitBackendUnavailable
from app.core.time import utc_now
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import CalculationResponse
from app.modules.indicator_studio.routes import calculate_request
from app.modules.notifications.models import NotificationDeliveryChannel, NotificationMessage
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.schemas import (
    ContextSelection,
    ToolArguments,
    ToolName,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.tools import ResearchToolRegistry
from app.modules.research_scanner.channels import email_available
from app.modules.research_scanner.clock import historical_cutoff
from app.modules.research_scanner.contracts import (
    Availability,
    DatasetRead,
    DiscoveryConfiguration,
    EventCategory,
    FrameCoverage,
    InboxRead,
    ObservationDetail,
    ObservationRead,
    ObservationUpdate,
    RunRead,
    RunRequest,
    ScheduleRead,
    ScheduleWrite,
)
from app.modules.research_scanner.models import HistoricalDiscoveryObservation, ResearchDiscoveryRun
from app.modules.research_scanner.service import ResearchScannerService, calculation_request
from app.modules.research_scanner.universe import select_universe

router = APIRouter(
    prefix="/workspaces/{workspace_id}/research-scanner",
    tags=["historical-research-scanner"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]
Write = Depends(require_permission(Permission.ANALYSIS_WRITE))
Preferences = Depends(require_permission(Permission.PREFERENCES_WRITE))


def manager(
    workspace_id: UUID,
    request: Request,
    response: Response,
    session: AsyncSession,
    identity: IdentityContext,
    *,
    enabled: bool = True,
) -> ResearchScannerService:
    response.headers["Cache-Control"] = "no-store"
    if not identity.can_access_workspace(workspace_id) or identity.user is None:
        raise AppError(
            403,
            "research_scanner_owner",
            "Sign in to the selected workspace to access personal research.",
        )
    service = ResearchScannerService(
        session, request.app.state.settings, workspace_id, identity.user.id
    )
    if enabled:
        service.require_enabled()
    return service


def bounded_records[T: BaseModel](rows: list[T], request: Request) -> list[T]:
    size = 2
    for row in rows:
        size += len(row.model_dump_json().encode()) + 1
        if size > request.app.state.settings.native_indicator_response_bytes:
            raise AppError(
                413,
                "research_response_limit",
                "Reduce the research page size before requesting more records.",
            )
    return rows


@router.get("/availability", response_model=Availability, response_model_by_alias=False)
async def availability(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> Availability:
    service = manager(workspace_id, request, response, session, identity, enabled=False)
    schedule = (
        await service.read_schedule() if service.settings.scheduled_research_enabled else None
    )
    return Availability(
        email_available=email_available(service.settings),
        can_write=identity.has_permission(Permission.ANALYSIS_WRITE)
        and identity.has_permission(Permission.PREFERENCES_WRITE),
        history_limit=service.settings.scheduled_research_history_limit,
        enabled=service.settings.scheduled_research_enabled
        and service.settings.native_indicator_studio_enabled,
        notifications_enabled=service.settings.research_notifications_enabled,
        earliest_excluded_at=historical_cutoff(
            utc_now(), schedule.settings.timezone if schedule else "Asia/Karachi"
        ),
        max_datasets=service.settings.scheduled_research_max_datasets,
    )


@router.get("/schedule", response_model=ScheduleRead, response_model_by_alias=False)
async def schedule(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> ScheduleRead:
    return await manager(workspace_id, request, response, session, identity).read_schedule()


@router.get("/datasets", response_model=list[DatasetRead], response_model_by_alias=False)
async def datasets(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> list[DatasetRead]:
    service = manager(workspace_id, request, response, session, identity)
    settings = await service.read_schedule()
    config = DiscoveryConfiguration(max_datasets=service.settings.scheduled_research_max_datasets)
    rows, _ = await select_universe(
        session, workspace_id, config, historical_cutoff(utc_now(), settings.settings.timezone)
    )
    return [DatasetRead.model_validate(row) for row in rows]


@router.get("/email-channels", response_model=list[dict[str, str]], response_model_by_alias=False)
async def email_channels(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> list[dict[str, str]]:
    service = manager(workspace_id, request, response, session, identity)
    if not email_available(service.settings):
        return []
    rows = (
        await session.scalars(
            select(NotificationDeliveryChannel)
            .where(
                NotificationDeliveryChannel.workspace_id == workspace_id,
                NotificationDeliveryChannel.channel_type == "email",
                NotificationDeliveryChannel.status == "active",
                NotificationDeliveryChannel.config_json["provider"].astext == "resend",
                NotificationDeliveryChannel.config_json["research_digest_enabled"]
                .as_boolean()
                .is_(True),
            )
            .order_by(NotificationDeliveryChannel.name, NotificationDeliveryChannel.id)
            .limit(50)
        )
    ).all()
    return [{"id": str(row.id), "name": row.name} for row in rows]


@router.put(
    "/schedule",
    response_model=ScheduleRead,
    dependencies=[Preferences, Write],
    response_model_by_alias=False,
)
async def save_schedule(
    workspace_id: UUID,
    payload: ScheduleWrite,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ScheduleRead:
    service = manager(workspace_id, request, response, session, identity)
    await service.save_schedule(payload)
    await session.commit()
    return await service.read_schedule()


@router.post("/runs", response_model=RunRead, dependencies=[Write], response_model_by_alias=False)
async def start_run(
    workspace_id: UUID,
    payload: RunRequest,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> RunRead:
    service = manager(workspace_id, request, response, session, identity)
    try:
        allowed = await request.app.state.rate_limiter.allow(
            f"research-scanner:{workspace_id}:{service.user_id}",
            service.settings.scheduled_research_requests_per_minute,
        )
    except RateLimitBackendUnavailable as error:
        raise AppError(
            503,
            "research_scanner_admission",
            "Historical research admission is temporarily unavailable.",
        ) from error
    if not allowed:
        raise AppError(
            429, "research_scanner_rate_limit", "Wait before requesting another historical run."
        )
    row = await service.manual_run(payload)
    await session.commit()
    return RunRead.model_validate(row)


@router.get("/runs", response_model=list[RunRead], response_model_by_alias=False)
async def runs(
    workspace_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[RunRead]:
    service = manager(workspace_id, request, response, session, identity)
    rows = (
        await session.scalars(
            select(ResearchDiscoveryRun)
            .where(
                ResearchDiscoveryRun.workspace_id == workspace_id,
                ResearchDiscoveryRun.user_id == service.user_id,
            )
            .order_by(ResearchDiscoveryRun.created_at.desc(), ResearchDiscoveryRun.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return bounded_records([RunRead.model_validate(row) for row in rows], request)


@router.get("/runs/{run_id}", response_model=RunRead, response_model_by_alias=False)
async def run(
    workspace_id: UUID,
    run_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> RunRead:
    return RunRead.model_validate(
        await manager(workspace_id, request, response, session, identity).get_run(run_id)
    )


@router.get(
    "/runs/{run_id}/datasets", response_model=list[FrameCoverage], response_model_by_alias=False
)
async def run_datasets(
    workspace_id: UUID,
    run_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
    offset: Annotated[int, Query(ge=0, le=600)] = 0,
) -> list[FrameCoverage]:
    row = await manager(workspace_id, request, response, session, identity).get_run(run_id)
    return bounded_records(
        [
            FrameCoverage.model_validate(item)
            for item in row.coverage_json.get("frames", [])[offset : offset + limit]
        ],
        request,
    )


@router.post(
    "/runs/{run_id}/cancel",
    response_model=RunRead,
    dependencies=[Write],
    response_model_by_alias=False,
)
async def cancel_run(
    workspace_id: UUID,
    run_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> RunRead:
    service = manager(workspace_id, request, response, session, identity)
    row = await service.get_run(run_id, lock=True)
    if row.status in {"pending", "running"}:
        row.status, row.completed_at = "cancelled", utc_now()
    await session.commit()
    return RunRead.model_validate(row)


@router.get("/observations", response_model=list[ObservationRead], response_model_by_alias=False)
async def observations(
    workspace_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    run_id: UUID | None = None,
    symbol: Annotated[str | None, Query(max_length=32)] = None,
    timeframe: Timeframe | None = None,
    category: EventCategory | None = None,
    availability: Annotated[str | None, Query(pattern="^(eligible|limited|unavailable)$")] = None,
    quality: Annotated[
        str | None, Query(pattern="^(READY|INSUFFICIENT_DATA|GAPPED|STALE|CONFLICTED)$")
    ] = None,
    observation_date: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None,
    saved: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ObservationRead]:
    service = manager(workspace_id, request, response, session, identity)
    query = select(HistoricalDiscoveryObservation).where(
        HistoricalDiscoveryObservation.workspace_id == workspace_id,
        HistoricalDiscoveryObservation.user_id == service.user_id,
    )
    for field, value in (
        ("run_id", run_id),
        ("timeframe", timeframe.value if timeframe else None),
        ("category", category.value if category else None),
        ("quality", quality),
        ("saved", saved),
    ):
        if value is not None:
            query = query.where(getattr(HistoricalDiscoveryObservation, field) == value)
    if availability == "eligible":
        query = query.where(HistoricalDiscoveryObservation.quality == "READY")
    elif availability == "limited":
        query = query.where(HistoricalDiscoveryObservation.quality == "INSUFFICIENT_DATA")
    elif availability == "unavailable":
        query = query.where(
            HistoricalDiscoveryObservation.quality.in_(["GAPPED", "STALE", "CONFLICTED"])
        )
    if symbol:
        query = query.where(
            HistoricalDiscoveryObservation.symbol.ilike(
                "%" + symbol.replace("%", "").replace("_", "") + "%"
            )
        )
    if observation_date:
        from datetime import UTC, date, time, timedelta

        try:
            start = datetime.combine(date.fromisoformat(observation_date), time.min, UTC)
        except ValueError as error:
            raise AppError(
                422, "research_observation_date", "Select a valid historical date."
            ) from error
        query = query.where(
            HistoricalDiscoveryObservation.observation_at >= start,
            HistoricalDiscoveryObservation.observation_at < start + timedelta(days=1),
        )
    rows = (
        await session.scalars(
            query.order_by(
                HistoricalDiscoveryObservation.observation_at.desc(),
                HistoricalDiscoveryObservation.symbol,
                HistoricalDiscoveryObservation.category,
                HistoricalDiscoveryObservation.id,
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return bounded_records([ObservationRead.model_validate(row) for row in rows], request)


@router.get(
    "/observations/{observation_id}",
    response_model=ObservationDetail,
    response_model_by_alias=False,
)
async def observation(
    workspace_id: UUID,
    observation_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ObservationDetail:
    return await manager(workspace_id, request, response, session, identity).detail(observation_id)


@router.patch(
    "/observations/{observation_id}",
    response_model=ObservationRead,
    dependencies=[Preferences],
    response_model_by_alias=False,
)
async def update_observation(
    workspace_id: UUID,
    observation_id: UUID,
    payload: ObservationUpdate,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ObservationRead:
    service = manager(workspace_id, request, response, session, identity)
    row = await service.lock_observation_context(observation_id)
    row.saved, row.notes = payload.saved, payload.notes
    await session.commit()
    return ObservationRead.model_validate(row)


@router.post(
    "/observations/{observation_id}/calculate",
    response_model=CalculationResponse,
    response_model_by_alias=False,
)
async def observation_chart(
    workspace_id: UUID,
    observation_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> CalculationResponse:
    service = manager(workspace_id, request, response, session, identity)
    row = await service.get_observation(observation_id)
    run = await service.get_run(row.run_id)
    payload = calculation_request(run, row.source_id, row.symbol_id, row.timeframe)
    payload = payload.model_copy(update={"discovery_observation_id": row.id})
    result = await calculate_request(
        workspace_id, payload, request, response, session, identity, False
    )
    if not isinstance(result, CalculationResponse):
        raise RuntimeError("Unexpected historical research chart response")
    return result


@router.post(
    "/observations/{observation_id}/snapshot",
    dependencies=[Write],
    response_model=dict[str, UUID],
    response_model_by_alias=False,
)
async def save_snapshot(
    workspace_id: UUID,
    observation_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> dict[str, UUID]:
    identifier = await manager(workspace_id, request, response, session, identity).save_snapshot(
        observation_id, request.app.state.indicator_studio
    )
    await session.commit()
    return {"snapshot_id": identifier}


@router.get(
    "/observations/{observation_id}/experiments",
    response_model=ToolResult,
    response_model_by_alias=False,
)
async def compatible_experiments(
    workspace_id: UUID,
    observation_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ToolResult:
    service = manager(workspace_id, request, response, session, identity)
    row = await service.get_observation(observation_id)
    if row.snapshot_id is None:
        return ToolResult(
            name=ToolName.EXPERIMENTS,
            status="NOT_FOUND",
            limitations=(
                "Save immutable historical context before retrieving compatible experiments.",
            ),
        )
    run = await service.get_run(row.run_id)
    context = await SnapshotContextLoader(session, service.settings, workspace_id).resolve(
        ContextSelection(snapshot_id=row.snapshot_id, evidence_cutoff=run.observation_at)
    )
    return await ResearchToolRegistry(
        session, service.settings, context, user_id=service.user_id
    ).invoke(ToolRequest(name=ToolName.EXPERIMENTS, arguments=ToolArguments(limit=10)))


@router.get("/inbox", response_model=InboxRead, response_model_by_alias=False)
async def inbox(
    workspace_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> InboxRead:
    return await manager(workspace_id, request, response, session, identity).inbox(limit, offset)


@router.get("/inbox/summary", response_model=dict[str, int], response_model_by_alias=False)
async def inbox_summary(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> dict[str, int]:
    service = manager(workspace_id, request, response, session, identity)
    count = await session.scalar(
        select(func.count())
        .select_from(NotificationMessage)
        .where(
            NotificationMessage.workspace_id == workspace_id,
            NotificationMessage.user_id == service.user_id,
            NotificationMessage.source_type == "historical_research",
            NotificationMessage.channel == "in_app",
            NotificationMessage.status == "delivered",
            NotificationMessage.read_at.is_(None),
        )
    )
    return {"unread_count": int(count or 0)}


@router.post(
    "/inbox/read-all",
    dependencies=[Preferences],
    response_model=dict[str, bool],
    response_model_by_alias=False,
)
async def read_all(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> dict[str, bool]:
    service = manager(workspace_id, request, response, session, identity)
    await session.execute(
        update(NotificationMessage)
        .where(
            NotificationMessage.workspace_id == workspace_id,
            NotificationMessage.user_id == service.user_id,
            NotificationMessage.source_type == "historical_research",
            NotificationMessage.read_at.is_(None),
            NotificationMessage.status == "delivered",
        )
        .values(read_at=utc_now())
    )
    await session.commit()
    return {"read": True}


@router.post(
    "/inbox/{message_id}/read",
    dependencies=[Preferences],
    response_model=dict[str, bool],
    response_model_by_alias=False,
)
async def read_message(
    workspace_id: UUID,
    message_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> dict[str, bool]:
    service = manager(workspace_id, request, response, session, identity)
    row = await session.scalar(
        select(NotificationMessage)
        .where(
            NotificationMessage.id == message_id,
            NotificationMessage.workspace_id == workspace_id,
            NotificationMessage.user_id == service.user_id,
            NotificationMessage.source_type == "historical_research",
        )
        .with_for_update()
    )
    if row is None:
        raise AppError(404, "research_message_missing", "Research notification not found.")
    row.read_at = row.read_at or utc_now()
    await session.commit()
    return {"read": True}
