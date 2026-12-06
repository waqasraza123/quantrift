from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, updated_at_column, uuid_primary_key


class MarketMonitoringConfig(Base):
    __tablename__ = 'market_monitoring_configs'

    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey('workspaces.id', ondelete='CASCADE'),
        nullable=False, unique=True,
    )
    watchlist_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey('market_watchlists.id'), nullable=False,
    )
    polling_source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey('data_sources.id'), nullable=False,
    )
    live_source_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey('data_sources.id'), nullable=False,
    )
    settings_json: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    next_refresh_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(1000))
    created_at = created_at_column()
    updated_at = updated_at_column()
