from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612101300_legacy_contracts"
down_revision: str | Sequence[str] | None = "202612101230_data_quality"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXPORTS = "intelligence_dataset_exports"
ITEMS = "intelligence_dataset_export_items"
PLAYBOOKS = "operator_playbooks"
EVALUATIONS = "operator_playbook_evaluations"
LEGACY_STATUS_CHECK = (
    "ck_operator_playbook_evaluations_operator_playbook_evaluations_status_allowed"
)
LEGACY_REQUIRED = {
    EXPORTS: ("name", "dataset_type", "storage_mode"),
    ITEMS: ("source_type", "source_id", "record_key"),
    PLAYBOOKS: ("severity",),
    EVALUATIONS: (
        "playbook_key",
        "playbook_version",
        "source_type",
        "source_id",
        "severity",
        "title",
        "summary",
    ),
}
NEW_COLUMNS = {
    EXPORTS: ("export_format", "requested_limit", "item_count", "summary_json"),
    ITEMS: ("sequence_number", "signal_id", "analysis_run_id", "item_json", "redaction_json"),
    PLAYBOOKS: ("is_enabled", "priority", "rules_json"),
    EVALUATIONS: (
        "playbook_id",
        "recommendation_type",
        "subject_type",
        "subject_id",
        "rationale",
        "input_json",
        "result_json",
    ),
}


def add_columns(table: str, *columns: sa.Column) -> None:
    for column in columns:
        op.add_column(table, column)


def required(table: str, *columns: str) -> None:
    for column in columns:
        op.alter_column(table, column, nullable=False)


def upgrade() -> None:
    add_columns(
        EXPORTS,
        sa.Column("export_format", sa.String(16)),
        sa.Column("requested_limit", sa.Integer()),
        sa.Column("item_count", sa.Integer(), server_default=sa.text("0")),
        sa.Column("summary_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
    )
    add_columns(
        ITEMS,
        sa.Column("sequence_number", sa.Integer()),
        sa.Column("signal_id", postgresql.UUID(), sa.ForeignKey("signals.id", ondelete="SET NULL")),
        sa.Column(
            "analysis_run_id",
            postgresql.UUID(),
            sa.ForeignKey("analysis_runs.id", ondelete="SET NULL"),
        ),
        sa.Column("item_json", postgresql.JSONB()),
        sa.Column("redaction_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
    )
    op.execute(
        "UPDATE intelligence_dataset_exports SET export_format='legacy', item_count=record_count, "
        "summary_json=jsonb_build_object('legacy', true, 'itemCount', record_count)"
    )
    op.execute(
        "WITH ranked AS (SELECT id, row_number() OVER "
        "(PARTITION BY export_id ORDER BY created_at, id) AS position "
        "FROM intelligence_dataset_export_items) "
        "UPDATE intelligence_dataset_export_items i SET sequence_number=ranked.position, "
        "item_json=jsonb_build_object('legacy', true), "
        "redaction_json=jsonb_build_object('legacyPayloadAvailable', false) "
        "FROM ranked WHERE ranked.id=i.id"
    )
    required(EXPORTS, "export_format", "item_count", "summary_json")
    required(ITEMS, "sequence_number", "item_json", "redaction_json")
    op.create_check_constraint("format_allowed", EXPORTS, "export_format IN ('jsonl', 'legacy')")
    op.create_check_constraint(
        "counts_allowed",
        EXPORTS,
        "item_count >= 0 AND ((export_format='legacy' AND requested_limit IS NULL) OR "
        "(export_format='jsonl' AND requested_limit IS NOT NULL AND requested_limit > 0))",
    )
    op.create_check_constraint("sequence_positive", ITEMS, "sequence_number > 0")
    op.create_index(
        "ix_intelligence_dataset_exports_workspace_status", EXPORTS, ["workspace_id", "status"]
    )
    op.create_index("ix_intelligence_dataset_export_items_signal_id", ITEMS, ["signal_id"])
    op.create_index(
        "uq_intelligence_dataset_export_items_export_sequence",
        ITEMS,
        ["export_id", "sequence_number"],
        unique=True,
    )

    add_columns(
        PLAYBOOKS,
        sa.Column("is_enabled", sa.Boolean(), server_default=sa.text("true")),
        sa.Column("priority", sa.Integer(), server_default=sa.text("0")),
        sa.Column("rules_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
    )
    add_columns(
        EVALUATIONS,
        sa.Column(
            "playbook_id",
            postgresql.UUID(),
            sa.ForeignKey("operator_playbooks.id", ondelete="SET NULL"),
        ),
        sa.Column("recommendation_type", sa.String(48)),
        sa.Column("subject_type", sa.String(48)),
        sa.Column("subject_id", postgresql.UUID()),
        sa.Column("rationale", sa.Text()),
        sa.Column("input_json", postgresql.JSONB()),
        sa.Column("result_json", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
    )
    op.execute("UPDATE operator_playbooks SET is_enabled=is_active, rules_json=trigger_rules_json")
    op.execute(
        "UPDATE operator_playbook_evaluations e SET subject_type=source_type, "
        "subject_id=source_id, rationale=summary, input_json='{}'::jsonb, "
        "result_json=jsonb_build_object('legacy', true), playbook_id=("
        "SELECT p.id FROM operator_playbooks p WHERE p.key=e.playbook_key "
        "AND p.version=e.playbook_version "
        "AND (p.workspace_id IS NULL OR p.workspace_id=e.workspace_id))"
    )
    required(PLAYBOOKS, "is_enabled", "priority", "rules_json")
    required(EVALUATIONS, "subject_type", "rationale", "input_json", "result_json")
    op.alter_column(EVALUATIONS, "status", type_=sa.String(32))
    op.drop_constraint(op.f(LEGACY_STATUS_CHECK), EVALUATIONS, type_="check")
    op.create_check_constraint(
        "status_allowed",
        EVALUATIONS,
        "status IN ('completed', 'completed_with_warnings', 'failed')",
    )
    op.create_check_constraint(
        "recommendation_allowed",
        EVALUATIONS,
        "recommendation_type IN ('review_data_quality', 'review_profile_simulation', "
        "'review_decision_readiness', 'review_market_session', 'no_action')",
    )
    op.create_check_constraint("priority_non_negative", PLAYBOOKS, "priority >= 0")
    op.drop_constraint(op.f("uq_operator_playbooks_key_version"), PLAYBOOKS, type_="unique")
    op.create_index(
        "uq_operator_playbooks_global_key_version",
        PLAYBOOKS,
        ["key", "version"],
        unique=True,
        postgresql_where=sa.text("workspace_id IS NULL"),
    )
    op.create_index(
        "uq_operator_playbooks_workspace_key_version",
        PLAYBOOKS,
        ["workspace_id", "key", "version"],
        unique=True,
        postgresql_where=sa.text("workspace_id IS NOT NULL"),
    )
    op.create_index("ix_operator_playbooks_enabled", PLAYBOOKS, ["is_enabled"])
    op.create_index("ix_operator_playbook_evaluations_playbook_id", EVALUATIONS, ["playbook_id"])
    op.create_index(
        "ix_operator_playbook_evaluations_workspace_created",
        EVALUATIONS,
        ["workspace_id", "created_at"],
    )
    for table, columns in LEGACY_REQUIRED.items():
        for column in columns:
            op.alter_column(table, column, nullable=True)


def downgrade() -> None:
    checks = " OR ".join(f"EXISTS (SELECT 1 FROM {table})" for table in LEGACY_REQUIRED)
    op.execute(
        f"DO $$ BEGIN IF {checks} THEN RAISE EXCEPTION "
        "'Legacy contract downgrade requires empty export and playbook tables'; END IF; END $$"
    )
    op.drop_index("uq_operator_playbooks_global_key_version", table_name=PLAYBOOKS)
    op.drop_index("uq_operator_playbooks_workspace_key_version", table_name=PLAYBOOKS)
    op.create_unique_constraint(
        op.f("uq_operator_playbooks_key_version"), PLAYBOOKS, ["key", "version"]
    )
    for table, indexes in (
        (EXPORTS, ("ix_intelligence_dataset_exports_workspace_status",)),
        (
            ITEMS,
            (
                "ix_intelligence_dataset_export_items_signal_id",
                "uq_intelligence_dataset_export_items_export_sequence",
            ),
        ),
        (PLAYBOOKS, ("ix_operator_playbooks_enabled",)),
        (
            EVALUATIONS,
            (
                "ix_operator_playbook_evaluations_playbook_id",
                "ix_operator_playbook_evaluations_workspace_created",
            ),
        ),
    ):
        for index in indexes:
            op.drop_index(index, table_name=table)
    for table, checks_for_table in (
        (EXPORTS, ("format_allowed", "counts_allowed")),
        (ITEMS, ("sequence_positive",)),
        (PLAYBOOKS, ("priority_non_negative",)),
        (EVALUATIONS, ("status_allowed", "recommendation_allowed")),
    ):
        for check in checks_for_table:
            op.drop_constraint(check, table, type_="check")
    op.create_check_constraint(
        op.f(LEGACY_STATUS_CHECK), EVALUATIONS, "status IN ('completed', 'failed')"
    )
    op.alter_column(EVALUATIONS, "status", type_=sa.String(16))
    for table, columns in NEW_COLUMNS.items():
        for column in reversed(columns):
            op.drop_column(table, column)
    for table, columns in LEGACY_REQUIRED.items():
        required(table, *columns)
