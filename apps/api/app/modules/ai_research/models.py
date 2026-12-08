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
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, uuid_primary_key


class ResearchAssessment(Base):
    __tablename__ = "research_assessments"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_assessment_workspace"),
        UniqueConstraint("workspace_id", "identity_key", name="uq_assessment_identity"),
        ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["reassessment_of", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status in ('queued', 'running', 'completed', 'insufficient_evidence', 'blocked', 'failed', 'cancelled')",
            name="research_assessment_status",
        ),
        Index(
            "ix_assessments_workspace_snapshot_created", "workspace_id", "snapshot_id", "created_at"
        ),
        Index("ix_assessments_status_deadline", "status", "deadline_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    snapshot_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    reassessment_of: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    billing_operation_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    job_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(32))
    stage: Mapped[str] = mapped_column(String(64))
    context_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    configuration_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    result_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()


class ResearchAssessmentRequest(Base):
    __tablename__ = "research_assessment_requests"
    __table_args__ = (
        UniqueConstraint("workspace_id", "request_id", name="uq_assessment_request"),
        ForeignKeyConstraint(
            ["assessment_id", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    request_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    request_hash: Mapped[str] = mapped_column(String(64))
    assessment_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    created_at = created_at_column()


class ResearchAssessmentCall(Base):
    __tablename__ = "research_assessment_calls"
    __table_args__ = (
        UniqueConstraint("assessment_id", "role", "revision", name="uq_assessment_role_revision"),
        ForeignKeyConstraint(
            ["assessment_id", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status in ('started', 'completed', 'failed', 'interrupted')",
            name="research_assessment_call_status",
        ),
        CheckConstraint(
            "reserved_tokens > 0 and revision >= 0", name="research_assessment_call_budget"
        ),
        Index("ix_assessment_calls_run", "assessment_id", "created_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    assessment_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    role: Mapped[str] = mapped_column(String(32))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    input_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(120))
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    output_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at = created_at_column()
