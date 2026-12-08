from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, uuid_primary_key


class MarketResearchSnapshot(Base):
    __tablename__ = "market_research_snapshots"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_research_snapshot_workspace"),
        Index(
            "ix_research_snapshots_scope_time",
            "workspace_id",
            "symbol_id",
            "source_id",
            "observation_at",
        ),
        Index("ix_research_snapshots_analysis", "analysis_run_id"),
    )

    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    symbol_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("symbols.id", ondelete="RESTRICT")
    )
    source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="RESTRICT")
    )
    analysis_run_id: Mapped[UUID | None] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE")
    )
    observation_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(64), nullable=False)
    configuration_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    identity_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    snapshot_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at = created_at_column()


class MarketResearchOutcome(Base):
    __tablename__ = "market_research_outcomes"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_research_outcome_workspace"),
        ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "snapshot_id",
            "horizon_candles",
            "evaluation_version",
            name="uq_research_outcome_horizon",
        ),
        CheckConstraint("horizon_candles between 1 and 500", name="research_outcome_horizon"),
        Index("ix_research_outcomes_workspace_snapshot", "workspace_id", "snapshot_id"),
    )

    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    snapshot_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True), nullable=False)
    horizon_candles: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evaluation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    result_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at = created_at_column()
