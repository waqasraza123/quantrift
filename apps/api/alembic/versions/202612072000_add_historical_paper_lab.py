from collections.abc import Sequence

from alembic import op

revision: str = "202612072000_paper_lab"
down_revision: str | Sequence[str] | None = "202612071600_research_copilot"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_TYPES = "'import.csv', 'import.json', 'provider_polling.fetch', 'scan.run', 'daily_workflow.run', 'outcome.evaluate', 'reasoning.generate', 'notification.deliver', 'read_model.rebuild', 'backfill.item', 'data_quality.run', 'retention.apply', 'llm.explain', 'report.build', 'equity_data.operation', 'trade_agent.suggest', 'billing.reconcile', 'research.replay', 'research.assess', 'research.chat'"


def queue_types(values: str) -> None:
    for table in ("job_queue_definitions", "job_queue_items"):
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT {table}_job_type_allowed")
        op.execute(
            f"ALTER TABLE {table} ADD CONSTRAINT {table}_job_type_allowed CHECK (job_type IN ({values}))"
        )


def artifact(table: str, short: str, columns: str) -> None:
    op.execute(f"""CREATE TABLE {table} (
      id UUID PRIMARY KEY, workspace_id UUID NOT NULL, run_id UUID NOT NULL,
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(), {columns},
      CONSTRAINT uq_{short}_scope UNIQUE(id,workspace_id),
      FOREIGN KEY(run_id,workspace_id) REFERENCES paper_simulation_runs(id,workspace_id) ON DELETE RESTRICT
    )""")


def upgrade() -> None:
    queue_types(PREVIOUS_TYPES + ", 'simulation.replay'")
    op.execute("""CREATE TABLE virtual_portfolios (
      id UUID PRIMARY KEY, workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
      user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
      request_id UUID NOT NULL, identity_key VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL,
      starting_balance NUMERIC(38,18) NOT NULL, currency VARCHAR(16) NOT NULL,
      archived_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CONSTRAINT uq_virtual_portfolio_scope UNIQUE(id,workspace_id),
      CONSTRAINT uq_virtual_portfolio_request UNIQUE(workspace_id,user_id,request_id),
      CONSTRAINT paper_starting_funds CHECK(starting_balance>0 AND starting_balance<=1000000000000 AND currency='USDT')
    )""")
    op.execute(
        "CREATE INDEX ix_virtual_portfolio_owner ON virtual_portfolios(workspace_id,user_id,created_at)"
    )
    op.execute("""CREATE TABLE paper_simulation_runs (
      id UUID PRIMARY KEY, workspace_id UUID NOT NULL, portfolio_id UUID NOT NULL,
      previous_run_id UUID, request_id UUID NOT NULL, identity_key VARCHAR(64) NOT NULL,
      configuration_json JSONB NOT NULL, series_json JSONB NOT NULL, status VARCHAR(24) NOT NULL,
      replay_at TIMESTAMPTZ NOT NULL, target_at TIMESTAMPTZ, prepared_count INTEGER NOT NULL DEFAULT 0,
      next_decision INTEGER NOT NULL DEFAULT 0, dataset_hash VARCHAR(64) NOT NULL,
      cash NUMERIC(38,18) NOT NULL, account_json JSONB NOT NULL, performance_json JSONB,
      job_id UUID, deadline_at TIMESTAMPTZ, error_code VARCHAR(80), error_message TEXT,
      completed_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CONSTRAINT uq_paper_run_scope UNIQUE(id,workspace_id),
      CONSTRAINT uq_paper_run_request UNIQUE(portfolio_id,request_id),
      FOREIGN KEY(portfolio_id,workspace_id) REFERENCES virtual_portfolios(id,workspace_id) ON DELETE RESTRICT,
      FOREIGN KEY(previous_run_id,workspace_id) REFERENCES paper_simulation_runs(id,workspace_id),
      CONSTRAINT paper_cash_nonnegative CHECK(cash>=0 AND cash<=10000000000000000),
      CONSTRAINT paper_run_status CHECK(status IN ('preparing','paused','running','incomplete','completed','cancelled','failed'))
    )""")
    op.execute(
        "CREATE INDEX ix_paper_runs_portfolio ON paper_simulation_runs(portfolio_id,created_at)"
    )
    op.execute(
        "CREATE INDEX ix_paper_runs_workspace_status ON paper_simulation_runs(workspace_id,status)"
    )
    op.execute(
        "CREATE INDEX ix_paper_runs_status_deadline ON paper_simulation_runs(status,deadline_at)"
    )
    artifact(
        "paper_candle_references",
        "paper_candle",
        """
      symbol_id UUID NOT NULL REFERENCES symbols(id), candle_id UUID NOT NULL REFERENCES candles(id) ON DELETE RESTRICT,
      timestamp TIMESTAMPTZ NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      CONSTRAINT uq_paper_candle_identity UNIQUE(run_id,symbol_id,timestamp)
    """,
    )
    op.execute("CREATE INDEX ix_paper_candles_clock ON paper_candle_references(run_id,timestamp)")
    artifact(
        "hypothetical_decisions",
        "paper_decision",
        """
      request_id UUID NOT NULL, identity_key VARCHAR(64) NOT NULL, ordinal INTEGER NOT NULL,
      symbol_id UUID NOT NULL REFERENCES symbols(id), decision_at TIMESTAMPTZ NOT NULL,
      eligible_at TIMESTAMPTZ NOT NULL, side VARCHAR(16) NOT NULL, quantity NUMERIC(38,18) NOT NULL,
      reasoning TEXT NOT NULL, evidence_json JSONB NOT NULL, snapshot_id UUID, assessment_id UUID, experiment_id UUID,
      paper_plan_id UUID REFERENCES trade_agent_plans(id), journal_entry_id UUID NOT NULL REFERENCES journal_entries(id) ON DELETE RESTRICT,
      correction_of UUID, status VARCHAR(24) NOT NULL, error_code VARCHAR(80),
      CONSTRAINT uq_paper_decision_request UNIQUE(run_id,request_id),
      CONSTRAINT uq_paper_decision_order UNIQUE(run_id,ordinal),
      CONSTRAINT uq_paper_decision_correction UNIQUE(correction_of),
      FOREIGN KEY(snapshot_id,workspace_id) REFERENCES market_research_snapshots(id,workspace_id),
      FOREIGN KEY(assessment_id,workspace_id) REFERENCES research_assessments(id,workspace_id),
      FOREIGN KEY(experiment_id,workspace_id) REFERENCES backtest_experiment_runs(id,workspace_id),
      FOREIGN KEY(correction_of,workspace_id) REFERENCES hypothetical_decisions(id,workspace_id),
      CONSTRAINT paper_decision_valid CHECK(quantity>0 AND side IN ('acquire','dispose') AND status IN ('pending','applied','rejected','cancelled'))
    """,
    )
    op.execute(
        "CREATE INDEX ix_paper_decisions_pending ON hypothetical_decisions(run_id,status,eligible_at)"
    )
    artifact(
        "simulated_transactions",
        "paper_transaction",
        """
      decision_id UUID NOT NULL, accounting_at TIMESTAMPTZ NOT NULL,
      candle_id UUID NOT NULL REFERENCES candles(id) ON DELETE RESTRICT,
      quantity NUMERIC(38,18) NOT NULL, simulated_price NUMERIC(38,18) NOT NULL,
      gross_value NUMERIC(38,18) NOT NULL, fee NUMERIC(38,18) NOT NULL, fixed_cost NUMERIC(38,18) NOT NULL,
      price_adjustment NUMERIC(38,18) NOT NULL, total_cost NUMERIC(38,18) NOT NULL,
      cash_delta NUMERIC(38,18) NOT NULL, realized NUMERIC(38,18), details_json JSONB NOT NULL,
      CONSTRAINT uq_paper_transaction_decision UNIQUE(decision_id),
      FOREIGN KEY(decision_id,workspace_id) REFERENCES hypothetical_decisions(id,workspace_id)
    """,
    )
    op.execute(
        "CREATE INDEX ix_paper_transactions_run_clock ON simulated_transactions(run_id,accounting_at)"
    )
    artifact(
        "virtual_ledger_entries",
        "paper_ledger",
        """
      transaction_id UUID, identity_key VARCHAR(100) NOT NULL, ordinal INTEGER NOT NULL,
      accounting_at TIMESTAMPTZ NOT NULL, kind VARCHAR(32) NOT NULL,
      cash_delta NUMERIC(38,18) NOT NULL, quantity_delta NUMERIC(38,18) NOT NULL, balance NUMERIC(38,18) NOT NULL,
      CONSTRAINT uq_paper_ledger_identity UNIQUE(run_id,identity_key),
      CONSTRAINT uq_paper_ledger_order UNIQUE(run_id,ordinal),
      CONSTRAINT paper_ledger_cash CHECK(balance>=0 AND balance<=10000000000000000),
      FOREIGN KEY(transaction_id,workspace_id) REFERENCES simulated_transactions(id,workspace_id)
    """,
    )
    op.execute("CREATE INDEX ix_paper_ledger_clock ON virtual_ledger_entries(run_id,ordinal)")
    artifact(
        "historical_portfolio_valuations",
        "paper_valuation",
        """
      at TIMESTAMPTZ NOT NULL, complete BOOLEAN NOT NULL, equity NUMERIC(38,18),
      input_hash VARCHAR(64) NOT NULL, result_json JSONB NOT NULL,
      CONSTRAINT uq_paper_valuation_identity UNIQUE(run_id,at,complete)
    """,
    )
    op.execute(
        "CREATE INDEX ix_paper_valuations_clock ON historical_portfolio_valuations(run_id,at)"
    )
    artifact(
        "paper_decision_reviews",
        "paper_review",
        """
      decision_id UUID NOT NULL, request_id UUID NOT NULL, identity_key VARCHAR(64) NOT NULL,
      available_at TIMESTAMPTZ NOT NULL, outcome_id UUID, later_snapshot_id UUID,
      result_json JSONB NOT NULL, journal_review_id UUID NOT NULL REFERENCES journal_entry_reviews(id) ON DELETE RESTRICT,
      CONSTRAINT uq_paper_review_request UNIQUE(run_id,request_id),
      FOREIGN KEY(decision_id,workspace_id) REFERENCES hypothetical_decisions(id,workspace_id),
      FOREIGN KEY(outcome_id,workspace_id) REFERENCES market_research_outcomes(id,workspace_id),
      FOREIGN KEY(later_snapshot_id,workspace_id) REFERENCES market_research_snapshots(id,workspace_id)
    """,
    )
    artifact(
        "paper_simulation_commands",
        "paper_command",
        """
      request_id UUID NOT NULL, identity_key VARCHAR(64) NOT NULL, action VARCHAR(24) NOT NULL, result_json JSONB NOT NULL,
      CONSTRAINT uq_paper_command_request UNIQUE(run_id,request_id)
    """,
    )
    op.execute("""CREATE FUNCTION reject_paper_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN RAISE EXCEPTION 'Historical virtual accounting and audit artifacts are immutable'; END $$""")
    for table in (
        "paper_candle_references",
        "simulated_transactions",
        "virtual_ledger_entries",
        "historical_portfolio_valuations",
        "paper_decision_reviews",
        "paper_simulation_commands",
    ):
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_paper_mutation()"
        )
    op.execute("""CREATE FUNCTION protect_paper_run() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Archive virtual portfolios; retain historical run versions'; END IF;
      IF OLD.status IN ('completed','cancelled','failed') THEN RAISE EXCEPTION 'Completed simulation version is immutable'; END IF;
      IF (NEW.workspace_id,NEW.portfolio_id,NEW.previous_run_id,NEW.request_id,NEW.identity_key,NEW.configuration_json,NEW.series_json) IS DISTINCT FROM (OLD.workspace_id,OLD.portfolio_id,OLD.previous_run_id,OLD.request_id,OLD.identity_key,OLD.configuration_json,OLD.series_json) THEN RAISE EXCEPTION 'Simulation configuration and source identity are immutable'; END IF;
      IF NEW.replay_at<OLD.replay_at OR NEW.replay_at>(NEW.configuration_json->>'end_at')::timestamptz OR NEW.cash IS DISTINCT FROM (NEW.account_json->>'cash')::numeric THEN RAISE EXCEPTION 'Invalid historical clock or virtual cash checkpoint'; END IF;
      IF EXISTS (SELECT 1 FROM jsonb_each(NEW.account_json->'positions') p WHERE (p.value->>'quantity')::numeric<0 OR (p.value->>'basis')::numeric<0) THEN RAISE EXCEPTION 'Virtual holdings cannot be negative'; END IF;
      IF OLD.status<>'preparing' AND (NEW.prepared_count,NEW.dataset_hash) IS DISTINCT FROM (OLD.prepared_count,OLD.dataset_hash) THEN RAISE EXCEPTION 'Only explicit dataset preparation can advance the manifest'; END IF;
      RETURN NEW; END $$""")
    op.execute(
        "CREATE TRIGGER paper_run_protect BEFORE UPDATE OR DELETE ON paper_simulation_runs FOR EACH ROW EXECUTE FUNCTION protect_paper_run()"
    )
    op.execute("""CREATE FUNCTION protect_paper_decision() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Hypothetical decisions remain auditable'; END IF;
      IF OLD.status<>'pending' OR (to_jsonb(NEW)-ARRAY['status','error_code']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','error_code']) THEN RAISE EXCEPTION 'Original decision and processed results are immutable'; END IF;
      RETURN NEW; END $$""")
    op.execute(
        "CREATE TRIGGER paper_decision_protect BEFORE UPDATE OR DELETE ON hypothetical_decisions FOR EACH ROW EXECUTE FUNCTION protect_paper_decision()"
    )
    op.execute("""CREATE FUNCTION validate_paper_ledger() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE previous_balance numeric; previous_order integer; BEGIN
      IF NOT EXISTS(SELECT 1 FROM paper_simulation_runs WHERE id=NEW.run_id AND workspace_id=NEW.workspace_id AND status IN ('preparing','running')) THEN RAISE EXCEPTION 'Sealed or inactive simulation ledger cannot accept new events'; END IF;
      SELECT balance,ordinal INTO previous_balance,previous_order FROM virtual_ledger_entries WHERE run_id=NEW.run_id ORDER BY ordinal DESC LIMIT 1;
      IF NEW.ordinal<>COALESCE(previous_order+1,0) OR NEW.balance<>COALESCE(previous_balance,0)+NEW.cash_delta THEN RAISE EXCEPTION 'Virtual ledger sequence or balance mismatch'; END IF;
      IF NEW.transaction_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM simulated_transactions t WHERE t.id=NEW.transaction_id AND t.run_id=NEW.run_id AND t.workspace_id=NEW.workspace_id) THEN RAISE EXCEPTION 'Virtual ledger origin scope mismatch'; END IF;
      IF previous_order IS NULL AND (NEW.kind<>'starting_funds' OR NEW.transaction_id IS NOT NULL OR NEW.quantity_delta<>0 OR NEW.cash_delta<>(SELECT (configuration_json->>'starting_balance')::numeric FROM paper_simulation_runs WHERE id=NEW.run_id)) THEN RAISE EXCEPTION 'Invalid opening virtual funds'; END IF;
      RETURN NEW; END $$""")
    op.execute(
        "CREATE TRIGGER paper_ledger_validate BEFORE INSERT ON virtual_ledger_entries FOR EACH ROW EXECUTE FUNCTION validate_paper_ledger()"
    )
    op.execute("""CREATE FUNCTION validate_paper_origin() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE r paper_simulation_runs; d hypothetical_decisions; BEGIN
      SELECT * INTO r FROM paper_simulation_runs WHERE id=NEW.run_id AND workspace_id=NEW.workspace_id;
      IF r.id IS NULL THEN RAISE EXCEPTION 'Simulation origin is outside the workspace'; END IF;
      IF TG_TABLE_NAME='paper_candle_references' THEN
        IF r.status<>'preparing' THEN RAISE EXCEPTION 'Dataset references can only be appended during explicit preparation'; END IF;
      ELSIF TG_TABLE_NAME='historical_portfolio_valuations' THEN
        IF r.status NOT IN ('preparing','running','incomplete') THEN RAISE EXCEPTION 'Sealed or paused simulation valuations cannot be extended'; END IF;
      ELSIF TG_TABLE_NAME='hypothetical_decisions' THEN
        IF r.status<>'paused' OR NEW.decision_at<>r.replay_at OR NEW.eligible_at<=NEW.decision_at OR NEW.eligible_at>(r.configuration_json->>'end_at')::timestamptz THEN RAISE EXCEPTION 'Decision clock is unavailable'; END IF;
        IF NOT EXISTS(SELECT 1 FROM journal_entries j JOIN virtual_portfolios p ON p.id=r.portfolio_id WHERE j.id=NEW.journal_entry_id AND j.workspace_id=NEW.workspace_id AND j.user_id=p.user_id) THEN RAISE EXCEPTION 'Original journal scope differs from portfolio owner'; END IF;
        IF NEW.paper_plan_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM trade_agent_plans WHERE id=NEW.paper_plan_id AND workspace_id=NEW.workspace_id) THEN RAISE EXCEPTION 'Paper plan scope mismatch'; END IF;
      ELSIF TG_TABLE_NAME='simulated_transactions' THEN
        SELECT * INTO d FROM hypothetical_decisions WHERE id=NEW.decision_id AND workspace_id=NEW.workspace_id;
        IF r.status<>'running' OR d.run_id IS DISTINCT FROM NEW.run_id OR d.status<>'pending' OR NEW.accounting_at<>d.eligible_at OR NEW.quantity<>d.quantity OR NEW.simulated_price<=0 OR NEW.gross_value<0 OR NEW.fee<0 OR NEW.fixed_cost<0 OR NEW.price_adjustment<0 OR NEW.total_cost<>NEW.fee+NEW.fixed_cost+NEW.price_adjustment THEN RAISE EXCEPTION 'Invalid virtual transaction origin, clock or costs'; END IF;
        IF NEW.cash_delta<>(CASE WHEN d.side='acquire' THEN -NEW.gross_value ELSE NEW.gross_value END)-NEW.fee-NEW.fixed_cost THEN RAISE EXCEPTION 'Virtual transaction net cash mismatch'; END IF;
      ELSIF TG_TABLE_NAME='paper_decision_reviews' THEN
        SELECT * INTO d FROM hypothetical_decisions WHERE id=NEW.decision_id AND workspace_id=NEW.workspace_id;
        IF d.run_id IS DISTINCT FROM NEW.run_id OR r.status<>'completed' OR NOT EXISTS(SELECT 1 FROM journal_entry_reviews j WHERE j.id=NEW.journal_review_id AND j.workspace_id=NEW.workspace_id AND j.journal_entry_id=d.journal_entry_id) THEN RAISE EXCEPTION 'Retrospective review origin mismatch'; END IF;
      END IF;
      RETURN NEW; END $$""")
    for table in (
        "paper_candle_references",
        "historical_portfolio_valuations",
        "hypothetical_decisions",
        "simulated_transactions",
        "paper_decision_reviews",
    ):
        op.execute(
            f"CREATE TRIGGER {table}_origin BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION validate_paper_origin()"
        )
    op.execute("""CREATE FUNCTION validate_paper_checkpoint() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE r paper_simulation_runs; latest numeric; BEGIN
      SELECT * INTO r FROM paper_simulation_runs WHERE id=NEW.id;
      SELECT balance INTO latest FROM virtual_ledger_entries WHERE run_id=r.id ORDER BY ordinal DESC LIMIT 1;
      IF latest IS NULL AND (r.replay_at<>(r.configuration_json->>'start_at')::timestamptz OR r.cash<>(r.configuration_json->>'starting_balance')::numeric OR r.account_json->'positions'<>'{}'::jsonb) THEN RAISE EXCEPTION 'Virtual opening funds are missing'; END IF;
      IF latest IS NOT NULL AND latest<>r.cash THEN RAISE EXCEPTION 'Virtual checkpoint differs from its immutable ledger'; END IF;
      IF EXISTS(SELECT 1 FROM jsonb_each(r.account_json->'positions') p WHERE (p.value->>'quantity')::numeric<>COALESCE((SELECT SUM(l.quantity_delta) FROM virtual_ledger_entries l JOIN simulated_transactions t ON t.id=l.transaction_id JOIN hypothetical_decisions d ON d.id=t.decision_id WHERE l.run_id=r.id AND d.symbol_id::text=p.key),0)) THEN RAISE EXCEPTION 'Unbacked virtual holdings checkpoint'; END IF;
      IF EXISTS(SELECT t.id FROM simulated_transactions t LEFT JOIN virtual_ledger_entries l ON l.transaction_id=t.id WHERE t.run_id=r.id GROUP BY t.id,t.cash_delta HAVING COALESCE(SUM(l.cash_delta),0)<>t.cash_delta) THEN RAISE EXCEPTION 'Transaction differs from its virtual ledger entries'; END IF;

      IF EXISTS(SELECT 1 FROM virtual_ledger_entries l JOIN simulated_transactions t ON t.id=l.transaction_id JOIN hypothetical_decisions d ON d.id=t.decision_id WHERE l.run_id=r.id GROUP BY d.symbol_id HAVING SUM(l.quantity_delta)<>COALESCE((r.account_json->'positions'->d.symbol_id::text->>'quantity')::numeric,0)) THEN RAISE EXCEPTION 'Virtual holdings differ from ledger quantities'; END IF;
      RETURN NEW; END $$""")
    op.execute(
        "CREATE CONSTRAINT TRIGGER paper_checkpoint_validate AFTER INSERT OR UPDATE ON paper_simulation_runs DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION validate_paper_checkpoint()"
    )
    op.execute("""CREATE FUNCTION protect_paper_journal() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_TABLE_NAME='journal_entries' AND EXISTS(SELECT 1 FROM hypothetical_decisions WHERE journal_entry_id=OLD.id) THEN RAISE EXCEPTION 'Original simulation notes are immutable; append a retrospective review'; END IF;
      IF TG_TABLE_NAME='journal_entry_reviews' AND EXISTS(SELECT 1 FROM paper_decision_reviews WHERE journal_review_id=OLD.id) THEN RAISE EXCEPTION 'Saved simulation reflection is immutable'; END IF;
      IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW; END $$""")
    for table in ("journal_entries", "journal_entry_reviews"):
        op.execute(
            f"CREATE TRIGGER {table}_paper_protect BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION protect_paper_journal()"
        )
    op.execute("""CREATE FUNCTION protect_virtual_portfolio() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='DELETE' OR (to_jsonb(NEW)-'archived_at') IS DISTINCT FROM (to_jsonb(OLD)-'archived_at') THEN RAISE EXCEPTION 'Virtual starting funds and owner are immutable'; END IF; RETURN NEW; END $$""")
    op.execute(
        "CREATE TRIGGER virtual_portfolio_protect BEFORE UPDATE OR DELETE ON virtual_portfolios FOR EACH ROW EXECUTE FUNCTION protect_virtual_portfolio()"
    )


def downgrade() -> None:
    for table in ("journal_entries", "journal_entry_reviews"):
        op.execute(f"DROP TRIGGER {table}_paper_protect ON {table}")
    for table in (
        "paper_simulation_commands",
        "paper_decision_reviews",
        "historical_portfolio_valuations",
        "virtual_ledger_entries",
        "simulated_transactions",
        "hypothetical_decisions",
        "paper_candle_references",
        "paper_simulation_runs",
        "virtual_portfolios",
    ):
        op.execute(f"DROP TABLE {table} CASCADE")
    for function in (
        "reject_paper_mutation",
        "protect_paper_run",
        "protect_paper_decision",
        "validate_paper_ledger",
        "validate_paper_checkpoint",
        "protect_paper_journal",
        "protect_virtual_portfolio",
        "validate_paper_origin",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {function}()")
    op.execute(
        "DELETE FROM job_queue_events WHERE job_id IN (SELECT id FROM job_queue_items WHERE job_type='simulation.replay')"
    )
    op.execute("DELETE FROM job_queue_items WHERE job_type='simulation.replay'")
    op.execute("DELETE FROM job_queue_definitions WHERE job_type='simulation.replay'")
    queue_types(PREVIOUS_TYPES)
