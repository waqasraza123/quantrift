from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "202612062000_historical_research"
down_revision: str | Sequence[str] | None = "202612061600_market_research"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_TYPES = "'import.csv', 'import.json', 'provider_polling.fetch', 'scan.run', 'daily_workflow.run', 'outcome.evaluate', 'reasoning.generate', 'notification.deliver', 'read_model.rebuild', 'backfill.item', 'data_quality.run', 'retention.apply', 'llm.explain', 'report.build', 'equity_data.operation', 'trade_agent.suggest', 'billing.reconcile'"


def job_constraints(types: str) -> None:
    for table in ("job_queue_definitions", "job_queue_items"):
        name = f"{table}_job_type_allowed"
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"job_type in ({types})")


def status_constraint(values: str) -> None:
    name = op.f("ck_backtest_experiment_runs_backtest_experiment_runs_status_allowed")
    op.drop_constraint(name, "backtest_experiment_runs", type_="check")
    op.create_check_constraint(name, "backtest_experiment_runs", f"status in ({values})")


def upgrade() -> None:
    op.add_column("backtest_experiment_runs", sa.Column("research_identity", sa.String(64)))
    op.add_column("backtest_experiment_runs", sa.Column("research_state_json", postgresql.JSONB()))
    op.create_unique_constraint(
        "uq_backtest_research_identity", "backtest_experiment_runs", ["research_identity"]
    )
    op.create_unique_constraint(
        "uq_backtest_run_workspace", "backtest_experiment_runs", ["id", "workspace_id"]
    )
    op.create_unique_constraint(
        "uq_research_outcome_workspace", "market_research_outcomes", ["id", "workspace_id"]
    )
    status_constraint(
        "'pending', 'queued', 'running', 'completed', 'completed_with_warnings', 'failed', 'cancelled'"
    )
    job_constraints(PREVIOUS_TYPES + ", 'research.replay'")
    op.create_table(
        "research_experiment_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("experiment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "symbol_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("symbols.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("data_sources.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("features_json", postgresql.JSONB(), nullable=False),
        sa.Column("exclusion_reason", sa.String(120)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("id", "workspace_id", name="uq_research_observation_workspace"),
        sa.UniqueConstraint("experiment_id", "ordinal", name="uq_research_observation_ordinal"),
        sa.ForeignKeyConstraint(
            ["experiment_id", "workspace_id"],
            ["backtest_experiment_runs.id", "backtest_experiment_runs.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id", "workspace_id"],
            ["market_research_snapshots.id", "market_research_snapshots.workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("ordinal >= 0", name="research_observation_ordinal_nonnegative"),
    )
    op.create_index(
        "ix_research_observations_scope_time",
        "research_experiment_observations",
        ["workspace_id", "symbol_id", "source_id", "observed_at"],
    )
    op.create_table(
        "research_experiment_outcome_refs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("observation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("outcome_id", postgresql.UUID(as_uuid=True)),
        sa.Column("horizon_minutes", sa.Integer(), nullable=False),
        sa.Column("outcome_end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("exclusion_reason", sa.String(120)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["observation_id", "workspace_id"],
            [
                "research_experiment_observations.id",
                "research_experiment_observations.workspace_id",
            ],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["outcome_id", "workspace_id"],
            ["market_research_outcomes.id", "market_research_outcomes.workspace_id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "observation_id", "horizon_minutes", name="uq_research_reference_horizon"
        ),
        sa.CheckConstraint("horizon_minutes > 0", name="research_reference_horizon_positive"),
        sa.CheckConstraint(
            "status in ('eligible', 'insufficient_data', 'excluded')",
            name="research_reference_status",
        ),
    )
    op.create_index(
        "ix_research_refs_workspace_observation",
        "research_experiment_outcome_refs",
        ["workspace_id", "observation_id"],
    )
    for table in ("research_experiment_observations", "research_experiment_outcome_refs"):
        op.execute(
            f"create trigger immutable_research before update on {table} for each row execute function reject_market_research_update()"
        )
    op.execute("""create function protect_research_experiment() returns trigger language plpgsql as $$
    begin
      if OLD.research_identity is not null then
        if NEW.filters_json is distinct from OLD.filters_json or
           NEW.research_identity is distinct from OLD.research_identity or
           NEW.workspace_id is distinct from OLD.workspace_id or
           NEW.name is distinct from OLD.name or
           NEW.experiment_version is distinct from OLD.experiment_version or
           NEW.cohort_dimensions_json is distinct from OLD.cohort_dimensions_json or
           NEW.horizons_json is distinct from OLD.horizons_json or
           NEW.minimum_sample_size is distinct from OLD.minimum_sample_size or
           NEW.created_at is distinct from OLD.created_at then
          raise exception 'Research dataset configuration is immutable';
        end if;
        if OLD.status in ('completed', 'completed_with_warnings', 'cancelled') then
          raise exception 'Terminal research experiments are immutable';
        end if;
      end if;
      return NEW;
    end; $$""")
    op.execute(
        "create trigger protect_research_experiment before update on backtest_experiment_runs for each row execute function protect_research_experiment()"
    )
    op.execute("""create function protect_research_membership_insert() returns trigger language plpgsql as $$
    declare parent_status text;
    begin
      if TG_TABLE_NAME = 'research_experiment_observations' then
        select status into parent_status from backtest_experiment_runs
        where id = NEW.experiment_id and workspace_id = NEW.workspace_id;
      else
        select r.status into parent_status from backtest_experiment_runs r
        join research_experiment_observations o on o.experiment_id = r.id and o.workspace_id = r.workspace_id
        where o.id = NEW.observation_id and o.workspace_id = NEW.workspace_id;
      end if;
      if parent_status is distinct from 'running' then
        raise exception 'Research membership can only be added to running experiments';
      end if;
      return NEW;
    end; $$""")
    for table in ("research_experiment_observations", "research_experiment_outcome_refs"):
        op.execute(
            f"create trigger protect_research_membership_insert before insert on {table} for each row execute function protect_research_membership_insert()"
        )


def downgrade() -> None:
    op.execute("drop trigger protect_research_experiment on backtest_experiment_runs")
    op.execute("drop function protect_research_experiment()")
    op.drop_table("research_experiment_outcome_refs")
    op.drop_table("research_experiment_observations")
    op.execute("drop function protect_research_membership_insert()")
    op.execute("delete from backtest_experiment_runs where research_identity is not null")
    op.execute(
        "delete from job_queue_events where job_id in (select id from job_queue_items where job_type = 'research.replay')"
    )
    op.execute("delete from job_queue_items where job_type = 'research.replay'")
    op.execute("delete from job_queue_definitions where job_type = 'research.replay'")
    job_constraints(PREVIOUS_TYPES)
    status_constraint("'pending', 'completed', 'completed_with_warnings', 'failed'")
    op.drop_constraint("uq_research_outcome_workspace", "market_research_outcomes", type_="unique")
    op.drop_constraint("uq_backtest_run_workspace", "backtest_experiment_runs", type_="unique")
    op.drop_constraint("uq_backtest_research_identity", "backtest_experiment_runs", type_="unique")
    op.drop_column("backtest_experiment_runs", "research_state_json")
    op.drop_column("backtest_experiment_runs", "research_identity")
