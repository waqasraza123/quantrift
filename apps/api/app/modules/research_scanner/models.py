from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, updated_at_column, uuid_primary_key


class ResearchSchedule(Base):
    __tablename__ = "historical_research_schedules"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_research_schedule_owner"),
        Index("ix_research_schedule_due", "enabled", "next_run_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()
    updated_at = updated_at_column()


class ResearchDiscoveryRun(Base):
    __tablename__ = "historical_discovery_runs"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "user_id", "idempotency_key", name="uq_discovery_run_owner_key"
        ),
        Index("ix_discovery_run_owner", "workspace_id", "user_id", "created_at"),
        CheckConstraint(
            "status in ('pending','running','completed','partial','failed','cancelled')",
            name="discovery_run_status",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    schedule_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True),
        ForeignKey("historical_research_schedules.id", ondelete="CASCADE"),
    )
    idempotency_key: Mapped[str] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    observation_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(80))
    configuration_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    native_configuration_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    targets_json: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    coverage_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    digest_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    dataset_count: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()
    updated_at = updated_at_column()


class HistoricalDiscoveryObservation(Base):
    __tablename__ = "historical_discovery_observations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id", "user_id", "discovery_key", name="uq_discovery_observation_identity"
        ),
        Index("ix_discovery_observation_owner_date", "workspace_id", "user_id", "observation_at"),
        Index("ix_discovery_observation_run", "run_id"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    run_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("historical_discovery_runs.id", ondelete="CASCADE")
    )
    source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="RESTRICT")
    )
    symbol_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("symbols.id", ondelete="RESTRICT")
    )
    symbol: Mapped[str] = mapped_column(String(32))
    timeframe: Mapped[str] = mapped_column(String(16))
    observation_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    category: Mapped[str] = mapped_column(String(64))
    discovery_key: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    quality: Mapped[str] = mapped_column(String(32))
    snapshot_id: Mapped[UUID | None] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("market_research_snapshots.id", ondelete="RESTRICT")
    )
    notes: Mapped[str] = mapped_column(Text, default="")
    saved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at = created_at_column()
    updated_at = updated_at_column()
