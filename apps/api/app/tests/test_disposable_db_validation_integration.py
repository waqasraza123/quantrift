from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.integration


CRITICAL_TABLES = {
    "native_chart_drawings",
    "historical_discovery_observations",
    "historical_discovery_runs",
    "historical_research_schedules",
    "native_indicator_profiles",
    "native_studio_preferences",
    "virtual_portfolios",
    "paper_simulation_runs",
    "paper_candle_references",
    "hypothetical_decisions",
    "simulated_transactions",
    "virtual_ledger_entries",
    "historical_portfolio_valuations",
    "paper_decision_reviews",
    "paper_simulation_commands",
    "workspaces",
    "users",
    "symbols",
    "data_sources",
    "import_batches",
    "candles",
    "live_feed_subscriptions",
    "live_feed_events",
    "analysis_runs",
    "feature_snapshots",
    "indicator_snapshots",
    "pattern_candidates",
    "strategy_profiles",
    "signals",
    "signal_confidence_components",
    "signal_evidence",
    "signal_risk_notes",
    "deterministic_explanations",
    "engine_versions",
    "market_research_snapshots",
    "market_research_outcomes",
    "research_experiment_observations",
    "research_experiment_outcome_refs",
    "research_conversations",
    "research_conversation_contexts",
    "research_conversation_messages",
    "research_conversation_calls",
    "research_conversation_events",
    "research_conversation_preferences",
    "research_conversation_summaries",
    "research_tool_executions",
    "futures_scan_runs",
    "research_assessments",
    "research_assessment_calls",
    "research_assessment_requests",
}


def test_alembic_has_single_head() -> None:
    api_root = Path(__file__).resolve().parents[2]
    alembic_config = Config(str(api_root / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(api_root / "alembic"))
    script = ScriptDirectory.from_config(alembic_config)

    assert script.get_heads() == ["202612082000_research_discovery"]


@pytest.mark.asyncio
async def test_migrated_test_database_is_at_head_and_has_critical_tables(
    db_session: AsyncSession,
) -> None:
    version_result = await db_session.execute(text("select version_num from alembic_version"))
    assert version_result.scalar_one() == "202612082000_research_discovery"

    table_result = await db_session.execute(
        text(
            "select table_name from information_schema.tables "
            "where table_schema = 'public' and table_type = 'BASE TABLE'"
        )
    )
    existing_tables = {str(row[0]) for row in table_result.all()}

    assert CRITICAL_TABLES.issubset(existing_tables)
