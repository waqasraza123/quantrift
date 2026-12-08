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


class ResearchExperimentObservation(Base):
    __tablename__ = "research_experiment_observations"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_research_observation_workspace"),
        UniqueConstraint("experiment_id", "ordinal", name="uq_research_observation_ordinal"),
        ForeignKeyConstraint(
            ["experiment_id", "workspace_id"],
            ["backtest_experiment_runs.id", "backtest_experiment_runs.workspace_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("ordinal >= 0", name="research_observation_ordinal_nonnegative"),
        Index(
            "ix_research_observations_scope_time",
            "workspace_id",
            "symbol_id",
            "source_id",
            "observed_at",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    experiment_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    symbol_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("symbols.id", ondelete="RESTRICT"), nullable=False
    )
    source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    features_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(120))
    created_at = created_at_column()


class ResearchExperimentOutcomeReference(Base):
    __tablename__ = "research_experiment_outcome_refs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["observation_id", "workspace_id"],
            [
                "research_experiment_observations.id",
                "research_experiment_observations.workspace_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["outcome_id", "workspace_id"],
            ["market_research_outcomes.id", "market_research_outcomes.workspace_id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint("observation_id", "horizon_minutes", name="uq_research_reference_horizon"),
        CheckConstraint("horizon_minutes > 0", name="research_reference_horizon_positive"),
        CheckConstraint(
            "status in ('eligible', 'insufficient_data', 'excluded')",
            name="research_reference_status",
        ),
        Index("ix_research_refs_workspace_observation", "workspace_id", "observation_id"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    observation_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True), nullable=False)
    outcome_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(120))
    created_at = created_at_column()
