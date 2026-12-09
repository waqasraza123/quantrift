from typing import Annotated
from datetime import datetime, UTC
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.configuration import ENGINE_VERSION, ResearchConfiguration
from app.modules.market_research.outcomes import ResearchOutcomeService
from app.modules.market_research.schemas import (
    ResearchOutcomeCreate,
    ResearchOutcomeRead,
    ResearchReplayCreate,
    ResearchSnapshotCreate,
    ResearchSnapshotRead,
)
from app.modules.market_research.service import MarketResearchService
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(
    tags=["market-research"], dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))]
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]


def workspace_access(identity: IdentityContext, workspace_id: UUID) -> None:
    if not identity.can_access_workspace(workspace_id):
        raise AppError(403, "workspace_access_denied", "Workspace access denied")


@router.get("/market-research/configuration")
async def research_configuration(request: Request, identity: Identity) -> dict[str, object]:
    return {
        "enabled": request.app.state.settings.market_research_enabled,
        "engineVersion": ENGINE_VERSION,
        "configuration": ResearchConfiguration.model_validate(
            request.app.state.settings.market_research_default_configuration_json,
        ).model_dump(mode="json", by_alias=True),
    }


@router.post(
    "/market-research/snapshots",
    response_model=ResearchSnapshotRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def create_research_snapshot(
    payload: ResearchSnapshotCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> ResearchSnapshotRead:
    workspace_access(identity, payload.workspace_id)
    service = MarketResearchService(session, request.app.state.settings)
    if "configuration" not in payload.model_fields_set:
        payload = payload.model_copy(update={"configuration": service.defaults()})
    result = await service.create(payload)
    await session.commit()
    return result


@router.get("/market-research/snapshots", response_model=list[ResearchSnapshotRead])
async def list_research_snapshots(
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    symbol_id: UUID | None = None,
    source_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
    observation_at_lte: datetime | None = None,
    native_only: bool = False,
) -> list[ResearchSnapshotRead]:
    workspace_access(identity, workspace_id)
    if observation_at_lte is not None:
        if observation_at_lte.utcoffset() is None:
            raise AppError(
                422, "research_history_cutoff", "Historical observation cutoff requires a timezone."
            )
        observation_at_lte = observation_at_lte.astimezone(UTC)
    service = MarketResearchService(session, request.app.state.settings)
    return [
        service.read(row)
        for row in await service.repository.list(
            workspace_id,
            symbol_id,
            source_id,
            limit,
            offset,
            observation_at_lte=observation_at_lte,
            native_only=native_only,
        )
    ]


@router.get("/market-research/snapshots/{snapshot_id}", response_model=ResearchSnapshotRead)
async def get_research_snapshot(
    snapshot_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> ResearchSnapshotRead:
    workspace_access(identity, workspace_id)
    service = MarketResearchService(session, request.app.state.settings)
    record = await service.repository.get(workspace_id, snapshot_id)
    if record is None:
        raise AppError(404, "research_snapshot_not_found", "Research snapshot not found")
    return service.read(record)


@router.post(
    "/analysis-runs/{analysis_run_id}/research-snapshot",
    response_model=ResearchSnapshotRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def research_for_analysis(
    analysis_run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    configuration: ResearchConfiguration | None = None,
) -> ResearchSnapshotRead:
    workspace_access(identity, workspace_id)
    result = await MarketResearchService(session, request.app.state.settings).for_analysis(
        workspace_id,
        analysis_run_id,
        configuration,
    )
    await session.commit()
    return result


@router.post(
    "/market-research/replay",
    response_model=list[ResearchSnapshotRead],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def replay_research(
    payload: ResearchReplayCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> list[ResearchSnapshotRead]:
    workspace_access(identity, payload.workspace_id)
    service = MarketResearchService(session, request.app.state.settings)
    service.require_enabled()
    if payload.end_at > utc_now():
        raise AppError(422, "future_research_timestamp", "Replay end must not be in the future")
    config = (
        payload.configuration if "configuration" in payload.model_fields_set else service.defaults()
    )
    step = timeframe_duration(config.lower_timeframe) * payload.step_candles
    results: list[ResearchSnapshotRead] = []
    timestamp = payload.observation_at
    while timestamp <= payload.end_at and len(results) < payload.max_observations:
        results.append(
            await service.create(
                ResearchSnapshotCreate(
                    workspace_id=payload.workspace_id,
                    symbol_id=payload.symbol_id,
                    source_id=payload.source_id,
                    observation_at=timestamp,
                    configuration=config,
                )
            )
        )
        timestamp += step
    await session.commit()
    return results


@router.post(
    "/market-research/snapshots/{snapshot_id}/outcomes",
    response_model=ResearchOutcomeRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def evaluate_research_outcome(
    snapshot_id: UUID,
    workspace_id: UUID,
    payload: ResearchOutcomeCreate,
    request: Request,
    session: Session,
    identity: Identity,
) -> ResearchOutcomeRead:
    workspace_access(identity, workspace_id)
    MarketResearchService(session, request.app.state.settings).require_enabled()
    result = await ResearchOutcomeService(session).evaluate(workspace_id, snapshot_id, payload)
    await session.commit()
    return result


@router.get(
    "/market-research/snapshots/{snapshot_id}/outcomes", response_model=list[ResearchOutcomeRead]
)
async def list_research_outcomes(
    snapshot_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> list[ResearchOutcomeRead]:
    workspace_access(identity, workspace_id)
    service = MarketResearchService(session, request.app.state.settings)
    if await service.repository.get(workspace_id, snapshot_id) is None:
        raise AppError(404, "research_snapshot_not_found", "Research snapshot not found")
    return [
        ResearchOutcomeService.read(row)
        for row in await service.repository.outcomes(workspace_id, snapshot_id)
    ]


@router.get(
    "/analysis-runs/{analysis_run_id}/research-snapshots", response_model=list[ResearchSnapshotRead]
)
async def saved_research_for_analysis(
    analysis_run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> list[ResearchSnapshotRead]:
    workspace_access(identity, workspace_id)
    return await MarketResearchService(session, request.app.state.settings).analysis_snapshots(
        workspace_id,
        analysis_run_id,
    )
