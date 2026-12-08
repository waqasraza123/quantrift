from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.ai_research.schemas import Claim, NumericClaim, EvidenceRecord
from app.modules.paper_lab.accounting import amount, performance, simulate, value_account
from app.modules.paper_lab.copilot import SimulationResearchReader
from app.modules.paper_lab.data import candle_identity
from app.modules.paper_lab.schemas import (
    Account,
    Costs,
    DecisionCreate,
    PortfolioCreate,
    Position,
    RunCreate,
    Series,
    Valuation,
)
from app.modules.research_copilot.gateway import ReadOnlyResearchGateway
from app.modules.research_copilot.schemas import (
    ContextSelection,
    ConversationalAnswer,
    ResolvedContext,
    SIMULATION_TOOLS,
    ToolArguments,
    ToolName,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.validation import validate_answer, build_citations

AT = datetime(2026, 5, 10, 10, 0, tzinfo=UTC)
D = Decimal
FREE = Costs(fee_percent=D(0), adjustment_bps=D(0))


def test_cash_acquisition_and_weighted_average_disposal_are_exact():
    first = simulate(Account(cash=D(1000)), "asset", "acquire", D(2), D(100), FREE)
    assert first.account.cash == D(800) and first.account.positions["asset"].basis == D(200)
    second = simulate(first.account, "asset", "dispose", D(1), D(120), FREE)
    assert second.account.cash == D(920) and second.realized == D(20)
    assert second.account.positions["asset"].basis == D(100)
    marked = value_account(second.account, AT, {"asset": D(110)})
    assert marked.equity == D(1030) and marked.unrealized == D(10)
    result = performance(second.account, D(1000), [marked])
    assert D(result["netReturnPercent"]) == D(3) and result["positiveDisposals"] == 1


def test_costs_are_not_free_and_adjustments_are_not_charged_twice():
    costs = Costs(fee_percent=D(1), fixed_cost=D(1), adjustment_bps=D(100))
    bought = simulate(Account(cash=D(1000)), "asset", "acquire", D(2), D(100), costs)
    assert bought.simulated_price == D(101) and bought.account.cash == D("794.98")
    assert bought.account.positions["asset"].basis == D("205.02")
    sold = simulate(bought.account, "asset", "dispose", D(1), D(120), costs)
    assert sold.simulated_price == D("118.8") and sold.cash_delta == D("116.612")
    assert sold.realized == D("14.102") and sold.account.costs == D("8.408")
    result = performance(
        sold.account, D(1000), [value_account(sold.account, AT, {"asset": D(110)})]
    )
    assert D(result["netReturnPercent"]) == D("2.1592")
    assert D(result["grossReturnPercent"]) == D(3)


def test_weighted_average_includes_multiple_acquisitions_and_rounding_residual():
    account = simulate(Account(cash=D(1000)), "a", "acquire", D(1), D(100), FREE).account
    account = simulate(account, "a", "acquire", D(2), D(110), FREE).account
    first = simulate(account, "a", "dispose", D(1), D(120), FREE)
    second = simulate(first.account, "a", "dispose", D(2), D(120), FREE)
    assert first.basis_removed + second.basis_removed == D(320)
    assert second.account.positions["a"].quantity == 0 and second.account.positions["a"].basis == 0
    assert second.account.realized == D(40)


@pytest.mark.parametrize(
    "side,quantity,cash,code",
    [
        ("acquire", "2", "100", "paper_insufficient_cash"),
        ("dispose", "2", "1000", "paper_insufficient_holdings"),
    ],
)
def test_cash_funding_and_held_quantity_limits(side, quantity, cash, code):
    with pytest.raises(AppError) as error:
        simulate(Account(cash=D(cash)), "asset", side, D(quantity), D(100), FREE)
    assert error.value.code == code


def test_transaction_fee_can_make_otherwise_affordable_acquisition_invalid():
    with pytest.raises(AppError, match="including simulated costs"):
        simulate(Account(cash=D(100)), "a", "acquire", D(1), D(100), Costs())


@pytest.mark.parametrize(
    "side,price,quantity",
    [
        ("short", "100", "1"),
        ("acquire", "0", "1"),
        ("dispose", "100", "-1"),
        ("acquire", "NaN", "1"),
    ],
)
def test_invalid_accounting_inputs_are_rejected(side, price, quantity):
    with pytest.raises(AppError):
        simulate(Account(cash=D(1000)), "a", side, D(quantity), D(price), FREE)


def test_decimal_calculations_do_not_depend_on_global_precision():
    def calculation():
        return simulate(
            Account(cash=D("12345.67890123")),
            "a",
            "acquire",
            D("0.123456789012"),
            D("123.4567890123"),
            Costs(),
        )

    expected = calculation()
    with localcontext() as context:
        context.prec = 6
        assert calculation() == expected


@pytest.mark.parametrize("value", [0.1, float("nan"), "-1", "100000000000000000000", "0.000000001"])
def test_starting_funds_reject_float_nonfinite_range_and_precision(value):
    with pytest.raises(ValidationError):
        PortfolioCreate(request_id=uuid4(), name="Virtual", starting_balance=value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("fee_percent", "-1"),
        ("fee_percent", "11"),
        ("fee_percent", 0.1),
        ("adjustment_bps", "1001"),
        ("fixed_cost", "-1"),
    ],
)
def test_cost_assumptions_have_explicit_bounds(field, value):
    with pytest.raises(ValidationError):
        Costs.model_validate({field: value})


def test_mixed_virtual_symbols_do_not_share_quantity_or_basis():
    initial = Account(cash=D(1000))
    a = simulate(initial, "a", "acquire", D(1), D(100), FREE).account
    b = simulate(a, "b", "acquire", D(2), D(200), FREE).account
    assert initial.cash == 1000 and not initial.positions
    assert a.positions["a"].basis == 100 and b.positions["b"].basis == 400
    with pytest.raises(AppError):
        simulate(b, "a", "dispose", D(2), D(100), FREE)


def test_missing_mark_makes_entire_equity_unknown_not_zero():
    account = Account(cash=D(100), positions={"a": Position(quantity=D(2), basis=D(200))})
    marked = value_account(account, AT, {})
    assert not marked.complete and marked.equity is None and marked.holdings_value is None
    assert marked.cash == 100 and marked.warnings
    result = performance(account, D(300), [marked])
    assert result["endingEquity"] is None and result["netReturnPercent"] is None
    assert result["maximumDrawdownPercent"] is None


def test_drawdown_uses_previous_peaks_not_only_starting_balance():
    points = [
        Valuation(
            at=AT + timedelta(minutes=i),
            complete=True,
            cash=D(value),
            holdings_value=D(0),
            equity=D(value),
            unrealized=D(0),
            holdings={},
            warnings=(),
        )
        for i, value in enumerate([1000, 1200, 900, 1100])
    ]
    result = performance(Account(cash=D(1100)), D(1000), points)
    assert D(result["maximumDrawdownPercent"]) == 25
    assert D(result["netReturnPercent"]) == 10


def test_neutral_disposals_and_empty_or_zero_denominators_are_explicit():
    account = simulate(Account(cash=D(1000)), "a", "acquire", D(1), D(100), FREE).account
    account = simulate(account, "a", "dispose", D(1), D(100), FREE).account
    assert account.neutral == 1 and account.positive == 0 and account.transactions == 2
    result = performance(account, D(0), [])
    assert result["netReturnPercent"] is None and result["maximumDrawdownPercent"] is None


def test_recovered_valuation_does_not_create_duplicate_curve_timestamps():
    valid = value_account(Account(cash=D(100)), AT, {})
    missing = valid.model_copy(update={"complete": False, "equity": None})
    result = performance(Account(cash=D(100)), D(100), [missing, valid])
    assert result["incompleteValuations"] == 1 and len(result["curve"]) == 1
    assert result["curve"][0]["complete"] is True


def test_replay_configuration_rejects_future_naive_unaligned_and_duplicate_symbols():
    series = Series(symbol_id=uuid4(), source_id=uuid4())
    for updates in (
        {"start_at": AT.replace(tzinfo=None)},
        {"end_at": AT - timedelta(minutes=5)},
        {"end_at": AT + timedelta(minutes=6)},
        {"series": (series, series)},
    ):
        with pytest.raises(ValidationError):
            RunCreate.model_validate(
                {
                    "request_id": uuid4(),
                    "start_at": AT,
                    "end_at": AT + timedelta(hours=1),
                    "series": (series,),
                    **updates,
                }
            )


def context(mode="as_of", simulation_id=None):
    cutoff = AT + timedelta(days=1)
    return ResolvedContext(
        selection=ContextSelection(mode=mode, simulation_id=simulation_id, evidence_cutoff=cutoff),
        workspace_id=uuid4(),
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


@pytest.mark.asyncio
async def test_simulation_tools_never_retrieve_future_in_asof_mode():
    result = await SimulationResearchReader(
        None, Settings(_env_file=None), context(), uuid4()
    ).invoke(ToolRequest(name=ToolName.SIMULATION, arguments=ToolArguments(simulation_id=uuid4())))
    assert result.status == "TEMPORALLY_UNAVAILABLE" and not result.evidence


@pytest.mark.asyncio
async def test_external_read_gateway_cannot_access_any_virtual_accounting_tool():
    for tool in SIMULATION_TOOLS:
        with pytest.raises(AppError) as error:
            await ReadOnlyResearchGateway(None, Settings(_env_file=None), None).invoke(
                ContextSelection(), ToolRequest(name=tool, arguments=ToolArguments())
            )
        assert error.value.code == "paper_external_denied"


def test_copilot_simulation_claims_use_exact_original_numeric_values():
    active = context("retrospective", uuid4())
    record = EvidenceRecord(
        id="simulation:record",
        artifact_type="simulation",
        artifact_id=active.selection.simulation_id,
        path="performance",
        workspace_id=active.workspace_id,
        symbol_id=uuid4(),
        source_id=uuid4(),
        available_at=active.evidence_cutoff,
        phase="subsequent",
        label="Stored virtual result",
        payload={"simulationId": str(active.selection.simulation_id), "totalCosts": "8.408"},
    )
    claim = Claim(
        kind="hindsight",
        text="Recorded simulated costs reduced the historical accounting result.",
        evidence_ids=(record.id,),
        uncertainty="observed",
        numeric_claims=(
            NumericClaim(evidence_id=record.id, path=("totalCosts",), value=D("8.408")),
        ),
    )
    answer = ConversationalAnswer(
        summary=claim.text,
        observations=(claim,),
        contradictions=(),
        education=(),
        limitations=("Historical simulation is not future performance.",),
        unresolved_questions=(),
        visualizations=(),
        additional_requests=(),
    )
    result = ToolResult(name=ToolName.COSTS, status="AVAILABLE", evidence=(record,))
    assert validate_answer(answer, active, {}, (result,)).valid
    citation = build_citations(answer, {}, (result,))[0]
    assert citation.snapshot_id is None and citation.simulation_id == active.selection.simulation_id
    wrong = claim.model_copy(
        update={
            "numeric_claims": (
                NumericClaim(evidence_id=record.id, path=("totalCosts",), value=D(0)),
            )
        }
    )
    assert not validate_answer(
        answer.model_copy(update={"observations": (wrong,)}), active, {}, (result,)
    ).valid


def test_candle_fingerprints_preserve_exact_values_across_decimal_contexts():
    from app.modules.candles.models import Candle

    row = Candle(
        id=uuid4(),
        workspace_id=uuid4(),
        symbol_id=uuid4(),
        source_id=uuid4(),
        timeframe="5m",
        timestamp=AT,
        open=D("123.4567890123"),
        high=D(130),
        low=D(120),
        close=D("124.1234567890"),
        volume=D(100),
        is_final=True,
    )
    expected = candle_identity(row)
    from datetime import timezone

    row.timestamp = AT.astimezone(timezone(timedelta(hours=5)))
    assert candle_identity(row) == expected
    with localcontext() as context:
        context.prec = 6
        assert candle_identity(row) == expected
    row.close = D("124.1234567891")
    assert candle_identity(row) != expected


def test_retrospective_accounting_evidence_cannot_be_reused_in_asof_memory():
    active = context()
    record = EvidenceRecord(
        id="simulation:prior-retrospective",
        artifact_type="simulation",
        artifact_id=uuid4(),
        path="summary",
        workspace_id=active.workspace_id,
        symbol_id=uuid4(),
        source_id=uuid4(),
        available_at=active.evidence_cutoff,
        phase="subsequent",
        label="Private retrospective result",
        payload={"simulationId": str(uuid4()), "equity": "1200"},
    )
    claim = Claim(
        kind="hindsight",
        text="A retrospective result was recorded.",
        evidence_ids=(record.id,),
        uncertainty="observed",
    )
    answer = ConversationalAnswer(
        summary=claim.text,
        observations=(claim,),
        contradictions=(),
        education=(),
        limitations=("Historical evidence is not a forecast.",),
        unresolved_questions=(),
        visualizations=(),
        additional_requests=(),
    )
    assert not validate_answer(
        answer,
        active,
        {},
        (ToolResult(name=ToolName.SIMULATION, status="AVAILABLE", evidence=(record,)),),
    ).valid


@pytest.mark.parametrize(
    "path", [("decision", "reasoning"), ("decision", "evidence", "priorOpinion")]
)
def test_original_user_numbers_cannot_become_authoritative_market_facts(path):
    active = context("retrospective", uuid4())
    record = EvidenceRecord(
        id="hypothetical_decision:manual",
        artifact_type="hypothetical_decision",
        artifact_id=uuid4(),
        path="decision",
        workspace_id=active.workspace_id,
        symbol_id=uuid4(),
        source_id=uuid4(),
        available_at=AT,
        phase="subsequent",
        label="User-defined hypothetical decision",
        payload={
            "simulationId": str(uuid4()),
            "decision": {"quantity": "2", "reasoning": "60", "evidence": {"priorOpinion": "60"}},
        },
    )
    claim = Claim(
        kind="hindsight",
        text="The original user note is a hypothesis.",
        evidence_ids=(record.id,),
        uncertainty="unresolved",
        numeric_claims=(NumericClaim(evidence_id=record.id, path=path, value=D(60)),),
    )
    answer = ConversationalAnswer(
        summary="Original notes remain separate from accounting.",
        observations=(claim,),
        contradictions=(),
        education=(),
        limitations=("User notes are not verified market facts.",),
        unresolved_questions=(),
        visualizations=(),
        additional_requests=(),
    )
    result = ToolResult(name=ToolName.DECISION, status="AVAILABLE", evidence=(record,))
    validation = validate_answer(answer, active, {}, (result,))
    assert not validation.valid
    assert any("Decision numerical claims" in error for error in validation.errors)


def test_configuration_identity_ignores_database_decimal_scale():
    from app.modules.paper_lab.schemas import RunConfiguration

    series = (Series(symbol_id=uuid4(), source_id=uuid4()),)
    first = RunConfiguration(
        timeframe="5m",
        start_at=AT,
        end_at=AT + timedelta(minutes=5),
        series=series,
        starting_balance=D("1000"),
        currency="USDT",
        costs=Costs(fee_percent=D("0.1"), adjustment_bps=D("5")),
    )
    second = first.model_copy(
        update={
            "starting_balance": D("1000.000000000000000000"),
            "costs": Costs(fee_percent=D("0.100000"), adjustment_bps=D("5.000000")),
        }
    )
    restored = RunConfiguration.model_validate(second.model_dump())
    assert first.model_dump(mode="json") == restored.model_dump(mode="json")
