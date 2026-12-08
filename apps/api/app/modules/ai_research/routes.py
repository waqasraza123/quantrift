from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.dependencies import database_session
from app.modules.billing.usage import finish_credit
from app.modules.ai_research.models import ResearchAssessment
from app.modules.ai_research.read_context import research_summary
from app.modules.ai_research.prompts import PROMPTS
from app.modules.ai_research.schemas import (
    AssessmentRead,
    AssessmentRequest,
    HistoricalExperimentOption,
)
from app.modules.ai_research.service import (
    ResearchAssessmentService,
    agent_configuration,
    availability,
)
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.market_research.repository import MarketResearchRepository
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.market_research.routes import workspace_access
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission

router = APIRouter(
    prefix="/market-research/assessments",
    tags=["ai-research"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]


@router.get("/availability")
async def research_availability(request: Request, identity: Identity) -> dict[str, object]:
    enabled, reason = availability(request.app.state.settings)
    return {
        "available": enabled,
        "reason": reason,
        "defaultExecutionMode": "compact",
        "configuration": agent_configuration(request.app.state.settings, "compact").model_dump(
            mode="json", by_alias=True
        ),
        "roles": [
            {
                "role": role.value,
                "promptVersion": prompt.version,
                "responsibility": prompt.responsibility,
                "inputContract": prompt.input_contract,
                "outputContract": prompt.output_schema.__name__,
            }
            for role, prompt in PROMPTS.items()
        ],
        "limitations": [
            "Research approval is not a forecast or trade authorization.",
            "All new Phase 1–4 integrations remain subject to acceptance verification.",
        ],
    }


@router.post(
    "",
    response_model=AssessmentRead,
    status_code=202,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def submit_assessment(
    payload: AssessmentRequest, request: Request, session: Session, identity: Identity
) -> AssessmentRead:
    workspace_access(identity, payload.workspace_id)
    service = ResearchAssessmentService(session, request.app.state.settings)
    try:
        run = await service.submit(payload)
        await session.commit()
        session.info.pop("research_credit_reservations", None)
    except BaseException:
        reservations = session.info.pop("research_credit_reservations", set())
        await session.rollback()
        for operation_id in reservations:
            await finish_credit(session, request.app.state.settings, operation_id, success=False)
        raise
    return await service.read(run)


@router.get("", response_model=list[AssessmentRead])
async def list_assessments(
    workspace_id: UUID,
    snapshot_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[AssessmentRead]:
    workspace_access(identity, workspace_id)
    service = ResearchAssessmentService(session, request.app.state.settings)
    rows = (
        await session.scalars(
            select(ResearchAssessment)
            .where(
                ResearchAssessment.workspace_id == workspace_id,
                ResearchAssessment.snapshot_id == snapshot_id,
            )
            .order_by(ResearchAssessment.created_at.desc(), ResearchAssessment.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return [await service.read(row) for row in rows]


@router.get("/evidence-options", response_model=list[HistoricalExperimentOption])
async def historical_evidence_options(
    workspace_id: UUID, snapshot_id: UUID, session: Session, identity: Identity
) -> list[HistoricalExperimentOption]:
    workspace_access(identity, workspace_id)
    snapshot = await MarketResearchRepository(session).get(workspace_id, snapshot_id)
    if snapshot is None:
        raise AppError(
            404, "research_snapshot_not_found", "Research snapshot was not found in this workspace."
        )
    rows = (
        await session.execute(
            select(
                BacktestExperimentRun.id, BacktestExperimentRun.name, BacktestExperimentRun.status
            )
            .where(
                BacktestExperimentRun.workspace_id == workspace_id,
                BacktestExperimentRun.research_identity.is_not(None),
                BacktestExperimentRun.status.in_(["completed", "completed_with_warnings"]),
                BacktestExperimentRun.filters_json["engineVersion"].astext
                == snapshot.engine_version,
                BacktestExperimentRun.filters_json["series"].contains(
                    [{"symbolId": str(snapshot.symbol_id), "sourceId": str(snapshot.source_id)}]
                ),
            )
            .order_by(BacktestExperimentRun.created_at.desc(), BacktestExperimentRun.id)
            .limit(20)
        )
    ).all()
    return [
        HistoricalExperimentOption.model_validate(
            {"id": row.id, "name": row.name, "status": row.status}
        )
        for row in rows
    ]


@router.get("/{assessment_id}", response_model=AssessmentRead)
async def get_assessment(
    assessment_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> AssessmentRead:
    workspace_access(identity, workspace_id)
    service = ResearchAssessmentService(session, request.app.state.settings)
    run = await service.get(workspace_id, assessment_id)
    return await service.read(run)


@router.post(
    "/{assessment_id}/cancel",
    response_model=AssessmentRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def cancel_assessment(
    assessment_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> AssessmentRead:
    workspace_access(identity, workspace_id)
    service = ResearchAssessmentService(session, request.app.state.settings)
    run = await service.cancel(workspace_id, assessment_id)
    await session.commit()
    await service.settle(run)
    return await service.read(run)


@router.post(
    "/{assessment_id}/retry",
    response_model=AssessmentRead,
    dependencies=[Depends(require_permission(Permission.ANALYSIS_WRITE))],
)
async def retry_assessment(
    assessment_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> AssessmentRead:
    workspace_access(identity, workspace_id)
    service = ResearchAssessmentService(session, request.app.state.settings)
    try:
        run = await service.retry(workspace_id, assessment_id)
        await session.commit()
        session.info.pop("research_credit_reservations", None)
    except BaseException:
        reservations = session.info.pop("research_credit_reservations", set())
        await session.rollback()
        for operation_id in reservations:
            await finish_credit(session, request.app.state.settings, operation_id, success=False)
        raise
    return await service.read(run)


@router.get("/{assessment_id}/evidence/{evidence_id}")
async def evidence_lookup(
    assessment_id: UUID,
    evidence_id: str,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> dict[str, object]:
    result = await get_assessment(assessment_id, workspace_id, request, session, identity)
    record = next((item for item in result.context.evidence if item.id == evidence_id), None)
    if record is None:
        raise AppError(
            404, "research_evidence_not_found", "Evidence is not part of this assessment context."
        )
    return record.model_dump(mode="json", by_alias=True)


@router.get("/{assessment_id}/summary")
async def read_only_summary(
    assessment_id: UUID, workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> dict[str, object]:
    workspace_access(identity, workspace_id)

    result = await research_summary(
        ResearchAssessmentService(session, request.app.state.settings), workspace_id, assessment_id
    )
    return result.model_dump(mode="json", by_alias=True)
