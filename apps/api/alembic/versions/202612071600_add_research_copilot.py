from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612071600_research_copilot"
down_revision: str | Sequence[str] | None = "202612071200_ai_research"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_TYPES = "'import.csv', 'import.json', 'provider_polling.fetch', 'scan.run', 'daily_workflow.run', 'outcome.evaluate', 'reasoning.generate', 'notification.deliver', 'read_model.rebuild', 'backfill.item', 'data_quality.run', 'retention.apply', 'llm.explain', 'report.build', 'equity_data.operation', 'trade_agent.suggest', 'billing.reconcile', 'research.replay', 'research.assess'"


def uid(name: str, nullable: bool = False, primary_key: bool = False) -> sa.Column:
    return sa.Column(
        name, postgresql.UUID(as_uuid=True), nullable=nullable, primary_key=primary_key
    )


def stamp(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def created() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def object_column(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), nullable=nullable)


def job_constraints(types: str) -> None:
    for table in ("job_queue_definitions", "job_queue_items"):
        op.drop_constraint(f"{table}_job_type_allowed", table, type_="check")
        op.create_check_constraint(f"{table}_job_type_allowed", table, f"job_type in ({types})")


def upgrade() -> None:
    job_constraints(PREVIOUS_TYPES + ", 'research.chat'")
    op.create_table(
        "research_conversations",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("user_id"),
        uid("request_id"),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        uid("current_context_id", True),
        sa.Column("next_ordinal", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("next_context_ordinal", sa.Integer(), nullable=False, server_default="0"),
        stamp("deleted_at"),
        created(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("id", "workspace_id", name="uq_copilot_conversation_workspace"),
        sa.UniqueConstraint(
            "workspace_id", "user_id", "request_id", name="uq_copilot_conversation_request"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_copilot_conversations_owner_updated",
        "research_conversations",
        ["workspace_id", "user_id", "updated_at"],
    )
    op.create_table(
        "research_conversation_contexts",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("conversation_id"),
        uid("request_id"),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("identity_key", sa.String(64), nullable=False),
        object_column("context_json"),
        created(),
        sa.UniqueConstraint("id", "workspace_id", name="uq_copilot_context_workspace"),
        sa.UniqueConstraint(
            "id", "conversation_id", "workspace_id", name="uq_copilot_context_conversation"
        ),
        sa.UniqueConstraint("conversation_id", "request_id", name="uq_copilot_context_request"),
        sa.UniqueConstraint("conversation_id", "ordinal", name="uq_copilot_context_ordinal"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "workspace_id"],
            ["research_conversations.id", "research_conversations.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_foreign_key(
        "fk_copilot_current_context",
        "research_conversations",
        "research_conversation_contexts",
        ["current_context_id", "id", "workspace_id"],
        ["id", "conversation_id", "workspace_id"],
        deferrable=True,
        initially="DEFERRED",
    )
    op.create_table(
        "research_conversation_messages",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("conversation_id"),
        uid("context_id"),
        uid("request_id", True),
        sa.Column("request_hash", sa.String(64)),
        uid("reply_to_id", True),
        uid("retry_of_id", True),
        sa.Column("ordinal", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("text", sa.Text()),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        uid("job_id", True),
        object_column("configuration_json", True),
        object_column("input_json", True),
        object_column("response_json", True),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_message", sa.Text()),
        stamp("deadline_at"),
        stamp("started_at"),
        stamp("completed_at"),
        sa.Column("event_sequence", sa.Integer(), nullable=False, server_default="0"),
        created(),
        sa.UniqueConstraint("id", "workspace_id", name="uq_copilot_message_workspace"),
        sa.UniqueConstraint(
            "id", "conversation_id", "workspace_id", name="uq_copilot_message_conversation"
        ),
        sa.UniqueConstraint("conversation_id", "ordinal", name="uq_copilot_message_ordinal"),
        sa.UniqueConstraint("conversation_id", "request_id", name="uq_copilot_message_request"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "workspace_id"],
            ["research_conversations.id", "research_conversations.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["context_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_contexts.id",
                "research_conversation_contexts.conversation_id",
                "research_conversation_contexts.workspace_id",
            ],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reply_to_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_messages.id",
                "research_conversation_messages.conversation_id",
                "research_conversation_messages.workspace_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["retry_of_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_messages.id",
                "research_conversation_messages.conversation_id",
                "research_conversation_messages.workspace_id",
            ],
        ),
        sa.CheckConstraint("role in ('user','assistant')", name="copilot_message_role"),
        sa.CheckConstraint(
            "status in ('queued','running','completed','blocked','failed','cancelled','incomplete')",
            name="copilot_message_status",
        ),
    )
    op.create_index(
        "ix_copilot_messages_context_ordinal",
        "research_conversation_messages",
        ["conversation_id", "context_id", "ordinal"],
    )
    op.create_index(
        "ix_copilot_messages_status_deadline",
        "research_conversation_messages",
        ["status", "deadline_at"],
    )
    op.create_index(
        "ix_copilot_messages_workspace_status",
        "research_conversation_messages",
        ["workspace_id", "status"],
    )
    op.create_index(
        "ix_copilot_messages_workspace_usage",
        "research_conversation_messages",
        ["workspace_id", "role", "created_at"],
    )
    op.create_table(
        "research_conversation_calls",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("message_id"),
        sa.Column("call_key", sa.String(32), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        object_column("output_json", True),
        created(),
        sa.UniqueConstraint("message_id", "call_key", name="uq_copilot_call_key"),
        sa.ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status in ('started','completed','failed','interrupted')", name="copilot_call_status"
        ),
    )
    op.create_table(
        "research_tool_executions",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("message_id", True),
        uid("api_key_id", True),
        sa.Column("identity_key", sa.String(64), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        object_column("scope_json"),
        object_column("arguments_json"),
        object_column("result_json", True),
        created(),
        sa.UniqueConstraint("message_id", "identity_key", name="uq_copilot_tool_identity"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_copilot_tools_credential_time", "research_tool_executions", ["api_key_id", "created_at"]
    )
    op.create_index(
        "ix_copilot_tools_workspace_time",
        "research_tool_executions",
        ["workspace_id", "created_at"],
    )
    op.create_table(
        "research_conversation_summaries",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("context_id"),
        sa.Column("through_ordinal", sa.BigInteger(), nullable=False),
        object_column("summary_json"),
        created(),
        sa.UniqueConstraint("context_id", "through_ordinal", name="uq_copilot_summary_boundary"),
        sa.ForeignKeyConstraint(
            ["context_id", "workspace_id"],
            ["research_conversation_contexts.id", "research_conversation_contexts.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "research_conversation_preferences",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("user_id"),
        object_column("preferences_json"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_copilot_preference_owner"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_table(
        "research_conversation_events",
        uid("id", primary_key=True),
        uid("workspace_id"),
        uid("message_id"),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        created(),
        sa.UniqueConstraint("message_id", "ordinal", name="uq_copilot_event_ordinal"),
        sa.ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    op.execute("""CREATE FUNCTION protect_copilot_message() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF (NEW.role = 'user' AND NEW.status <> 'completed') OR (NEW.role = 'assistant' AND NEW.status <> 'queued') THEN RAISE EXCEPTION 'Invalid initial conversation message state'; END IF;
                RETURN NEW;
            END IF;
            IF OLD.role = 'user' OR OLD.status IN ('completed','blocked','failed','cancelled','incomplete') THEN RAISE EXCEPTION 'Completed conversation messages are immutable'; END IF;
            IF (NEW.workspace_id,NEW.conversation_id,NEW.context_id,NEW.role,NEW.ordinal,NEW.text,NEW.reply_to_id,NEW.retry_of_id,NEW.request_id,NEW.request_hash,NEW.configuration_json) IS DISTINCT FROM (OLD.workspace_id,OLD.conversation_id,OLD.context_id,OLD.role,OLD.ordinal,OLD.text,OLD.reply_to_id,OLD.retry_of_id,OLD.request_id,OLD.request_hash,OLD.configuration_json) THEN RAISE EXCEPTION 'Conversation request and research context are immutable'; END IF;
            IF OLD.input_json IS NOT NULL AND NEW.input_json IS DISTINCT FROM OLD.input_json THEN RAISE EXCEPTION 'Conversation model input is immutable'; END IF;
            IF NEW.status = 'completed' AND (
                NEW.response_json IS NULL OR NEW.response_json #>> '{validation,valid}' IS DISTINCT FROM 'true' OR
                NEW.response_json->>'id' IS DISTINCT FROM NEW.id::text OR NEW.response_json->>'conversation_id' IS DISTINCT FROM NEW.conversation_id::text OR NEW.response_json->>'context_id' IS DISTINCT FROM NEW.context_id::text OR
                NEW.response_json->>'mode' IS DISTINCT FROM (SELECT context_json #>> '{selection,mode}' FROM research_conversation_contexts WHERE id=NEW.context_id) OR
                NEW.response_json->>'evidence_cutoff' IS DISTINCT FROM (SELECT context_json->>'evidence_cutoff' FROM research_conversation_contexts WHERE id=NEW.context_id)
            ) THEN RAISE EXCEPTION 'Only context-bound validated conversational responses may complete'; END IF;
            RETURN NEW;
        END $$""")
    op.execute(
        "CREATE TRIGGER copilot_message_protect BEFORE INSERT OR UPDATE ON research_conversation_messages FOR EACH ROW EXECUTE FUNCTION protect_copilot_message()"
    )
    op.execute(
        """CREATE FUNCTION reject_copilot_update() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Research conversation audit records are immutable'; END $$"""
    )
    for table in (
        "research_conversation_contexts",
        "research_conversation_summaries",
        "research_conversation_events",
    ):
        op.execute(
            f"CREATE TRIGGER {table}_protect BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_copilot_update()"
        )
    op.execute("""CREATE FUNCTION protect_copilot_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
        IF OLD.status <> 'started' THEN RAISE EXCEPTION 'Completed copilot checkpoints are immutable'; END IF;
        IF (to_jsonb(NEW) - ARRAY['status','output_json','result_json','input_tokens','output_tokens','latency_ms','model']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','output_json','result_json','input_tokens','output_tokens','latency_ms','model']) THEN RAISE EXCEPTION 'Copilot checkpoint identity and input are immutable'; END IF;
        RETURN NEW;
        END $$""")
    for table in ("research_conversation_calls", "research_tool_executions"):
        op.execute(
            f"CREATE TRIGGER {table}_protect BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION protect_copilot_checkpoint()"
        )


def downgrade() -> None:
    op.drop_constraint("fk_copilot_current_context", "research_conversations", type_="foreignkey")
    for table in (
        "research_conversation_events",
        "research_conversation_preferences",
        "research_conversation_summaries",
        "research_tool_executions",
        "research_conversation_calls",
        "research_conversation_messages",
        "research_conversation_contexts",
        "research_conversations",
    ):
        op.drop_table(table)
    for function in (
        "protect_copilot_checkpoint",
        "reject_copilot_update",
        "protect_copilot_message",
    ):
        op.execute(f"DROP FUNCTION {function}()")
    op.execute(
        "DELETE FROM job_queue_events WHERE job_id IN (SELECT id FROM job_queue_items WHERE job_type='research.chat')"
    )
    op.execute("DELETE FROM job_queue_items WHERE job_type='research.chat'")
    op.execute("DELETE FROM job_queue_definitions WHERE job_type='research.chat'")
    job_constraints(PREVIOUS_TYPES)
