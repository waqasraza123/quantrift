import asyncio
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.rate_limit import RateLimitBackendUnavailable
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.indicator_studio.contracts import (
    CalculationRequest,
    CalculationResponse,
    DrawingRead,
    DrawingWrite,
    IndicatorDefinition,
    StudioConfiguration,
    StudioAvailability,
    StudioLimits,
    PreferenceRead,
    PreferenceWrite,
    ProfileDuplicate,
    ProfileRead,
    ProfileWrite,
    TemplateRead,
)
from app.modules.indicator_studio.models import NativeIndicatorProfile
from app.modules.indicator_studio.persistence import StudioPersistence
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicator_studio.service import IndicatorStudioService
from app.modules.indicator_studio.templates import TEMPLATE_SELECTIONS, template
from app.modules.candles.timeframes import Timeframe
from app.modules.market_research.schemas import ResearchSnapshotRead
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(
    prefix="/workspaces/{workspace_id}/indicator-studio",
    tags=["indicator-studio"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]
PreferencePermission = Depends(require_permission(Permission.PREFERENCES_WRITE))


def access(
    request: Request, response: Response, identity: IdentityContext, workspace_id: UUID
) -> None:
    response.headers["Cache-Control"] = "no-store"
    if not identity.can_access_workspace(workspace_id):
        raise AppError(
            403, "native_workspace_denied", "Select this workspace before accessing its research."
        )
    if not request.app.state.settings.native_indicator_studio_enabled:
        raise AppError(
            409, "native_indicator_studio_disabled", "Native Indicator Studio is disabled."
        )


def persistence(
    request: Request,
    response: Response,
    identity: IdentityContext,
    session: AsyncSession,
    workspace_id: UUID,
) -> StudioPersistence:
    access(request, response, identity, workspace_id)
    if identity.user is None:
        raise AppError(
            401,
            "native_user_required",
            "A signed-in workspace user is required for personal chart preferences.",
        )
    return StudioPersistence(session, request.app.state.settings, workspace_id, identity.user.id)


@router.get("/availability", response_model=StudioAvailability)
async def availability(
    workspace_id: UUID, request: Request, response: Response, identity: Identity
) -> StudioAvailability:
    response.headers["Cache-Control"] = "no-store"
    if not identity.can_access_workspace(workspace_id):
        raise AppError(403, "native_workspace_denied", "Workspace access denied.")
    settings = request.app.state.settings
    return StudioAvailability(
        enabled=settings.native_indicator_studio_enabled,
        can_persist=identity.user is not None
        and identity.has_permission(Permission.PREFERENCES_WRITE),
        can_save_observation=identity.has_permission(Permission.ANALYSIS_WRITE),
        limits=StudioLimits(
            history=settings.native_indicator_history_limit,
            instances=settings.native_indicator_max_instances,
            panes=settings.native_indicator_max_panes,
            drawings=settings.native_indicator_max_drawings,
        ),
    )


@router.get("/definitions", response_model=list[IndicatorDefinition])
async def definitions(
    workspace_id: UUID, request: Request, response: Response, identity: Identity
) -> list[IndicatorDefinition]:
    access(request, response, identity, workspace_id)
    return [item.definition for item in REGISTRY.indicators.values()]


@router.get("/definitions/{indicator_id}", response_model=IndicatorDefinition)
async def definition(
    workspace_id: UUID, indicator_id: str, request: Request, response: Response, identity: Identity
) -> IndicatorDefinition:
    access(request, response, identity, workspace_id)
    return REGISTRY.get(indicator_id).definition


@router.get("/templates", response_model=list[TemplateRead])
async def templates(
    workspace_id: UUID, request: Request, response: Response, identity: Identity
) -> list[TemplateRead]:
    access(request, response, identity, workspace_id)
    return [
        TemplateRead(id=identifier, name=name, configuration=template(identifier))
        for identifier, (name, _) in TEMPLATE_SELECTIONS.items()
    ]


async def calculate_request(
    workspace_id: UUID,
    payload: CalculationRequest,
    request: Request,
    response: Response,
    session: AsyncSession,
    identity: IdentityContext,
    save: bool,
) -> CalculationResponse | ResearchSnapshotRead:
    access(request, response, identity, workspace_id)
    if payload.workspace_id != workspace_id:
        raise AppError(
            403,
            "native_workspace_denied",
            "Calculation workspace does not match the selected workspace.",
        )
    try:
        allowed = await request.app.state.rate_limiter.allow(
            f"native-indicators:{workspace_id}",
            request.app.state.settings.native_indicator_requests_per_minute,
        )
    except RateLimitBackendUnavailable as error:
        raise AppError(
            503,
            "native_limiter_unavailable",
            "Historical calculations are temporarily unavailable.",
        ) from error
    if not allowed:
        raise AppError(
            429,
            "native_indicator_rate_limit",
            "Please wait before changing more calculation parameters.",
        )
    manager = IndicatorStudioService(
        session, request.app.state.settings, request.app.state.indicator_studio
    )
    user_id = identity.user.id if identity.user else None
    try:
        task = asyncio.create_task(
            manager.save_observation(payload, user_id)
            if save
            else manager.calculate(payload, user_id)
        )
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.2)
                if not task.done() and await request.is_disconnected():
                    raise AppError(
                        499, "native_request_cancelled", "Historical chart request was cancelled."
                    )
            result = task.result()
            if save:
                await session.commit()
            return result
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    except TimeoutError as error:
        await session.rollback()
        raise AppError(
            504,
            "native_calculation_timeout",
            "Historical calculation exceeded its bounded deadline.",
        ) from error


@router.post("/calculate", response_model=CalculationResponse, response_model_by_alias=False)
async def calculate(
    workspace_id: UUID,
    payload: CalculationRequest,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> CalculationResponse:
    result = await calculate_request(
        workspace_id, payload, request, response, session, identity, False
    )
    if not isinstance(result, CalculationResponse):
        raise RuntimeError("Unexpected indicator response")
    return result


@router.post(
    "/observations",
    response_model=ResearchSnapshotRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def save_observation(
    workspace_id: UUID,
    payload: CalculationRequest,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ResearchSnapshotRead:
    result = await calculate_request(
        workspace_id, payload, request, response, session, identity, True
    )
    if not isinstance(result, ResearchSnapshotRead):
        raise RuntimeError("Unexpected historical snapshot response")
    return result


@router.get("/preferences", response_model=PreferenceRead)
async def preferences(
    workspace_id: UUID, request: Request, response: Response, session: Session, identity: Identity
) -> PreferenceRead:
    row = await persistence(request, response, identity, session, workspace_id).preference()
    return PreferenceRead(
        configuration=template()
        if row is None
        else StudioConfiguration.model_validate(row.configuration_json),
        revision=row.revision if row else None,
    )


@router.put("/preferences", response_model=PreferenceRead, dependencies=[PreferencePermission])
async def save_preferences(
    workspace_id: UUID,
    payload: PreferenceWrite,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> PreferenceRead:
    row = await persistence(request, response, identity, session, workspace_id).save_preference(
        payload.configuration, payload.expected_revision
    )
    await session.commit()
    return PreferenceRead(
        configuration=StudioConfiguration.model_validate(row.configuration_json),
        revision=row.revision,
    )


@router.get("/profiles", response_model=list[ProfileRead])
async def profiles(
    workspace_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=50)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ProfileRead]:
    return await persistence(request, response, identity, session, workspace_id).profiles(
        limit, offset
    )


@router.post("/profiles", response_model=ProfileRead, dependencies=[PreferencePermission])
@router.post("/profiles/import", response_model=ProfileRead, dependencies=[PreferencePermission])
async def create_profile(
    workspace_id: UUID,
    payload: ProfileWrite,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ProfileRead:
    row = await persistence(request, response, identity, session, workspace_id).save_profile(
        payload
    )
    await session.commit()
    return row


@router.put(
    "/profiles/{profile_id}", response_model=ProfileRead, dependencies=[PreferencePermission]
)
async def update_profile(
    workspace_id: UUID,
    profile_id: UUID,
    payload: ProfileWrite,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ProfileRead:
    row = await persistence(request, response, identity, session, workspace_id).save_profile(
        payload, profile_id
    )
    await session.commit()
    return row


async def owned_profile(manager: StudioPersistence, profile_id: UUID) -> NativeIndicatorProfile:
    row = await manager.session.scalar(
        select(NativeIndicatorProfile).where(
            NativeIndicatorProfile.id == profile_id,
            NativeIndicatorProfile.workspace_id == manager.workspace_id,
            NativeIndicatorProfile.user_id == manager.user_id,
        )
    )
    if row is None:
        raise AppError(404, "native_profile_missing", "Profile not found.")
    return row


@router.get("/profiles/{profile_id}/export", response_model=ProfileRead)
async def export_profile(
    workspace_id: UUID,
    profile_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ProfileRead:
    manager = persistence(request, response, identity, session, workspace_id)
    return manager.profile_read(await owned_profile(manager, profile_id))


@router.post(
    "/profiles/{profile_id}/duplicate",
    response_model=ProfileRead,
    dependencies=[PreferencePermission],
)
async def duplicate_profile(
    workspace_id: UUID,
    profile_id: UUID,
    payload: ProfileDuplicate,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> ProfileRead:
    manager = persistence(request, response, identity, session, workspace_id)
    original = await owned_profile(manager, profile_id)
    saved = await manager.save_profile(
        ProfileWrite(
            name=payload.name,
            configuration=StudioConfiguration.model_validate(original.configuration_json),
        )
    )
    await session.commit()
    return saved


@router.delete("/profiles/{profile_id}", dependencies=[PreferencePermission])
async def delete_profile(
    workspace_id: UUID,
    profile_id: UUID,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    revision: Annotated[int, Query(ge=1)],
) -> dict[str, bool]:
    await persistence(request, response, identity, session, workspace_id).delete_profile(
        profile_id, revision
    )
    await session.commit()
    return {"deleted": True}


@router.get("/drawings", response_model=list[DrawingRead])
async def drawings(
    workspace_id: UUID,
    symbol_id: UUID,
    source_id: UUID,
    timeframe: Timeframe,
    observation_at: datetime,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
    include_deleted: bool = False,
) -> list[DrawingRead]:
    observation = CalculationRequest.utc_observation(observation_at)
    return await persistence(request, response, identity, session, workspace_id).drawings(
        symbol_id, source_id, timeframe, observation, include_deleted
    )


@router.put(
    "/drawings/{drawing_id}", response_model=DrawingRead, dependencies=[PreferencePermission]
)
async def save_drawing(
    workspace_id: UUID,
    drawing_id: UUID,
    payload: DrawingWrite,
    request: Request,
    response: Response,
    session: Session,
    identity: Identity,
) -> DrawingRead:
    if drawing_id != payload.id:
        raise AppError(
            422, "native_drawing_identity", "Drawing identity does not match the request path."
        )
    row = await persistence(request, response, identity, session, workspace_id).save_drawing(
        payload
    )
    await session.commit()
    return row
