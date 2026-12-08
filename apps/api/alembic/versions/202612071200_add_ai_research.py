from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612071200_ai_research"
down_revision: str | Sequence[str] | None = "202612062000_historical_research"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_TYPES = "'import.csv', 'import.json', 'provider_polling.fetch', 'scan.run', 'daily_workflow.run', 'outcome.evaluate', 'reasoning.generate', 'notification.deliver', 'read_model.rebuild', 'backfill.item', 'data_quality.run', 'retention.apply', 'llm.explain', 'report.build', 'equity_data.operation', 'trade_agent.suggest', 'billing.reconcile', 'research.replay'"


def job_constraints(types: str) -> None:
    for table in ("job_queue_definitions", "job_queue_items"):
        op.drop_constraint(f"{table}_job_type_allowed", table, type_="check")
        op.create_check_constraint(f"{table}_job_type_allowed", table, f"job_type in ({types})")


def upgrade() -> None:
    job_constraints(PREVIOUS_TYPES + ", 'research.assess'")
    op.create_table(
        "research_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("identity_key", sa.String(64), nullable=False),
        sa.Column("reassessment_of", postgresql.UUID(as_uuid=True)),
        sa.Column("billing_operation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("context_json", postgresql.JSONB(), nullable=False),
        sa.Column("configuration_json", postgresql.JSONB(), nullable=False),
        sa.Column("result_json", postgresql.JSONB()),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_message", sa.Text()),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "workspace_id", name="uq_assessment_workspace"),
        sa.UniqueConstraint("workspace_id", "identity_key", name="uq_assessment_identity"),
        sa.ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reassessment_of", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status in ('queued', 'running', 'completed', 'insufficient_evidence', 'blocked', 'failed', 'cancelled')",
            name="research_assessment_status",
        ),
    )
    op.create_index(
        "ix_assessments_workspace_snapshot_created",
        "research_assessments",
        ["workspace_id", "snapshot_id", "created_at"],
    )
    op.create_index(
        "ix_assessments_status_deadline", "research_assessments", ["status", "deadline_at"]
    )
    op.create_table(
        "research_assessment_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("assessment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workspace_id", "request_id", name="uq_assessment_request"),
        sa.ForeignKeyConstraint(
            ["assessment_id", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "research_assessment_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assessment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("output_json", postgresql.JSONB()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "assessment_id", "role", "revision", name="uq_assessment_role_revision"
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status in ('started', 'completed', 'failed', 'interrupted')",
            name="research_assessment_call_status",
        ),
        sa.CheckConstraint(
            "reserved_tokens > 0 and revision >= 0", name="research_assessment_call_budget"
        ),
    )
    op.create_index(
        "ix_assessment_calls_run", "research_assessment_calls", ["assessment_id", "created_at"]
    )
    statements = """
        CREATE FUNCTION protect_research_assessment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.status NOT IN ('queued', 'insufficient_evidence') THEN
                    RAISE EXCEPTION 'Research assessments must begin queued or withheld for insufficient evidence';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.status IN ('completed', 'insufficient_evidence', 'blocked', 'cancelled') THEN
                RAISE EXCEPTION 'Terminal research assessments are immutable';
            END IF;
            IF (NEW.workspace_id, NEW.snapshot_id, NEW.identity_key, NEW.reassessment_of, NEW.context_json, NEW.configuration_json, NEW.created_at)
                IS DISTINCT FROM (OLD.workspace_id, OLD.snapshot_id, OLD.identity_key, OLD.reassessment_of, OLD.context_json, OLD.configuration_json, OLD.created_at) THEN
                RAISE EXCEPTION 'Research context and configuration are immutable';
            END IF;
            IF OLD.status = 'failed' AND (NEW.status <> 'queued' OR EXISTS (SELECT 1 FROM research_assessment_calls WHERE assessment_id = OLD.id)) THEN
                RAISE EXCEPTION 'Only failures before provider invocation may be retried';
            END IF;
            IF NEW.status = 'completed' AND (
                NEW.result_json IS NULL OR NEW.result_json->>'revision' IS NULL OR
                NOT (EXISTS (SELECT 1 FROM research_assessment_calls WHERE assessment_id = OLD.id AND role = 'specialists' AND status = 'completed') OR (SELECT count(DISTINCT role) FROM research_assessment_calls WHERE assessment_id = OLD.id AND role IN ('structure', 'momentum', 'volume_volatility', 'statistics') AND status = 'completed') = 4) OR
                NEW.result_json #>> '{validation,valid}' IS DISTINCT FROM 'true' OR
                NEW.result_json #>> '{contrarian,verdict}' IS DISTINCT FROM 'APPROVED' OR
                NEW.result_json #>> '{reviewer,verdict}' IS DISTINCT FROM 'APPROVED' OR
                NOT EXISTS (SELECT 1 FROM research_assessment_calls WHERE assessment_id = OLD.id AND role = 'chief' AND revision = (NEW.result_json->>'revision')::integer AND status = 'completed') OR
                NOT EXISTS (SELECT 1 FROM research_assessment_calls WHERE assessment_id = OLD.id AND role = 'contrarian' AND revision = (NEW.result_json->>'revision')::integer AND status = 'completed') OR
                NOT EXISTS (SELECT 1 FROM research_assessment_calls WHERE assessment_id = OLD.id AND role = 'reviewer' AND revision = (NEW.result_json->>'revision')::integer AND status = 'completed')
            ) THEN RAISE EXCEPTION 'All research review stages must pass before completion'; END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER research_assessment_protect BEFORE INSERT OR UPDATE ON research_assessments
            FOR EACH ROW EXECUTE FUNCTION protect_research_assessment();
        CREATE FUNCTION protect_research_assessment_call() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status <> 'started' OR
                (NEW.workspace_id, NEW.assessment_id, NEW.role, NEW.revision, NEW.input_hash, NEW.reserved_tokens, NEW.created_at)
                IS DISTINCT FROM (OLD.workspace_id, OLD.assessment_id, OLD.role, OLD.revision, OLD.input_hash, OLD.reserved_tokens, OLD.created_at) THEN
                RAISE EXCEPTION 'Recorded research model calls are immutable';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER research_assessment_call_protect BEFORE UPDATE ON research_assessment_calls
            FOR EACH ROW EXECUTE FUNCTION protect_research_assessment_call();
        CREATE FUNCTION protect_research_assessment_request() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Research request identities are immutable'; END $$;
        CREATE TRIGGER research_assessment_request_protect BEFORE UPDATE ON research_assessment_requests
            FOR EACH ROW EXECUTE FUNCTION protect_research_assessment_request();
    """
    for statement in statements.split("\n        CREATE "):
        if statement.strip():
            op.execute("CREATE " + statement.strip())


def downgrade() -> None:
    op.execute("DROP TRIGGER research_assessment_request_protect ON research_assessment_requests")
    op.execute("DROP FUNCTION protect_research_assessment_request()")
    op.execute("DROP TRIGGER research_assessment_call_protect ON research_assessment_calls")
    op.execute("DROP FUNCTION protect_research_assessment_call()")
    op.execute("DROP TRIGGER research_assessment_protect ON research_assessments")
    op.execute("DROP FUNCTION protect_research_assessment()")
    op.drop_table("research_assessment_calls")
    op.drop_table("research_assessment_requests")
    op.drop_table("research_assessments")
    op.execute(
        "DELETE FROM job_queue_events WHERE job_id IN (SELECT id FROM job_queue_items WHERE job_type = 'research.assess')"
    )
    op.execute("DELETE FROM job_queue_items WHERE job_type = 'research.assess'")
    op.execute("DELETE FROM job_queue_definitions WHERE job_type = 'research.assess'")
    job_constraints(PREVIOUS_TYPES)
