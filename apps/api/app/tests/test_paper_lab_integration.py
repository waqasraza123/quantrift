from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.execution import AssessmentStopped
from app.modules.candles.models import Candle
from app.modules.data_sources.models import DataSource
from app.modules.job_queue.service import JobQueueService
from app.modules.paper_lab.jobs import handle_paper_replay, reconcile_paper_jobs
from app.modules.paper_lab.models import (
    HistoricalValuation,
    HypotheticalDecision,
    PaperCandleReference,
    PaperSimulationRun,
    SimulatedTransaction,
    VirtualLedgerEntry,
)
from app.modules.paper_lab.reading import compare_runs, export_page, run_read
from app.modules.paper_lab.replay import advance_batch
from app.modules.paper_lab.research import record_decision, review_decision
from app.modules.paper_lab.schemas import (
    Command,
    Costs,
    DecisionCreate,
    PortfolioCreate,
    ReviewCreate,
    RunCreate,
    Series,
)
from app.modules.paper_lab.service import PaperLabService
from app.modules.paper_lab.copilot import SimulationResearchReader
from app.modules.research_copilot.schemas import (
    ContextSelection,
    ResolvedContext,
    ToolArguments,
    ToolName,
    ToolRequest,
)
from app.modules.symbols.models import Symbol
from app.modules.trading_journal.models import JournalEntry, JournalEntryReview
from app.modules.users.models import User
from app.tests.unit.test_paper_lab import AT, FREE

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(scope="session", autouse=True)
def disposable_paper_database(test_database_url):
    target = urlsplit(test_database_url)
    if (
        target.hostname not in {"localhost", "127.0.0.1", "postgres"}
        or "test" not in target.path.lower()
    ):
        pytest.fail("Paper Lab integration requires disposable local PostgreSQL")


@pytest.fixture
async def paper(db_session, workspace, user):
    symbol = Symbol(
        symbol=f"P{uuid4().hex[:8].upper()}USDT",
        display_name="Synthetic Spot",
        market_type="crypto",
        base_asset="SYNTHETIC",
        quote_asset="USDT",
        is_active=True,
        price_precision=10,
        quantity_precision=10,
    )
    source = DataSource(
        workspace_id=workspace.id,
        name="Synthetic historical Spot source",
        provider="fixture",
        source_type="json_import",
        status="active",
        config_json={"market_type": "spot"},
    )
    db_session.add_all([symbol, source])
    await db_session.flush()
    for index, close in enumerate([100, 110, 90, 120]):
        db_session.add(
            Candle(
                workspace_id=workspace.id,
                symbol_id=symbol.id,
                source_id=source.id,
                timeframe="5m",
                timestamp=AT + timedelta(minutes=5 * (index - 1)),
                open=Decimal(close),
                high=Decimal(close + 5),
                low=Decimal(close - 5),
                close=Decimal(close),
                volume=Decimal(100),
                is_final=True,
            )
        )
    await db_session.flush()
    settings = Settings(
        _env_file=None, paper_lab_enabled=True, billing_enabled=False, paper_lab_batch_size=2
    )
    service = PaperLabService(db_session, settings, workspace.id, user.id)
    portfolio = await service.create_portfolio(
        PortfolioCreate(request_id=uuid4(), name="Virtual only", starting_balance=Decimal(1000))
    )
    request = RunCreate(
        request_id=uuid4(),
        start_at=AT,
        end_at=AT + timedelta(minutes=15),
        series=(Series(symbol_id=symbol.id, source_id=source.id),),
        costs=FREE,
    )
    run = await service.create_run(portfolio.id, request)
    return service, portfolio, run, request, symbol, source


async def worker(paper):
    service, _, run, _, _, _ = paper
    await service.session.commit()
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "paper_simulations", "paper-test-worker", 1
    )
    assert len(jobs) == 1 and jobs[0].id == run.job_id
    result = await handle_paper_replay(jobs[0], service.session, settings=service.settings)
    await service.session.refresh(run)
    return result


async def advance(paper, steps=1):
    service, _, run, _, _, _ = paper
    await service.command(
        run.id,
        Command(request_id=uuid4(), expected_clock=run.replay_at, action="advance", steps=steps),
    )
    return await worker(paper)


async def decision(paper, side="acquire", quantity="2", **fields):
    service, _, run, _, symbol, _ = paper
    return await record_decision(
        service,
        run.id,
        DecisionCreate(
            request_id=uuid4(),
            expected_clock=run.replay_at,
            symbol_id=symbol.id,
            side=side,
            quantity=Decimal(quantity),
            reasoning="Original hypothesis is uncertain; this is a manual virtual exercise.",
            **fields,
        ),
    )


async def test_portfolio_starting_cash_and_dataset_prepare_are_idempotent(paper):
    service, portfolio, run, request, _, _ = paper
    assert (await service.create_run(portfolio.id, request)).id == run.id
    await worker(paper)
    assert run.status == "paused" and run.prepared_count == 4 and run.cash == 1000
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(PaperCandleReference)
            .where(PaperCandleReference.run_id == run.id)
        )
        == 4
    )
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(VirtualLedgerEntry)
            .where(VirtualLedgerEntry.run_id == run.id)
        )
        == 1
    )
    assert (await run_read(service, run)).valuation.equity == 1000


async def test_next_finalized_close_is_unknown_until_clock_advances(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    original = await decision(paper)
    assert original.decision_at == AT and original.eligible_at == AT + timedelta(minutes=5)
    assert await service.session.scalar(select(func.count()).select_from(SimulatedTransaction)) == 0
    assert run.cash == 1000
    await advance(paper)
    transaction = await service.session.scalar(
        select(SimulatedTransaction).where(SimulatedTransaction.decision_id == original.id)
    )
    assert transaction.simulated_price == 110 and transaction.accounting_at == original.eligible_at
    assert run.cash == 780


async def test_end_to_end_disposal_performance_baseline_and_journal(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    first = await decision(paper)
    await advance(paper)
    second = await decision(paper, "dispose", "1")
    await advance(paper, 2)
    assert run.status == "completed" and run.cash == 870
    assert Decimal(run.performance_json["endingEquity"]) == 990
    assert Decimal(run.performance_json["netReturnPercent"]) == -1
    assert run.performance_json["negativeDisposals"] == 1
    assert (await compare_runs(service, run, None))[
        "differencePercentagePoints"
    ] == run.performance_json["netReturnPercent"]
    journal = await service.session.get(JournalEntry, first.journal_entry_id)
    assert journal.user_notes == first.reasoning and journal.metadata_json["simulated"] is True
    review = await review_decision(
        service,
        run.id,
        second.id,
        ReviewCreate(
            request_id=uuid4(),
            reflection="A virtual loss does not falsify an original observation.",
            hypothesis_status="inconclusive",
        ),
    )
    assert (
        await service.session.get(JournalEntryReview, review.journal_review_id)
    ).reflection_notes == review.result_json["reflection"]
    assert (
        review.result_json["classificationAuthority"]
        == "user_authored_reflection_not_deterministic_truth"
    )
    await service.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


async def test_duplicate_decision_and_command_never_repeat_accounting(paper):
    service, _, run, _, symbol, _ = paper
    await worker(paper)
    request = DecisionCreate(
        request_id=uuid4(),
        expected_clock=run.replay_at,
        symbol_id=symbol.id,
        side="acquire",
        quantity=Decimal(1),
        reasoning="Explicit manual hypothesis.",
    )
    first = await record_decision(service, run.id, request)
    assert (await record_decision(service, run.id, request)).id == first.id
    command = Command(request_id=uuid4(), expected_clock=run.replay_at, action="advance")
    accepted = await service.command(run.id, command)
    assert (await service.command(run.id, command)).id == accepted.id
    await worker(paper)
    assert (await service.command(run.id, command)).id == accepted.id
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(SimulatedTransaction)
            .where(SimulatedTransaction.run_id == run.id)
        )
        == 1
    )
    assert run.cash == 890


async def test_rejected_quantities_do_not_mutate_balances(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    oversized = await decision(paper, quantity="100")
    naked = await decision(paper, "dispose", "1")
    await advance(paper)
    await service.session.refresh(oversized)
    await service.session.refresh(naked)
    assert (
        oversized.error_code == "paper_insufficient_cash"
        and naked.error_code == "paper_insufficient_holdings"
    )
    assert run.cash == 1000 and not run.account_json["positions"]


async def test_out_of_clock_and_future_research_are_rejected(paper):
    service, _, run, _, symbol, _ = paper
    await worker(paper)
    with pytest.raises(AppError, match="historical clock"):
        await record_decision(
            service,
            run.id,
            DecisionCreate(
                request_id=uuid4(),
                expected_clock=run.replay_at + timedelta(minutes=5),
                symbol_id=symbol.id,
                side="acquire",
                quantity=Decimal(1),
                reasoning="Known only later.",
            ),
        )
    with pytest.raises(AppError, match="snapshot"):
        await decision(paper, assessment_id=uuid4())


async def test_missing_history_suspends_preparation_and_resumes_checkpoint(paper):
    service, _, run, _, symbol, source = paper
    missing = await service.session.scalar(
        select(Candle).where(
            Candle.symbol_id == symbol.id, Candle.timestamp == AT + timedelta(minutes=10)
        )
    )
    missing.is_final = False
    await service.session.commit()
    await worker(paper)
    assert run.status == "incomplete" and run.prepared_count == 2
    assert await service.session.scalar(select(func.count()).select_from(SimulatedTransaction)) == 0
    missing.is_final = True
    await service.session.commit()
    await service.command(
        run.id, Command(request_id=uuid4(), action="prepare", expected_clock=run.replay_at)
    )
    await worker(paper)
    assert run.prepared_count == 4 and run.status == "paused"


async def test_changed_pinned_candles_suspend_replay_without_fake_values(paper):
    service, _, run, _, symbol, _ = paper
    await worker(paper)
    await decision(paper)
    candle = await service.session.scalar(
        select(Candle).where(Candle.symbol_id == symbol.id, Candle.timestamp == AT)
    )
    candle.close = 111
    await service.session.commit()
    await advance(paper)
    assert run.status == "incomplete" and run.replay_at == AT and run.cash == 1000
    point = await service.session.scalar(
        select(HistoricalValuation).where(
            HistoricalValuation.run_id == run.id, HistoricalValuation.complete.is_(False)
        )
    )
    assert point.equity is None and point.result_json["equity"] is None
    assert await service.session.scalar(select(func.count()).select_from(SimulatedTransaction)) == 0


async def test_atomic_batch_rollback_after_transaction_creation(paper, monkeypatch):
    service, _, run, _, _, _ = paper
    await worker(paper)
    original = await decision(paper)
    await service.session.commit()
    await service.command(
        run.id, Command(request_id=uuid4(), action="advance", expected_clock=run.replay_at)
    )
    await service.session.commit()

    def fail(*args):
        raise RuntimeError("Synthetic failure after accounting construction")

    monkeypatch.setattr("app.modules.paper_lab.replay.value_account", fail)
    with pytest.raises(RuntimeError):
        async with service.session.begin_nested():
            await advance_batch(service.session, run, 1)
    await service.session.refresh(run)
    await service.session.refresh(original)
    assert run.cash == 1000 and run.replay_at == AT and original.status == "pending"
    assert await service.session.scalar(select(func.count()).select_from(SimulatedTransaction)) == 0


async def test_restart_reuses_committed_clock_without_duplicate_virtual_transactions(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await service.command(
        run.id, Command(request_id=uuid4(), action="advance", expected_clock=run.replay_at, steps=3)
    )
    await service.session.commit()
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "paper_simulations", "paper-resume-worker", 1
    )
    async with service.session.begin_nested():
        await advance_batch(service.session, run, 1)
    await service.session.commit()
    await handle_paper_replay(jobs[0], service.session, settings=service.settings)
    assert run.status == "completed"
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(SimulatedTransaction)
            .where(SimulatedTransaction.run_id == run.id)
        )
        == 1
    )


async def test_pause_cancel_and_lease_theft_cannot_apply_virtual_events(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await service.command(
        run.id, Command(request_id=uuid4(), action="advance", expected_clock=run.replay_at)
    )
    await service.session.commit()
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "paper_simulations", "old-worker", 1
    )
    jobs[0].locked_until = utc_now() - timedelta(seconds=1)
    await service.session.commit()
    with pytest.raises(AssessmentStopped):
        await handle_paper_replay(jobs[0], service.session, settings=service.settings)
    await service.session.refresh(run)
    assert run.cash == 1000
    await service.command(
        run.id, Command(request_id=uuid4(), action="pause", expected_clock=run.replay_at)
    )
    await service.session.commit()
    assert run.status == "paused"
    await service.command(
        run.id, Command(request_id=uuid4(), action="cancel", expected_clock=run.replay_at)
    )
    await service.session.commit()
    assert run.status == "cancelled"


async def test_completed_accounting_original_decisions_and_journal_cannot_be_rewritten(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    original = await decision(paper)
    await advance(paper, 3)
    transaction = await service.session.scalar(
        select(SimulatedTransaction).where(SimulatedTransaction.run_id == run.id)
    )
    for model, identifier, values in [
        (PaperSimulationRun, run.id, {"cash": Decimal(999)}),
        (HypotheticalDecision, original.id, {"reasoning": "Retrospectively edited"}),
        (SimulatedTransaction, transaction.id, {"cash_delta": 0}),
        (JournalEntry, original.journal_entry_id, {"user_notes": "Retrospective overwrite"}),
    ]:
        with pytest.raises(DBAPIError):
            async with service.session.begin_nested():
                await service.session.execute(
                    update(model).where(model.id == identifier).values(**values)
                )


async def test_reset_is_new_version_and_baseline_rejects_different_costs(paper):
    service, portfolio, run, request, _, _ = paper
    await worker(paper)
    await advance(paper, 3)
    previous_hash = run.dataset_hash
    reset = await service.create_run(
        portfolio.id,
        request.model_copy(
            update={"request_id": uuid4(), "previous_run_id": run.id, "costs": Costs()}
        ),
    )
    assert reset.id != run.id and run.status == "completed" and run.dataset_hash == previous_hash
    changed = (service, portfolio, reset, request, paper[4], paper[5])
    await worker(changed)
    await advance(changed, 3)
    with pytest.raises(AppError, match="exact starting funds"):
        await compare_runs(service, run, reset.id)


async def test_owner_workspace_and_disabled_feature_are_enforced(paper):
    service, portfolio, run, request, _, _ = paper
    other = User(
        workspace_id=service.workspace_id,
        email=f"other-{uuid4()}@example.test",
        name="Other",
        role="user",
    )
    service.session.add(other)
    await service.session.flush()
    with pytest.raises(AppError, match="unavailable"):
        await PaperLabService(
            service.session, service.settings, service.workspace_id, other.id
        ).run(run.id)
    service.settings = service.settings.model_copy(update={"paper_lab_enabled": False})
    with pytest.raises(AppError, match="disabled"):
        await service.create_portfolio(
            PortfolioCreate(request_id=uuid4(), name="Disabled", starting_balance=Decimal(100))
        )
    assert (await service.portfolio(portfolio.id)).id == portfolio.id


async def test_exports_match_stored_authoritative_values(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await advance(paper, 3)
    page = await export_page(service, run, "transactions", 0, 100)
    original = await service.session.scalar(
        select(SimulatedTransaction).where(SimulatedTransaction.run_id == run.id)
    )
    assert Decimal(page["items"][0]["cashDelta"]) == original.cash_delta
    assert (
        page["datasetIdentity"] == run.dataset_hash
        and page["configuration"] == run.configuration_json
    )
    assert page["performance"] == run.performance_json


async def test_copilot_reads_completed_simulations_only_in_owned_retrospective_context(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await advance(paper, 3)
    cutoff = utc_now() + timedelta(seconds=1)
    selected = ResolvedContext(
        selection=ContextSelection(
            simulation_id=run.id, mode="retrospective", evidence_cutoff=cutoff
        ),
        workspace_id=service.workspace_id,
        symbol_id=None,
        source_id=None,
        symbol=None,
        exchange=None,
        market_type=None,
        observation_at=None,
        evidence_cutoff=cutoff,
        higher_timeframe=None,
        lower_timeframe=None,
        snapshot_engine_version=None,
        configuration_version=None,
    )
    result = await SimulationResearchReader(
        service.session, service.settings, selected, service.user_id
    ).invoke(ToolRequest(name=ToolName.SIMULATION, arguments=ToolArguments()))
    assert (
        result.status == "AVAILABLE"
        and "curve" not in result.evidence[0].payload["summary"]["performance"]
    )
    assert result.evidence[0].phase == "subsequent"


async def test_zero_volume_observation_does_not_fabricate_a_virtual_fill(paper):
    service, _, run, _, symbol, _ = paper
    row = await service.session.scalar(
        select(Candle).where(Candle.symbol_id == symbol.id, Candle.timestamp == AT)
    )
    row.volume = 0
    await service.session.commit()
    await worker(paper)
    original = await decision(paper)
    await advance(paper)
    await service.session.refresh(original)
    assert original.status == "rejected" and original.error_code == "paper_unresolved_liquidity"
    assert run.cash == 1000


async def test_pause_uses_current_checkpoint_even_when_observed_clock_has_advanced(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await advance(paper)
    await service.command(run.id, Command(request_id=uuid4(), action="pause", expected_clock=AT))
    assert run.status == "paused" and run.replay_at == AT + timedelta(minutes=5)


async def test_research_and_assessment_links_require_an_existing_eligible_snapshot(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    for links in (
        {"snapshot_id": uuid4()},
        {"assessment_id": uuid4()},
        {"experiment_id": uuid4()},
        {"supporting_evidence": ("invented",)},
    ):
        with pytest.raises(AppError):
            await decision(paper, **links)


async def test_explicit_offset_records_a_new_decision_without_rewriting_original(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    original = await decision(paper, quantity="1")
    await advance(paper)
    notes = original.reasoning
    offset = await decision(paper, "dispose", "1", correction_of=original.id)
    await advance(paper)
    await service.session.refresh(original)
    assert (
        original.reasoning == notes
        and original.status == "applied"
        and offset.correction_of == original.id
    )
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(SimulatedTransaction)
            .where(SimulatedTransaction.run_id == run.id)
        )
        == 2
    )


async def test_private_paper_journal_notes_do_not_leak_through_legacy_journal_reads(paper):
    from app.modules.trading_journal.service import TradingJournalService

    service, _, _, _, _, _ = paper
    await worker(paper)
    original = await decision(paper)
    owner = TradingJournalService(
        service.session,
        service.settings,
        actor_user_id=service.user_id,
        actor_workspace_id=service.workspace_id,
    )
    assert (
        await owner.get_journal_entry(original.journal_entry_id)
    ).user_notes == original.reasoning
    anonymous_internal = TradingJournalService(service.session, service.settings)
    with pytest.raises(AppError, match="not found"):
        await anonymous_internal.get_journal_entry(original.journal_entry_id)
    assert not await anonymous_internal.list_journal_entries(workspace_id=service.workspace_id)


async def test_native_api_preserves_clock_decimal_strings_and_private_journal_scope(
    paper, user, workspace
):
    from httpx import ASGITransport, AsyncClient
    from app.main import create_app
    from app.dependencies import database_session
    from app.modules.auth.dependencies import get_current_identity
    from app.modules.auth.identity import IdentityContext
    from app.modules.auth.schemas import IdentitySource

    service, portfolio, run, _, symbol, _ = paper
    await worker(paper)
    app = create_app(service.settings)

    async def database():
        yield service.session

    async def identity():
        return IdentityContext(source=IdentitySource.DEV, user=user, workspace=workspace)

    app.dependency_overrides[database_session] = database
    app.dependency_overrides[get_current_identity] = identity
    params = {"workspace_id": str(workspace.id)}
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.get(f"/paper-lab/runs/{run.id}", params=params)
        assert response.status_code == 200 and isinstance(response.json()["account"]["cash"], str)
        context = await client.get(
            f"/paper-lab/runs/{run.id}/context", params={**params, "symbol_id": str(symbol.id)}
        )
        assert context.status_code == 200 and len(context.json()["candles"]) == 1
        assert context.json()["candles"][0]["close"].startswith("100")
        assert (
            await client.get(f"/paper-lab/runs/{run.id}", params={"workspace_id": str(uuid4())})
        ).status_code == 403
        decision_response = await client.post(
            f"/paper-lab/runs/{run.id}/decisions",
            params=params,
            json={
                "requestId": str(uuid4()),
                "expectedClock": run.replay_at.isoformat(),
                "symbolId": str(symbol.id),
                "side": "acquire",
                "quantity": "1",
                "reasoning": "An explicitly manual virtual exercise.",
            },
        )
        assert decision_response.status_code == 201
        journal = await client.get(f"/journal-entries/{decision_response.json()['journalEntryId']}")
        assert (
            journal.status_code == 200
            and journal.json()["userNotes"] == "An explicitly manual virtual exercise."
        )
    app.dependency_overrides.clear()


async def test_exhausted_worker_lease_requires_explicit_checkpoint_resume(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await service.command(
        run.id, Command(request_id=uuid4(), action="advance", expected_clock=run.replay_at)
    )
    await service.session.commit()
    jobs = await JobQueueService(service.session, service.settings).claim_jobs(
        "paper_simulations", "exhausted-worker", 1
    )
    jobs[0].attempts = jobs[0].max_attempts
    jobs[0].locked_until = utc_now() - timedelta(seconds=1)
    await service.session.commit()
    await reconcile_paper_jobs(service.session, service.settings)
    await service.session.refresh(run)
    assert run.status == "incomplete" and run.job_id is None
    assert run.replay_at == AT and run.cash == 1000
    assert run.error_code == "paper_worker_interrupted"
    assert (
        await service.session.scalar(
            select(func.count())
            .select_from(SimulatedTransaction)
            .where(SimulatedTransaction.run_id == run.id)
        )
        == 0
    )


async def test_terminal_run_is_sealed_with_completion_metadata_in_one_update(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await advance(paper, 3)
    await service.session.refresh(run)
    assert run.status == "completed" and run.completed_at is not None
    assert run.job_id is None and run.performance_json is not None
    await service.session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    with pytest.raises(DBAPIError):
        async with service.session.begin_nested():
            await service.session.execute(
                update(PaperSimulationRun)
                .where(PaperSimulationRun.id == run.id)
                .values(job_id=uuid4())
            )


async def test_completed_ledger_and_valuations_reject_new_accounting_events(paper):
    service, _, run, _, _, _ = paper
    await worker(paper)
    await decision(paper)
    await advance(paper, 3)
    last = await service.session.scalar(
        select(func.max(VirtualLedgerEntry.ordinal)).where(VirtualLedgerEntry.run_id == run.id)
    )
    for artifact in (
        VirtualLedgerEntry(
            id=uuid4(),
            workspace_id=service.workspace_id,
            run_id=run.id,
            identity_key=str(uuid4()),
            ordinal=last + 1,
            accounting_at=run.replay_at,
            kind="fixed_cost",
            cash_delta=0,
            quantity_delta=0,
            balance=run.cash,
        ),
        HistoricalValuation(
            id=uuid4(),
            workspace_id=service.workspace_id,
            run_id=run.id,
            at=run.replay_at + timedelta(minutes=5),
            complete=False,
            equity=None,
            input_hash=run.dataset_hash,
            result_json={},
        ),
    ):
        with pytest.raises(DBAPIError):
            async with service.session.begin_nested():
                service.session.add(artifact)
                await service.session.flush()
