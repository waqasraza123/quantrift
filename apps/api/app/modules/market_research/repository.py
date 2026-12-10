from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_research.models import MarketResearchOutcome, MarketResearchSnapshot


class MarketResearchRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, workspace_id: UUID, snapshot_id: UUID) -> MarketResearchSnapshot | None:
        return await self.session.scalar(
            select(MarketResearchSnapshot).where(
                MarketResearchSnapshot.workspace_id == workspace_id,
                MarketResearchSnapshot.id == snapshot_id,
            )
        )

    async def by_identity(
        self, workspace_id: UUID, identity_key: str
    ) -> MarketResearchSnapshot | None:
        return await self.session.scalar(
            select(MarketResearchSnapshot).where(
                MarketResearchSnapshot.workspace_id == workspace_id,
                MarketResearchSnapshot.identity_key == identity_key,
            )
        )

    async def list(
        self,
        workspace_id: UUID,
        symbol_id: UUID | None,
        source_id: UUID | None,
        limit: int,
        offset: int,
        observation_at_lte: datetime | None = None,
        native_only: bool = False,
    ) -> list[MarketResearchSnapshot]:
        query = select(MarketResearchSnapshot).where(
            MarketResearchSnapshot.workspace_id == workspace_id
        )
        if symbol_id is not None:
            query = query.where(MarketResearchSnapshot.symbol_id == symbol_id)
        if source_id is not None:
            query = query.where(MarketResearchSnapshot.source_id == source_id)
        if observation_at_lte is not None:
            query = query.where(MarketResearchSnapshot.observation_at <= observation_at_lte)
        if native_only:
            query = query.where(
                MarketResearchSnapshot.snapshot_json["nativeIndicatorEvidence"].astext.is_not(None)
            )
        return list(
            (
                await self.session.scalars(
                    query.order_by(
                        MarketResearchSnapshot.observation_at.desc(),
                        MarketResearchSnapshot.id,
                    )
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        )

    async def outcome(
        self,
        workspace_id: UUID,
        snapshot_id: UUID,
        horizon: int,
        version: str,
    ) -> MarketResearchOutcome | None:
        return await self.session.scalar(
            select(MarketResearchOutcome).where(
                MarketResearchOutcome.workspace_id == workspace_id,
                MarketResearchOutcome.snapshot_id == snapshot_id,
                MarketResearchOutcome.horizon_candles == horizon,
                MarketResearchOutcome.evaluation_version == version,
            )
        )

    async def outcomes(self, workspace_id: UUID, snapshot_id: UUID) -> list[MarketResearchOutcome]:
        return list(
            (
                await self.session.scalars(
                    select(MarketResearchOutcome)
                    .where(
                        MarketResearchOutcome.workspace_id == workspace_id,
                        MarketResearchOutcome.snapshot_id == snapshot_id,
                    )
                    .order_by(MarketResearchOutcome.horizon_candles)
                )
            ).all()
        )
