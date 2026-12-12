from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612101200_market_sessions"
down_revision: str | Sequence[str] | None = "202612082000_research_discovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "market_session_contexts"
LEGACY_LABEL_CONSTRAINT = "ck_market_session_contexts_market_session_contexts_sess_b2f0"
LABEL_CONSTRAINT = "ck_market_session_contexts_supported_labels"
CONFIDENCE_CONSTRAINT = "ck_market_session_contexts_confidence_range"
LEGACY_LABELS = (
    "'asia', 'london', 'new_york', 'london_new_york_overlap', 'asia_london_overlap', "
    "'off_session', 'weekend', 'crypto_24_7', 'unknown'"
)
LEGACY_REQUIRED = (
    "market_type",
    "session_region",
    "is_weekend",
    "is_market_open",
    "reference_time",
    "timezone",
    "summary",
)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("context_time", sa.DateTime(timezone=True)))
    op.add_column(TABLE, sa.Column("timezone_name", sa.String(64)))
    op.add_column(TABLE, sa.Column("confidence_score", sa.Numeric(5, 4)))
    op.add_column(TABLE, sa.Column("context_json", postgresql.JSONB()))
    op.execute(
        sa.text(
            "UPDATE market_session_contexts SET context_time = reference_time, "
            "timezone_name = timezone, context_json = metadata_json"
        )
    )
    for name in ("context_time", "timezone_name", "context_json"):
        op.alter_column(TABLE, name, nullable=False)
    op.alter_column(TABLE, "context_json", server_default=sa.text("'{}'::jsonb"))
    for name in LEGACY_REQUIRED:
        op.alter_column(TABLE, name, nullable=True)
    op.drop_constraint(op.f(LEGACY_LABEL_CONSTRAINT), TABLE, type_="check")
    op.create_check_constraint(
        op.f(LABEL_CONSTRAINT), TABLE, f"session_label in ({LEGACY_LABELS}, 'overlap', 'off_hours')"
    )
    op.create_check_constraint(
        op.f(CONFIDENCE_CONSTRAINT), TABLE, "confidence_score BETWEEN 0 AND 1"
    )

    op.create_index(
        "ix_market_session_contexts_workspace_label", TABLE, ["workspace_id", "session_label"]
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DO $$ BEGIN IF EXISTS (SELECT 1 FROM market_session_contexts WHERE "
            "market_type IS NULL OR session_region IS NULL OR is_weekend IS NULL OR "
            "is_market_open IS NULL OR reference_time IS NULL OR timezone IS NULL OR "
            f"summary IS NULL OR session_label NOT IN ({LEGACY_LABELS}) OR "
            "context_time IS DISTINCT FROM reference_time OR "
            "timezone_name IS DISTINCT FROM timezone "
            "OR confidence_score IS NOT NULL OR context_json IS DISTINCT FROM metadata_json) THEN "
            "RAISE EXCEPTION 'Market session downgrade would discard current context data'; "
            "END IF; END $$"
        )
    )
    op.drop_index("ix_market_session_contexts_workspace_label", table_name=TABLE)
    op.drop_constraint(op.f(CONFIDENCE_CONSTRAINT), TABLE, type_="check")
    op.drop_constraint(op.f(LABEL_CONSTRAINT), TABLE, type_="check")
    op.create_check_constraint(
        op.f(LEGACY_LABEL_CONSTRAINT), TABLE, f"session_label in ({LEGACY_LABELS})"
    )
    for name in LEGACY_REQUIRED:
        op.alter_column(TABLE, name, nullable=False)
    for name in ("context_json", "confidence_score", "timezone_name", "context_time"):
        op.drop_column(TABLE, name)
