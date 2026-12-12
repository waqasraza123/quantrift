from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612101230_data_quality"
down_revision: str | Sequence[str] | None = "202612101200_market_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "data_quality_runs"
STATUS_CONSTRAINT = "ck_data_quality_runs_status_allowed"
LABEL_CONSTRAINT = "ck_data_quality_runs_quality_label_allowed"
LEGACY_STATUSES = "'completed', 'completed_with_warnings', 'failed'"
LEGACY_LABELS = "'strong', 'acceptable', 'degraded', 'poor', 'insufficient'"
LEGACY_SUMMARY = "jsonb_build_object('legacySummary', summary) || metadata_json"


def replace_check(name: str, expression: str) -> None:
    op.drop_constraint(op.f(name), TABLE, type_="check")
    op.create_check_constraint(op.f(name), TABLE, expression)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("candle_count", sa.Integer()))
    op.add_column(TABLE, sa.Column("quality_version", sa.String(32)))
    op.add_column(TABLE, sa.Column("summary_json", postgresql.JSONB()))
    op.add_column(TABLE, sa.Column("error_message", sa.Text()))
    op.add_column(TABLE, sa.Column("live_subscription_id", postgresql.UUID(as_uuid=True)))
    op.create_foreign_key(
        op.f("fk_data_quality_runs_live_subscription_id_live_feed_subscriptions"),
        TABLE,
        "live_feed_subscriptions",
        ["live_subscription_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        sa.text(
            "UPDATE data_quality_runs SET candle_count = checked_candle_count, "
            f"quality_version = 'legacy', summary_json = {LEGACY_SUMMARY}"
        )
    )
    for column in ("candle_count", "quality_version", "summary_json"):
        op.alter_column(TABLE, column, nullable=False)
    op.alter_column(TABLE, "candle_count", server_default=sa.text("0"))
    op.alter_column(TABLE, "summary_json", server_default=sa.text("'{}'::jsonb"))
    for column in ("checked_candle_count", "summary"):
        op.alter_column(TABLE, column, nullable=True)
    replace_check(STATUS_CONSTRAINT, f"status in ({LEGACY_STATUSES}, 'pending')")
    replace_check(LABEL_CONSTRAINT, f"quality_label in ({LEGACY_LABELS}, 'insufficient_data')")

    op.alter_column(TABLE, "finding_count", server_default=sa.text("0"))
    op.create_check_constraint(
        "data_quality_runs_counts_non_negative", TABLE, "candle_count >= 0 AND finding_count >= 0"
    )
    op.create_index("ix_data_quality_runs_workspace_scope", TABLE, ["workspace_id", "scope_type"])
    op.create_index("ix_data_quality_runs_quality_label", TABLE, ["quality_label"])
    op.create_index(
        "ix_data_quality_findings_workspace_severity",
        "data_quality_findings",
        ["workspace_id", "severity"],
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM data_quality_runs WHERE "
            "checked_candle_count IS NULL OR summary IS NULL OR live_subscription_id IS NOT NULL "
            "OR error_message IS NOT NULL OR quality_version <> 'legacy' "
            "OR candle_count IS DISTINCT FROM checked_candle_count "
            f"OR summary_json IS DISTINCT FROM ({LEGACY_SUMMARY}) "
            f"OR status NOT IN ({LEGACY_STATUSES}) OR quality_label NOT IN ({LEGACY_LABELS})) "
            "THEN RAISE EXCEPTION 'Data quality downgrade would discard current audit data'; "
            "END IF; END $$"
        )
    )
    op.drop_index("ix_data_quality_findings_workspace_severity", table_name="data_quality_findings")
    op.drop_index("ix_data_quality_runs_quality_label", table_name=TABLE)
    op.drop_index("ix_data_quality_runs_workspace_scope", table_name=TABLE)
    op.drop_constraint("data_quality_runs_counts_non_negative", TABLE, type_="check")
    op.alter_column(TABLE, "finding_count", server_default=None)
    replace_check(STATUS_CONSTRAINT, f"status in ({LEGACY_STATUSES})")
    replace_check(LABEL_CONSTRAINT, f"quality_label in ({LEGACY_LABELS})")
    for column in ("checked_candle_count", "summary"):
        op.alter_column(TABLE, column, nullable=False)
    for column in (
        "live_subscription_id",
        "error_message",
        "summary_json",
        "quality_version",
        "candle_count",
    ):
        op.drop_column(TABLE, column)
