from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.aggregation import ResearchOutcomeRow
from app.modules.backtest_experiments.research.models import (
    ResearchExperimentObservation,
    ResearchExperimentOutcomeReference,
)
from app.modules.market_research.models import MarketResearchOutcome


class ResearchExperimentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(
        self, workspace_id: UUID, run_id: UUID, lock: bool = False
    ) -> BacktestExperimentRun | None:
        statement = select(BacktestExperimentRun).where(
            BacktestExperimentRun.id == run_id,
            BacktestExperimentRun.workspace_id == workspace_id,
            BacktestExperimentRun.research_identity.is_not(None),
        )
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        return await self.session.scalar(statement)

    async def by_identity(self, workspace_id: UUID, identity: str) -> BacktestExperimentRun | None:
        return await self.session.scalar(
            select(BacktestExperimentRun).where(
                BacktestExperimentRun.workspace_id == workspace_id,
                BacktestExperimentRun.research_identity == identity,
            )
        )

    async def list(
        self, workspace_id: UUID, limit: int, offset: int
    ) -> list[BacktestExperimentRun]:
        return list(
            (
                await self.session.scalars(
                    select(BacktestExperimentRun)
                    .where(
                        BacktestExperimentRun.workspace_id == workspace_id,
                        BacktestExperimentRun.research_identity.is_not(None),
                    )
                    .order_by(BacktestExperimentRun.created_at.desc(), BacktestExperimentRun.id)
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        )

    async def outcome_rows(
        self, workspace_id: UUID, run_id: UUID, offset: int, limit: int
    ) -> list[ResearchOutcomeRow]:
        observation, reference, outcome = (
            ResearchExperimentObservation,
            ResearchExperimentOutcomeReference,
            MarketResearchOutcome,
        )
        rows = (
            await self.session.execute(
                select(
                    observation.id,
                    observation.snapshot_id,
                    reference.outcome_id,
                    observation.observed_at,
                    reference.outcome_end_at,
                    reference.horizon_minutes,
                    observation.features_json,
                    reference.status,
                    reference.exclusion_reason,
                    outcome.result_json["measurements"],
                    outcome.result_json["classifications"],
                    outcome.evaluation_version,
                )
                .join(
                    reference,
                    (reference.observation_id == observation.id)
                    & (reference.workspace_id == observation.workspace_id),
                )
                .outerjoin(
                    outcome,
                    (outcome.id == reference.outcome_id)
                    & (outcome.workspace_id == observation.workspace_id)
                    & (outcome.snapshot_id == observation.snapshot_id),
                )
                .where(
                    observation.workspace_id == workspace_id, observation.experiment_id == run_id
                )
                .order_by(observation.ordinal, reference.horizon_minutes)
                .limit(limit)
                .offset(offset)
            )
        ).all()
        return [
            ResearchOutcomeRow(
                observation_id=row[0],
                snapshot_id=row[1],
                outcome_id=row[2],
                observed_at=row[3],
                outcome_end_at=row[4],
                horizon_minutes=row[5],
                features=row[6],
                status=row[7],
                exclusion_reason=row[8],
                result={"measurements": row[9], "classifications": row[10]}
                if row[2] is not None
                else None,
                outcome_version=row[11],
            )
            for row in rows
        ]

    async def observations(
        self, workspace_id: UUID, run_id: UUID, offset: int, limit: int
    ) -> list[ResearchExperimentObservation]:
        return list(
            (
                await self.session.scalars(
                    select(ResearchExperimentObservation)
                    .where(
                        ResearchExperimentObservation.workspace_id == workspace_id,
                        ResearchExperimentObservation.experiment_id == run_id,
                    )
                    .order_by(ResearchExperimentObservation.ordinal)
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        )
