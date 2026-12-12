from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "202612082000_research_discovery"
down_revision: str | Sequence[str] | None = "202612081600_indicator_studio"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_JOBS = "'import.csv', 'import.json', 'provider_polling.fetch', 'scan.run', 'daily_workflow.run', 'outcome.evaluate', 'reasoning.generate', 'notification.deliver', 'read_model.rebuild', 'backfill.item', 'data_quality.run', 'retention.apply', 'llm.explain', 'report.build', 'equity_data.operation', 'trade_agent.suggest', 'billing.reconcile', 'research.replay', 'research.assess', 'research.chat', 'simulation.replay'"
PREVIOUS_EVENTS = "'signal_ready', 'analysis_completed', 'human_review_requested', 'outcome_ready', 'diagnostic_ready', 'ai_intelligence_ready', 'system_health', 'manual_operator_note'"
RESEARCH_EVENTS = "'daily_research_completed', 'historical_digest_available', 'historical_experiment_completed', 'research_assessment_completed', 'dataset_coverage_problem', 'research_job_failure'"
PREVIOUS_SOURCES = "'system', 'signal', 'analysis_run', 'reasoning_run', 'action_item', 'outcome', 'diagnostic', 'ai_intelligence', 'screenshot_decision'"


def replace_check(table: str, suffix: str, field: str, values: str) -> None:
    name = f"{table}_{suffix}_allowed"
    op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, f"{field} IN ({values})")


def identifier(
    name: str, target: str | None = None, nullable: bool = False, ondelete: str = "CASCADE"
) -> sa.Column:
    arguments = [sa.ForeignKey(target, ondelete=ondelete)] if target else []
    return sa.Column(
        name, postgresql.UUID(as_uuid=True), *arguments, primary_key=name == "id", nullable=nullable
    )


def stamp(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=None if nullable else sa.func.now(),
    )


def upgrade() -> None:
    for table in ("job_queue_definitions", "job_queue_items"):
        replace_check(
            table,
            "job_type",
            "job_type",
            PREVIOUS_JOBS + ", 'research.discover', 'research.digest_delivery'",
        )
    for table in ("notification_preferences", "notification_messages"):
        replace_check(table, "event_type", "event_type", PREVIOUS_EVENTS + ", " + RESEARCH_EVENTS)
    replace_check(
        "notification_messages",
        "source_type",
        "source_type",
        PREVIOUS_SOURCES + ", 'historical_research'",
    )
    op.create_table(
        "historical_research_schedules",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("settings_json", postgresql.JSONB(), nullable=False),
        sa.Column("last_error_code", sa.String(80), nullable=True),
        stamp("next_run_at", nullable=True),
        stamp("created_at"),
        stamp("updated_at"),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_research_schedule_owner"),
    )
    op.create_index(
        "ix_research_schedule_due", "historical_research_schedules", ["enabled", "next_run_at"]
    )
    op.create_table(
        "historical_discovery_runs",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        identifier("schedule_id", "historical_research_schedules.id"),
        sa.Column("idempotency_key", sa.String(240), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("observation_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("timezone", sa.String(80), nullable=False),
        sa.Column("configuration_json", postgresql.JSONB(), nullable=False),
        sa.Column("native_configuration_json", postgresql.JSONB(), nullable=False),
        sa.Column("targets_json", postgresql.JSONB(), nullable=False),
        sa.Column("coverage_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("digest_json", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("cursor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dataset_count", sa.Integer(), nullable=False),
        stamp("started_at", nullable=True),
        stamp("completed_at", nullable=True),
        stamp("created_at"),
        stamp("updated_at"),
        sa.UniqueConstraint(
            "workspace_id", "user_id", "idempotency_key", name="uq_discovery_run_owner_key"
        ),
        sa.CheckConstraint(
            "status in ('pending','running','completed','partial','failed','cancelled')",
            name="discovery_run_status",
        ),
    )
    op.create_index(
        "ix_discovery_run_owner",
        "historical_discovery_runs",
        ["workspace_id", "user_id", "created_at"],
    )
    op.create_table(
        "historical_discovery_observations",
        identifier("id"),
        identifier("workspace_id", "workspaces.id"),
        identifier("user_id", "users.id"),
        identifier("run_id", "historical_discovery_runs.id"),
        identifier("source_id", "data_sources.id", ondelete="RESTRICT"),
        identifier("symbol_id", "symbols.id", ondelete="RESTRICT"),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("timeframe", sa.String(16), nullable=False),
        sa.Column("observation_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("discovery_key", sa.String(64), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=False),
        sa.Column("quality", sa.String(32), nullable=False),
        identifier(
            "snapshot_id", "market_research_snapshots.id", nullable=True, ondelete="RESTRICT"
        ),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("saved", sa.Boolean(), nullable=False, server_default=sa.false()),
        stamp("created_at"),
        stamp("updated_at"),
        sa.UniqueConstraint(
            "workspace_id", "user_id", "discovery_key", name="uq_discovery_observation_identity"
        ),
    )
    op.create_index(
        "ix_discovery_observation_owner_date",
        "historical_discovery_observations",
        ["workspace_id", "user_id", "observation_at"],
    )
    op.create_index("ix_discovery_observation_run", "historical_discovery_observations", ["run_id"])
    op.execute("""CREATE FUNCTION protect_historical_discovery_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF (to_jsonb(NEW) - ARRAY['notes','saved','snapshot_id','updated_at']) IS DISTINCT FROM
             (to_jsonb(OLD) - ARRAY['notes','saved','snapshot_id','updated_at']) THEN
            RAISE EXCEPTION 'Historical discovery evidence is immutable';
          END IF;
          IF OLD.snapshot_id IS NOT NULL AND NEW.snapshot_id IS DISTINCT FROM OLD.snapshot_id THEN
            RAISE EXCEPTION 'Original research snapshot cannot be replaced';
          END IF;
          RETURN NEW;
        END $$""")
    op.execute(
        "CREATE TRIGGER historical_discovery_evidence_immutable BEFORE UPDATE ON historical_discovery_observations FOR EACH ROW EXECUTE FUNCTION protect_historical_discovery_evidence()"
    )
    op.execute("""CREATE FUNCTION protect_historical_discovery_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF (NEW.workspace_id,NEW.user_id,NEW.schedule_id,NEW.idempotency_key,NEW.observation_at,NEW.scheduled_for,NEW.timezone,NEW.configuration_json,NEW.native_configuration_json,NEW.targets_json,NEW.dataset_count,NEW.created_at)
            IS DISTINCT FROM
            (OLD.workspace_id,OLD.user_id,OLD.schedule_id,OLD.idempotency_key,OLD.observation_at,OLD.scheduled_for,OLD.timezone,OLD.configuration_json,OLD.native_configuration_json,OLD.targets_json,OLD.dataset_count,OLD.created_at) THEN
            RAISE EXCEPTION 'Historical research input configuration is immutable';
          END IF;
          IF OLD.status IN ('completed','partial','failed','cancelled') AND
             (to_jsonb(NEW) - 'updated_at') IS DISTINCT FROM (to_jsonb(OLD) - 'updated_at') THEN
            RAISE EXCEPTION 'Completed historical research runs are immutable';
          END IF;
          RETURN NEW;
        END $$""")
    op.execute(
        "CREATE TRIGGER historical_discovery_run_immutable BEFORE UPDATE ON historical_discovery_runs FOR EACH ROW EXECUTE FUNCTION protect_historical_discovery_run()"
    )


def downgrade() -> None:
    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT 1 FROM historical_discovery_observations) OR "
        "EXISTS (SELECT 1 FROM historical_discovery_runs) OR "
        "EXISTS (SELECT 1 FROM historical_research_schedules) OR "
        "EXISTS (SELECT 1 FROM job_queue_items WHERE job_type IN "
        "('research.discover','research.digest_delivery')) OR "
        f"EXISTS (SELECT 1 FROM notification_messages WHERE event_type IN ({RESEARCH_EVENTS}) "
        "OR source_type='historical_research') OR "
        f"EXISTS (SELECT 1 FROM notification_preferences WHERE event_type IN ({RESEARCH_EVENTS})) "
        "THEN RAISE EXCEPTION 'Discovery downgrade would discard research data'; END IF; END $$"
    )
    op.execute(
        "DELETE FROM job_queue_definitions WHERE job_type IN "
        "('research.discover','research.digest_delivery')"
    )
    op.drop_table("historical_discovery_observations")
    op.execute("DROP FUNCTION protect_historical_discovery_evidence()")
    op.drop_table("historical_discovery_runs")
    op.execute("DROP FUNCTION protect_historical_discovery_run()")
    op.drop_table("historical_research_schedules")
    for table in ("job_queue_definitions", "job_queue_items"):
        replace_check(table, "job_type", "job_type", PREVIOUS_JOBS)
    for table in ("notification_preferences", "notification_messages"):
        replace_check(table, "event_type", "event_type", PREVIOUS_EVENTS)
    replace_check("notification_messages", "source_type", "source_type", PREVIOUS_SOURCES)
