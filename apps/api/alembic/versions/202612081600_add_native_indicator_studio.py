from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612081600_indicator_studio"
down_revision: str | Sequence[str] | None = "202612081200_futures_scanner"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def identifier(name: str, target: str | None = None) -> sa.Column:
    arguments = [sa.ForeignKey(target, ondelete="CASCADE")] if target else []
    return sa.Column(
        name, postgresql.UUID(as_uuid=True), *arguments, primary_key=name == "id", nullable=False
    )


def stamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "native_indicator_profiles",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("configuration_json", postgresql.JSONB(), nullable=False),
        stamp("created_at"),
        stamp("updated_at"),
        sa.CheckConstraint("revision > 0", name="native_profile_revision"),
    )
    op.create_index(
        "ix_native_profiles_owner",
        "native_indicator_profiles",
        ["workspace_id", "user_id", "updated_at"],
    )
    op.create_table(
        "native_chart_drawings",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        identifier("symbol_id", "symbols.id"),
        identifier("source_id", "data_sources.id"),
        sa.Column("timeframe", sa.String(8), nullable=False),
        sa.Column("observation_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("drawing_json", postgresql.JSONB(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        stamp("created_at"),
        stamp("updated_at"),
        sa.CheckConstraint("revision > 0", name="native_drawing_revision"),
    )
    op.create_index(
        "ix_native_drawings_context",
        "native_chart_drawings",
        ["workspace_id", "user_id", "symbol_id", "source_id", "timeframe", "observation_at"],
    )
    op.create_table(
        "native_studio_preferences",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        sa.Column("configuration_json", postgresql.JSONB(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        stamp("updated_at"),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_native_studio_preference_owner"),
    )


def downgrade() -> None:
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM native_studio_preferences) OR "
        "EXISTS (SELECT 1 FROM native_chart_drawings) OR "
        "EXISTS (SELECT 1 FROM native_indicator_profiles) THEN RAISE EXCEPTION "
        "'Indicator Studio downgrade would discard user data'; END IF; END $$"
    )
    op.drop_table("native_studio_preferences")
    op.drop_table("native_chart_drawings")
    op.drop_table("native_indicator_profiles")
