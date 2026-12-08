from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import created_at_column, updated_at_column, uuid_primary_key


def run_scope(name: str) -> tuple[UniqueConstraint, ForeignKeyConstraint]:
    return (
        UniqueConstraint("id", "workspace_id", name=f"uq_{name}_scope"),
        ForeignKeyConstraint(
            ["run_id", "workspace_id"],
            ["paper_simulation_runs.id", "paper_simulation_runs.workspace_id"],
            ondelete="RESTRICT",
        ),
    )


class VirtualPortfolio(Base):
    __tablename__ = "virtual_portfolios"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_virtual_portfolio_scope"),
        UniqueConstraint(
            "workspace_id", "user_id", "request_id", name="uq_virtual_portfolio_request"
        ),
        Index("ix_virtual_portfolio_owner", "workspace_id", "user_id", "created_at"),
        CheckConstraint(
            "starting_balance > 0 AND starting_balance <= 1000000000000 AND currency = 'USDT'",
            name="paper_starting_funds",
        ),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    request_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(120))
    starting_balance: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    currency: Mapped[str] = mapped_column(String(16))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()


class PaperSimulationRun(Base):
    __tablename__ = "paper_simulation_runs"
    __table_args__ = (
        UniqueConstraint("id", "workspace_id", name="uq_paper_run_scope"),
        UniqueConstraint("portfolio_id", "request_id", name="uq_paper_run_request"),
        ForeignKeyConstraint(
            ["portfolio_id", "workspace_id"],
            ["virtual_portfolios.id", "virtual_portfolios.workspace_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["previous_run_id", "workspace_id"],
            ["paper_simulation_runs.id", "paper_simulation_runs.workspace_id"],
        ),
        CheckConstraint("cash >= 0 AND cash <= 10000000000000000", name="paper_cash_nonnegative"),
        CheckConstraint(
            "status IN ('preparing','paused','running','incomplete','completed','cancelled','failed')",
            name="paper_run_status",
        ),
        Index("ix_paper_runs_portfolio", "portfolio_id", "created_at"),
        Index("ix_paper_runs_workspace_status", "workspace_id", "status"),
        Index("ix_paper_runs_status_deadline", "status", "deadline_at"),
    )
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    portfolio_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    previous_run_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    request_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    configuration_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    series_json: Mapped[list[dict[str, object]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24))
    replay_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    target_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prepared_count: Mapped[int] = mapped_column(Integer, default=0)
    next_decision: Mapped[int] = mapped_column(Integer, default=0)
    dataset_hash: Mapped[str] = mapped_column(String(64))
    cash: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    account_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    performance_json: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    job_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at = created_at_column()
    updated_at = updated_at_column()


class RunArtifact:
    id = uuid_primary_key()
    workspace_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    created_at = created_at_column()


class PaperCandleReference(RunArtifact, Base):
    __tablename__ = "paper_candle_references"
    __table_args__ = (
        *run_scope("paper_candle"),
        UniqueConstraint("run_id", "symbol_id", "timestamp", name="uq_paper_candle_identity"),
        Index("ix_paper_candles_clock", "run_id", "timestamp"),
    )
    symbol_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("symbols.id"))
    candle_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("candles.id", ondelete="RESTRICT")
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str] = mapped_column(String(64))


class HypotheticalDecision(RunArtifact, Base):
    __tablename__ = "hypothetical_decisions"
    __table_args__ = (
        *run_scope("paper_decision"),
        UniqueConstraint("run_id", "request_id", name="uq_paper_decision_request"),
        UniqueConstraint("run_id", "ordinal", name="uq_paper_decision_order"),
        UniqueConstraint("correction_of", name="uq_paper_decision_correction"),
        ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["assessment_id", "workspace_id"],
            ["research_assessments.id", "research_assessments.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["experiment_id", "workspace_id"],
            ["backtest_experiment_runs.id", "backtest_experiment_runs.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["correction_of", "workspace_id"],
            ["hypothetical_decisions.id", "hypothetical_decisions.workspace_id"],
        ),
        CheckConstraint(
            "quantity > 0 AND side IN ('acquire','dispose') AND status IN ('pending','applied','rejected','cancelled')",
            name="paper_decision_valid",
        ),
        Index("ix_paper_decisions_pending", "run_id", "status", "eligible_at"),
    )
    request_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    ordinal: Mapped[int] = mapped_column(Integer)
    symbol_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("symbols.id"))
    decision_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    eligible_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    side: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    reasoning: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    snapshot_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    assessment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    experiment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    paper_plan_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("trade_agent_plans.id")
    )
    journal_entry_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("journal_entries.id", ondelete="RESTRICT")
    )
    correction_of: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(24))
    error_code: Mapped[str | None] = mapped_column(String(80))


class SimulatedTransaction(RunArtifact, Base):
    __tablename__ = "simulated_transactions"
    __table_args__ = (
        *run_scope("paper_transaction"),
        UniqueConstraint("decision_id", name="uq_paper_transaction_decision"),
        Index("ix_paper_transactions_run_clock", "run_id", "accounting_at"),
        ForeignKeyConstraint(
            ["decision_id", "workspace_id"],
            ["hypothetical_decisions.id", "hypothetical_decisions.workspace_id"],
        ),
    )
    decision_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    accounting_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    candle_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("candles.id", ondelete="RESTRICT")
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    simulated_price: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    gross_value: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    fee: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    fixed_cost: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    price_adjustment: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    total_cost: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    cash_delta: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    realized: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    details_json: Mapped[dict[str, object]] = mapped_column(JSONB)


class VirtualLedgerEntry(RunArtifact, Base):
    __tablename__ = "virtual_ledger_entries"
    __table_args__ = (
        *run_scope("paper_ledger"),
        UniqueConstraint("run_id", "identity_key", name="uq_paper_ledger_identity"),
        ForeignKeyConstraint(
            ["transaction_id", "workspace_id"],
            ["simulated_transactions.id", "simulated_transactions.workspace_id"],
        ),
        CheckConstraint("balance >= 0 AND balance <= 10000000000000000", name="paper_ledger_cash"),
        Index("ix_paper_ledger_clock", "run_id", "ordinal"),
        UniqueConstraint("run_id", "ordinal", name="uq_paper_ledger_order"),
    )
    transaction_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(100))
    ordinal: Mapped[int] = mapped_column(Integer)
    accounting_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(32))
    cash_delta: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    balance: Mapped[Decimal] = mapped_column(Numeric(38, 18))


class HistoricalValuation(RunArtifact, Base):
    __tablename__ = "historical_portfolio_valuations"
    __table_args__ = (
        *run_scope("paper_valuation"),
        UniqueConstraint("run_id", "at", "complete", name="uq_paper_valuation_identity"),
        Index("ix_paper_valuations_clock", "run_id", "at"),
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    complete: Mapped[bool] = mapped_column()
    equity: Mapped[Decimal | None] = mapped_column(Numeric(38, 18))
    input_hash: Mapped[str] = mapped_column(String(64))
    result_json: Mapped[dict[str, object]] = mapped_column(JSONB)


class PaperDecisionReview(RunArtifact, Base):
    __tablename__ = "paper_decision_reviews"
    __table_args__ = (
        *run_scope("paper_review"),
        UniqueConstraint("run_id", "request_id", name="uq_paper_review_request"),
        ForeignKeyConstraint(
            ["decision_id", "workspace_id"],
            ["hypothetical_decisions.id", "hypothetical_decisions.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["outcome_id", "workspace_id"],
            ["market_research_outcomes.id", "market_research_outcomes.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["later_snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
        ),
    )
    decision_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    request_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    later_snapshot_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    result_json: Mapped[dict[str, object]] = mapped_column(JSONB)
    journal_review_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("journal_entry_reviews.id", ondelete="RESTRICT")
    )


class PaperCommand(RunArtifact, Base):
    __tablename__ = "paper_simulation_commands"
    __table_args__ = (
        *run_scope("paper_command"),
        UniqueConstraint("run_id", "request_id", name="uq_paper_command_request"),
    )
    request_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    identity_key: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(24))
    result_json: Mapped[dict[str, object]] = mapped_column(JSONB)
