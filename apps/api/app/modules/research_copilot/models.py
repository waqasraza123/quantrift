from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgresUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, updated_at_column, uuid_primary_key


class ResearchConversation(Base):
    __tablename__ = "research_conversations"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_copilot_conversation_workspace"),
        UniqueConstraint(
            "workspace_id", "user_id", "request_id", name="uq_copilot_conversation_request"
        ),
        ForeignKeyConstraint(
            ["current_context_id", "id", "workspace_id"],
            [
                "research_conversation_contexts.id",
                "research_conversation_contexts.conversation_id",
                "research_conversation_contexts.workspace_id",
            ],
            name="fk_copilot_current_context",
            use_alter=True,
            deferrable=True,
            initially="DEFERRED",
        ),
        Index("ix_copilot_conversations_owner_updated", "workspace_id", "user_id", "updated_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    request_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    request_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(120))
    current_context_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    next_ordinal: Mapped[int] = mapped_column(BigInteger, default=0)
    next_context_ordinal: Mapped[int] = mapped_column(Integer, default=0)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()
    updated_at = updated_at_column()


class ResearchConversationContext(Base):
    __tablename__ = "research_conversation_contexts"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_copilot_context_workspace"),
        UniqueConstraint(
            "id", "conversation_id", "workspace_id", name="uq_copilot_context_conversation"
        ),
        UniqueConstraint("conversation_id", "request_id", name="uq_copilot_context_request"),
        UniqueConstraint("conversation_id", "ordinal", name="uq_copilot_context_ordinal"),
        ForeignKeyConstraint(
            ["conversation_id", "workspace_id"],
            ["research_conversations.id", "research_conversations.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    conversation_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    request_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    ordinal: Mapped[int] = mapped_column(Integer)
    identity_key: Mapped[str] = mapped_column(String(64))
    context_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at = created_at_column()


class ResearchConversationMessage(Base):
    __tablename__ = "research_conversation_messages"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_copilot_message_workspace"),
        UniqueConstraint(
            "id", "conversation_id", "workspace_id", name="uq_copilot_message_conversation"
        ),
        UniqueConstraint("conversation_id", "ordinal", name="uq_copilot_message_ordinal"),
        UniqueConstraint("conversation_id", "request_id", name="uq_copilot_message_request"),
        ForeignKeyConstraint(
            ["conversation_id", "workspace_id"],
            ["research_conversations.id", "research_conversations.workspace_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["context_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_contexts.id",
                "research_conversation_contexts.conversation_id",
                "research_conversation_contexts.workspace_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["reply_to_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_messages.id",
                "research_conversation_messages.conversation_id",
                "research_conversation_messages.workspace_id",
            ],
        ),
        ForeignKeyConstraint(
            ["retry_of_id", "conversation_id", "workspace_id"],
            [
                "research_conversation_messages.id",
                "research_conversation_messages.conversation_id",
                "research_conversation_messages.workspace_id",
            ],
        ),
        CheckConstraint("role in ('user','assistant')", name="copilot_message_role"),
        CheckConstraint(
            "status in ('queued','running','completed','blocked','failed','cancelled','incomplete')",
            name="copilot_message_status",
        ),
        Index("ix_copilot_messages_context_ordinal", "conversation_id", "context_id", "ordinal"),
        Index("ix_copilot_messages_status_deadline", "status", "deadline_at"),
        Index("ix_copilot_messages_workspace_status", "workspace_id", "status"),
        Index("ix_copilot_messages_workspace_usage", "workspace_id", "role", "created_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    conversation_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    request_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    request_hash: Mapped[str | None] = mapped_column(String(64))
    reply_to_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    retry_of_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    ordinal: Mapped[int] = mapped_column(BigInteger)
    role: Mapped[str] = mapped_column(String(16))
    text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24))
    stage: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    configuration_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    input_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    response_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    event_sequence: Mapped[int] = mapped_column(Integer, default=0)
    created_at = created_at_column()


class ResearchConversationCall(Base):
    __tablename__ = "research_conversation_calls"
    __table_args__ = (
        UniqueConstraint("message_id", "call_key", name="uq_copilot_call_key"),
        CheckConstraint(
            "status in ('started','completed','failed','interrupted')", name="copilot_call_status"
        ),
        ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    message_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    call_key: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20))
    input_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(120))
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    output_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at = created_at_column()


class ResearchToolExecution(Base):
    __tablename__ = "research_tool_executions"
    __table_args__ = (
        UniqueConstraint("message_id", "identity_key", name="uq_copilot_tool_identity"),
        ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
        Index("ix_copilot_tools_credential_time", "api_key_id", "created_at"),
        Index("ix_copilot_tools_workspace_time", "workspace_id", "created_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    message_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    api_key_id: Mapped[UUID | None] = mapped_column(PostgresUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(32))
    scope_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    arguments_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    result_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at = created_at_column()


class ResearchConversationSummary(Base):
    __tablename__ = "research_conversation_summaries"
    __table_args__ = (
        UniqueConstraint("context_id", "through_ordinal", name="uq_copilot_summary_boundary"),
        ForeignKeyConstraint(
            ["context_id", "workspace_id"],
            ["research_conversation_contexts.id", "research_conversation_contexts.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    through_ordinal: Mapped[int] = mapped_column(BigInteger)
    summary_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    created_at = created_at_column()


class ResearchConversationPreference(Base):
    __tablename__ = "research_conversation_preferences"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_copilot_preference_owner"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[UUID] = mapped_column(
        PostgresUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    preferences_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    updated_at = updated_at_column()


class ResearchConversationEvent(Base):
    __tablename__ = "research_conversation_events"
    __table_args__ = (
        UniqueConstraint("message_id", "ordinal", name="uq_copilot_event_ordinal"),
        ForeignKeyConstraint(
            ["message_id", "workspace_id"],
            ["research_conversation_messages.id", "research_conversation_messages.workspace_id"],
            ondelete="CASCADE",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    message_id: Mapped[UUID] = mapped_column(PostgresUUID(as_uuid=True))
    ordinal: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24))
    stage: Mapped[str] = mapped_column(String(64))
    created_at = created_at_column()
