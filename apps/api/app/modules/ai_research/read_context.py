from typing import Literal
from uuid import UUID

from app.core.errors import AppError
from app.modules.market_research.repository import MarketResearchRepository
from app.modules.market_research.service import MarketResearchService
from app.modules.market_research.schemas import ResearchSnapshotRead
from app.modules.ai_research.schemas import (
    AssessmentRead,
    Contract,
    EvidenceRecord,
    SpecialistFinding,
)
from app.modules.ai_research.service import ResearchAssessmentService


class ReadOnlyResearchSummary(Contract):
    contract_version: str = "research_copilot_read_v1"
    read_only: Literal[True] = True
    assessment: AssessmentRead
    experiment_ids: tuple[UUID, ...]
    limitations: tuple[str, ...]


async def research_summary(
    service: ResearchAssessmentService, workspace_id: UUID, assessment_id: UUID
) -> ReadOnlyResearchSummary:
    run = await service.get(workspace_id, assessment_id)
    assessment = await service.read(run)
    return ReadOnlyResearchSummary(
        assessment=assessment,
        experiment_ids=tuple(
            item.experiment_id
            for item in assessment.context.historical_findings
            if item.experiment_id is not None
        ),
        limitations=assessment.context.limitations,
    )


async def compare_saved_assessments(
    service: ResearchAssessmentService, workspace_id: UUID, left_id: UUID, right_id: UUID
) -> tuple[ReadOnlyResearchSummary, ReadOnlyResearchSummary]:
    return await research_summary(service, workspace_id, left_id), await research_summary(
        service, workspace_id, right_id
    )


class ResearchEvidenceReader:
    def __init__(self, service: ResearchAssessmentService, workspace_id: UUID) -> None:
        self.service, self.workspace_id = service, workspace_id

    async def snapshot(self, snapshot_id: UUID) -> ResearchSnapshotRead:
        record = await MarketResearchRepository(self.service.session).get(
            self.workspace_id, snapshot_id
        )
        if record is None:
            raise AppError(
                404,
                "research_snapshot_not_found",
                "Research snapshot was not found in this workspace.",
            )
        return MarketResearchService.read(record)

    async def assessment(self, assessment_id: UUID) -> AssessmentRead:
        record = await self.service.get(self.workspace_id, assessment_id)
        if record.status != "completed":
            raise AppError(
                409,
                "research_assessment_unreviewed",
                "A validated completed research assessment is required.",
            )
        return await self.service.read(record)

    async def specialists(self, assessment_id: UUID) -> tuple[SpecialistFinding, ...]:
        return (await self.assessment(assessment_id)).specialists

    async def evidence(self, assessment_id: UUID, evidence_id: str) -> EvidenceRecord:
        report = await self.assessment(assessment_id)
        record = next((item for item in report.context.evidence if item.id == evidence_id), None)
        if record is None:
            raise AppError(
                404, "research_evidence_not_found", "Evidence was not supplied to this assessment."
            )
        return record

    async def historical_summaries(self, assessment_id: UUID) -> tuple[EvidenceRecord, ...]:
        report = await self.assessment(assessment_id)
        return tuple(item for item in report.context.evidence if item.artifact_type == "experiment")

    async def historical_cases(self, assessment_id: UUID) -> tuple[EvidenceRecord, ...]:
        report = await self.assessment(assessment_id)
        return tuple(
            item for item in report.context.evidence if item.artifact_type == "historical_case"
        )

    async def compare(self, left_id: UUID, right_id: UUID) -> tuple[AssessmentRead, AssessmentRead]:
        return await self.assessment(left_id), await self.assessment(right_id)
