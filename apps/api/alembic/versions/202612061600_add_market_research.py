from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612061600_market_research"
down_revision: str | Sequence[str] | None = "202612061200_market_monitoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "market_research_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "symbol_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("symbols.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "analysis_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        ),
        sa.Column("observation_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("engine_version", sa.String(64), nullable=False),
        sa.Column("configuration_hash", sa.String(64), nullable=False),
        sa.Column("identity_key", sa.String(64), nullable=False, unique=True),
        sa.Column("snapshot_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "workspace_id", name="uq_research_snapshot_workspace"),
    )
    op.create_index(
        "ix_research_snapshots_scope_time",
        "market_research_snapshots",
        ["workspace_id", "symbol_id", "source_id", "observation_at"],
    )
    op.create_index(
        "ix_research_snapshots_analysis", "market_research_snapshots", ["analysis_run_id"]
    )
    op.create_table(
        "market_research_outcomes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("horizon_candles", sa.Integer(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evaluation_version", sa.String(64), nullable=False),
        sa.Column("result_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "snapshot_id",
            "horizon_candles",
            "evaluation_version",
            name="uq_research_outcome_horizon",
        ),
        sa.CheckConstraint("horizon_candles between 1 and 500", name="research_outcome_horizon"),
    )
    op.create_index(
        "ix_research_outcomes_workspace_snapshot",
        "market_research_outcomes",
        ["workspace_id", "snapshot_id"],
    )
    op.execute(
        "create function reject_market_research_update() returns trigger language plpgsql as $$ "
        "begin raise exception 'Market research artifacts are immutable'; end; $$"
    )
    for table in ("market_research_snapshots", "market_research_outcomes"):
        op.execute(
            f"create trigger immutable_research before update on {table} "
            "for each row execute function reject_market_research_update()"
        )


def downgrade() -> None:
    op.drop_table("market_research_outcomes")
    op.drop_table("market_research_snapshots")
    op.execute("drop function reject_market_research_update()")
