from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.backtest_experiments.research.charts import observation_charts
from app.modules.backtest_experiments.research.models import ResearchExperimentOutcomeReference
from app.modules.backtest_experiments.research.schemas import (
    RESEARCH_EXPERIMENT_VERSION,
    ResearchCaseSearch,
    ResearchExperimentCreate,
    ResearchExperimentRead,
    ResearchRetryRequest,
)
from app.modules.backtest_experiments.research.service import HistoricalResearchService
from app.modules.historical_cases.research import research_cases
from app.modules.market_research.routes import workspace_access
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(
    prefix="/backtest-experiments/research",
    tags=["historical-research"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]


def service(session: AsyncSession, request: Request) -> HistoricalResearchService:
    return HistoricalResearchService(session, request.app.state.settings)


@router.get("/configuration")
async def configuration(request: Request, identity: Identity) -> dict[str, object]:
    settings = request.app.state.settings
    return {
        "enabled": settings.historical_research_enabled and settings.market_research_enabled,
        "version": RESEARCH_EXPERIMENT_VERSION,
        "maxDays": settings.historical_research_max_days,
        "maxSymbols": settings.historical_research_max_symbols,
        "maxObservations": settings.historical_research_max_observations,
        "maxCohorts": settings.historical_research_max_cohorts,
        "batchSize": settings.historical_research_batch_size,
    }


@router.post(
    "/runs",
    response_model=ResearchExperimentRead,
    status_code=202,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def submit(
    payload: ResearchExperimentCreate, request: Request, session: Session, identity: Identity
) -> ResearchExperimentRead:
    workspace_access(identity, payload.workspace_id)
    manager = service(session, request)
    run = await manager.submit(payload)
    await session.commit()
    return manager.read(run)


@router.get("/runs", response_model=list[ResearchExperimentRead])
async def runs(
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ResearchExperimentRead]:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    return [manager.read(run) for run in await manager.repository.list(workspace_id, limit, offset)]


@router.get("/runs/{run_id}", response_model=ResearchExperimentRead)
async def run_status(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> ResearchExperimentRead:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    return manager.read(await manager.get(workspace_id, run_id))


@router.post(
    "/runs/{run_id}/cancel",
    response_model=ResearchExperimentRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def cancel(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> ResearchExperimentRead:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    run = await manager.cancel(workspace_id, run_id)
    await session.commit()
    return manager.read(run)


@router.post(
    "/runs/{run_id}/retry",
    response_model=ResearchExperimentRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def retry(
    run_id: UUID,
    workspace_id: UUID,
    payload: ResearchRetryRequest,
    request: Request,
    session: Session,
    identity: Identity,
) -> ResearchExperimentRead:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    run = await manager.retry(workspace_id, run_id, payload.reason)
    await session.commit()
    return manager.read(run)


@router.get("/runs/{run_id}/statistics")
async def statistics(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> dict[str, object]:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    result = manager.read(await manager.get(workspace_id, run_id))
    if result.results is None:
        raise AppError(
            409, "research_results_pending", "Complete research results are not available"
        )
    return result.results


@router.get("/runs/{run_id}/summary")
async def summary(
    run_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> dict[str, object]:
    result = await statistics(run_id, workspace_id, request, session, identity)
    run = await service(session, request).get(workspace_id, run_id)
    examples = await service(session, request).repository.observations(workspace_id, run_id, 0, 20)
    return {
        "readOnly": True,
        "experimentId": str(run.id),
        "datasetIdentity": run.filters_json["datasetIdentity"],
        "configuration": run.filters_json,
        "statistics": result,
        "caseReferences": [
            str(item.snapshot_id) for item in examples if item.snapshot_id is not None
        ],
        "contract": "Persisted deterministic historical evidence. Consumers may explain these results but cannot invent or modify statistics or interpret frequencies as guaranteed future probabilities.",
    }


@router.get("/runs/{run_id}/observations")
async def observations(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, object]:
    workspace_access(identity, workspace_id)
    manager = service(session, request)
    run = await manager.get(workspace_id, run_id)
    records = await manager.repository.observations(workspace_id, run_id, offset, limit)
    ids = [record.id for record in records]
    refs = (
        list(
            (
                await session.scalars(
                    select(ResearchExperimentOutcomeReference)
                    .where(
                        ResearchExperimentOutcomeReference.workspace_id == workspace_id,
                        ResearchExperimentOutcomeReference.observation_id.in_(ids),
                    )
                    .order_by(ResearchExperimentOutcomeReference.horizon_minutes)
                )
            ).all()
        )
        if ids
        else []
    )
    by_observation: dict[UUID, list[dict[str, object]]] = {}
    for ref in refs:
        by_observation.setdefault(ref.observation_id, []).append(
            {
                "horizonMinutes": ref.horizon_minutes,
                "status": ref.status,
                "reason": ref.exclusion_reason,
                "outcomeId": str(ref.outcome_id) if ref.outcome_id else None,
                "outcomeEndAt": ref.outcome_end_at.isoformat(),
            }
        )
    return {
        "experimentStatus": run.status,
        "offset": offset,
        "limit": limit,
        "nextOffset": offset + len(records) if len(records) == limit else None,
        "observations": [
            {
                "id": str(record.id),
                "ordinal": record.ordinal,
                "snapshotId": str(record.snapshot_id) if record.snapshot_id else None,
                "symbolId": str(record.symbol_id),
                "sourceId": str(record.source_id),
                "observationAt": record.observed_at.isoformat(),
                "features": record.features_json,
                "exclusionReason": record.exclusion_reason,
                "outcomes": by_observation.get(record.id, []),
            }
            for record in records
        ],
    }


@router.post("/runs/{run_id}/cases")
async def cases(
    run_id: UUID,
    workspace_id: UUID,
    payload: ResearchCaseSearch,
    request: Request,
    session: Session,
    identity: Identity,
) -> dict[str, object]:
    workspace_access(identity, workspace_id)
    run = await service(session, request).get(workspace_id, run_id)
    if run.status not in {"completed", "completed_with_warnings"}:
        raise AppError(
            409,
            "research_results_pending",
            "Historical case search requires a completed experiment",
        )
    return await research_cases(session, request.app.state.settings, workspace_id, run, payload)


@router.get("/runs/{run_id}/export")
async def export(
    run_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JSONResponse:
    result = await statistics(run_id, workspace_id, request, session, identity)
    manager = service(session, request)
    run = manager.read(await manager.get(workspace_id, run_id))
    members = await observations(run_id, workspace_id, request, session, identity, limit, offset)
    return JSONResponse(
        {
            "exportVersion": "research_export_v1",
            "experiment": run.model_dump(mode="json", by_alias=True),
            "statistics": result,
            "membershipPage": members,
        },
        headers={"Content-Disposition": f'attachment; filename="research-{run_id}-{offset}.json"'},
    )


@router.get("/runs/{run_id}/observations/{observation_id}/charts")
async def charts(
    run_id: UUID,
    observation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    horizon_minutes: Annotated[int, Query(ge=1, le=30000)],
) -> dict[str, object]:
    workspace_access(identity, workspace_id)
    return await observation_charts(
        service(session, request), workspace_id, run_id, observation_id, horizon_minutes
    )
