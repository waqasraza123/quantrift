from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612081200_futures_scanner"
down_revision: str | Sequence[str] | None = "202612072000_paper_lab"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "futures_scan_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("result_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_futures_scan_runs_workspace_created",
        "futures_scan_runs",
        ["workspace_id", "created_at"],
    )
    op.execute("""CREATE FUNCTION protect_futures_scan_result() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN RAISE EXCEPTION 'Futures scan results are immutable'; END $$""")
    op.execute("""CREATE TRIGGER futures_scan_result_immutable BEFORE UPDATE ON futures_scan_runs
      FOR EACH ROW EXECUTE FUNCTION protect_futures_scan_result()""")


def downgrade() -> None:
    op.drop_table("futures_scan_runs")
    op.execute("DROP FUNCTION protect_futures_scan_result()")
