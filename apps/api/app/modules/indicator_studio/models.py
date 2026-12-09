from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, updated_at_column, uuid_primary_key


class NativeIndicatorProfile(Base):
    __tablename__ = "native_indicator_profiles"
    __table_args__ = (
        Index("ix_native_profiles_owner", "workspace_id", "user_id", "updated_at"),
        CheckConstraint("revision > 0", name="native_profile_revision"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    configuration_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at = created_at_column()
    updated_at = updated_at_column()


class NativeChartDrawing(Base):
    __tablename__ = "native_chart_drawings"
    __table_args__ = (
        Index(
            "ix_native_drawings_context",
            "workspace_id",
            "user_id",
            "symbol_id",
            "source_id",
            "timeframe",
            "observation_at",
        ),
        CheckConstraint("revision > 0", name="native_drawing_revision"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    symbol_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("symbols.id", ondelete="CASCADE")
    )
    source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="CASCADE")
    )
    timeframe: Mapped[str] = mapped_column(String(8))
    observation_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    drawing_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at = created_at_column()
    updated_at = updated_at_column()


class NativeStudioPreference(Base):
    __tablename__ = "native_studio_preferences"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_native_studio_preference_owner"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    configuration_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at = updated_at_column()
