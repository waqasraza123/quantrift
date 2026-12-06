from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '202612061200_market_monitoring'
down_revision: str | Sequence[str] | None = '202611011600_starter_content'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'market_monitoring_configs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('workspace_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('workspaces.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('watchlist_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('market_watchlists.id'), nullable=False),
        sa.Column('polling_source_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('data_sources.id'), nullable=False),
        sa.Column('live_source_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('data_sources.id'), nullable=False),
        sa.Column('settings_json', postgresql.JSONB(), nullable=False),
        sa.Column('next_refresh_at', sa.DateTime(timezone=True)),
        sa.Column('provider_retry_at', sa.DateTime(timezone=True)),
        sa.Column('last_error', sa.String(1000)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column('scheduled_scan_runs', sa.Column('candle_key', sa.String(240)))
    op.create_unique_constraint('uq_scheduled_scan_runs_candle_key', 'scheduled_scan_runs', ['candle_key'])


def downgrade() -> None:
    op.drop_constraint('uq_scheduled_scan_runs_candle_key', 'scheduled_scan_runs', type_='unique')
    op.drop_column('scheduled_scan_runs', 'candle_key')
    op.drop_table('market_monitoring_configs')
