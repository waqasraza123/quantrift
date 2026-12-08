import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.ai_research.context import (
    bounded_snapshot_context,
    ensure_context_size,
    research_eligibility,
)
from app.modules.ai_research.graph import ResearchState, build_research_graph
from app.modules.ai_research.schemas import (
    AgentRole,
    AssessmentRequest,
    Claim,
    Consolidation,
    Contract,
    CriticalReview,
    Hypothesis,
    NumericClaim,
    ResearchContext,
    ResearchMode,
    SpecialistBundle,
    SpecialistFinding,
)
from app.modules.ai_research.service import agent_configuration, availability, fingerprint
from app.modules.ai_research.validation import resolve_numeric, validate_output
from app.modules.backtest_experiments.models import BacktestExperimentRun
from app.modules.backtest_experiments.research.schemas import FEATURES_VERSION, STATISTICS_VERSION
from app.modules.backtest_experiments.research.session_rules import timezone_fingerprints
from app.modules.market_research.models import MarketResearchSnapshot
from app.tests.unit.test_market_research import (
    OBSERVATION,
    SOURCE,
    SYMBOL,
    WORKSPACE,
    snapshot_fixture,
)
from app.tests.unit.test_historical_research import experiment_request


@pytest.fixture
def research_context() -> ResearchContext:
    snapshot = snapshot_fixture()
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        observation_at=OBSERVATION,
        snapshot_json=snapshot.model_dump(mode="json"),
    )
    request = AssessmentRequest(workspace_id=WORKSPACE, snapshot_id=row.id, request_id=uuid4())
    return bounded_snapshot_context(row, snapshot, request, "binance", "crypto", 200000)


def observation(context: ResearchContext, **changes: object) -> Claim:
    return Claim.model_validate(
        {
            "kind": "observation",
            "text": "The supplied frame records the observed structure.",
            "evidence_ids": [context.evidence[0].id],
            "uncertainty": "observed",
            **changes,
        }
    )


def finding(context: ResearchContext, role: str) -> SpecialistFinding:
    return SpecialistFinding(
        role=role,
        observations=(observation(context),),
        disagreements=(),
        unresolved_questions=("The interpretation remains unresolved.",),
        limitations=("Candle data cannot establish participant intentions.",),
    )


def consolidation(context: ResearchContext) -> Consolidation:
    claim = observation(context)
    hypotheses = tuple(
        Hypothesis(
            description=observation(context, kind="hypothesis", uncertainty="possible", text=text),
            alternatives=("The range may remain unresolved.",),
            missing_evidence=("Subsequent closed observations are unavailable.",),
            limitations=("This is an unconfirmed explanation.",),
        )
        for text in (
            "The price response is consistent with potential absorption.",
            "Repeated pressure may weaken the observed boundary.",
        )
    )
    return Consolidation(
        summary="The evidence supports competing explanations with unresolved uncertainty.",
        higher_timeframe=(claim,),
        lower_timeframe=(claim,),
        confirmed_observations=(claim,),
        key_relationships=(observation(context, kind="interpretation", uncertainty="possible"),),
        hypotheses=hypotheses,
        unresolved_questions=("Which explanation remains consistent with later observations?",),
        limitations=("Historical associations do not establish future outcomes.",),
    )


class ScriptedAgents:
    def __init__(
        self, context: ResearchContext, revise: bool = False, verdict: str = "APPROVED"
    ) -> None:
        self.context, self.revise, self.verdict = context, revise, verdict
        self.calls: list[tuple[AgentRole, int]] = []
        self.concurrent, self.peak = 0, 0

    async def evaluate(
        self, role: AgentRole, revision: int, schema: type[Contract], payload: dict[str, object]
    ) -> Contract:
        self.calls.append((role, revision))
        self.concurrent += 1
        self.peak = max(self.peak, self.concurrent)
        try:
            await asyncio.sleep(0)
            if role == AgentRole.COMPACT:
                return SpecialistBundle(
                    findings=tuple(
                        finding(self.context, key)
                        for key in ("structure", "momentum", "volume_volatility", "statistics")
                    )
                )
            if role in {
                AgentRole.STRUCTURE,
                AgentRole.MOMENTUM,
                AgentRole.VOLUME,
                AgentRole.STATISTICS,
            }:
                return finding(self.context, role.value)
            if role == AgentRole.CHIEF:
                return consolidation(self.context)
            verdict = "REVISION_REQUIRED" if self.revise and revision == 0 else self.verdict
            return CriticalReview(
                verdict=verdict,
                findings=(),
                limitations=("Approval evaluates research support only.",),
            )
        finally:
            self.concurrent -= 1


async def run_graph(
    context: ResearchContext, agents: ScriptedAgents, mode: str = "compact", **settings: object
) -> ResearchState:
    config = agent_configuration(Settings(_env_file=None, **settings), mode)
    stages = []

    async def stage(name: str, revision: int) -> None:
        stages.append((name, revision))

    state: ResearchState = {
        "context": context,
        "specialists": (),
        "assessment": None,
        "contrarian": None,
        "reviewer": None,
        "validation": None,
        "revision": 0,
        "status": "running",
    }
    return await build_research_graph(agents, config, stage).ainvoke(state)


def test_context_has_stable_scoped_references_without_raw_history(
    research_context: ResearchContext,
) -> None:
    assert research_context.mode == ResearchMode.AS_OF
    assert len({item.id for item in research_context.evidence}) == len(research_context.evidence)
    assert all(
        item.workspace_id == WORKSPACE and item.source_id == SOURCE
        for item in research_context.evidence
    )
    assert all(
        item.available_at <= OBSERVATION and item.phase == "contemporaneous"
        for item in research_context.evidence
    )
    assert all("candles" not in item.payload for item in research_context.evidence)
    assert research_context.evidence[0].payload["timeframe"] == "1h"


def test_context_size_is_explicitly_bounded(research_context: ResearchContext) -> None:
    with pytest.raises(AppError, match="bounded context"):
        ensure_context_size(research_context, 100)


def test_as_of_cannot_request_later_cutoff() -> None:
    snapshot = snapshot_fixture()
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        observation_at=OBSERVATION,
    )
    request = AssessmentRequest(
        workspace_id=WORKSPACE,
        snapshot_id=row.id,
        request_id=uuid4(),
        evidence_cutoff=OBSERVATION + timedelta(hours=1),
    )
    with pytest.raises(AppError, match="As-of cutoff"):
        bounded_snapshot_context(row, snapshot, request, "binance", "crypto", 200000)


def test_snapshot_workspace_mismatch_is_rejected() -> None:
    snapshot = snapshot_fixture()
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=uuid4(),
        symbol_id=SYMBOL,
        source_id=SOURCE,
        observation_at=OBSERVATION,
    )
    request = AssessmentRequest(
        workspace_id=row.workspace_id, snapshot_id=row.id, request_id=uuid4()
    )
    with pytest.raises(AppError, match="scope"):
        bounded_snapshot_context(row, snapshot, request, "binance", "crypto", 200000)


@pytest.mark.parametrize("role", ["structure", "momentum", "volume_volatility", "statistics"])
def test_specialist_contracts_require_evidence_and_limits(
    research_context: ResearchContext, role: str
) -> None:
    assert validate_output(finding(research_context, role), research_context).valid
    with pytest.raises(ValidationError):
        SpecialistFinding(role=role, observations=(), limitations=())


def test_fabricated_evidence_is_rejected(research_context: ResearchContext) -> None:
    assert not validate_output(
        observation(research_context, evidence_ids=["invented"]), research_context
    ).valid


@pytest.mark.parametrize(
    "payload,path,value",
    [
        ({"rsi": "42"}, ("rsi",), "43"),
        ({"sample": 10}, ("sample",), "100"),
        ({"frequency": "0.54"}, ("frequency",), "0.60"),
        ({"interval": {"lower": None}}, ("interval", "lower"), "0.1"),
    ],
)
def test_invalid_numeric_claims_and_suppressed_intervals(
    research_context: ResearchContext, payload: dict[str, object], path: tuple[str, ...], value: str
) -> None:
    record = research_context.evidence[0].model_copy(update={"payload": payload})
    context = research_context.model_copy(update={"evidence": (record,)})
    claim = observation(
        context,
        numeric_claims=[NumericClaim(evidence_id=record.id, path=path, value=Decimal(value))],
    )
    assert not validate_output(claim, context).valid


def test_authoritative_numeric_reference_preserves_decimal_precision(
    research_context: ResearchContext,
) -> None:
    record = research_context.evidence[0].model_copy(
        update={"payload": {"value": "100.000000000000000001"}}
    )
    context = research_context.model_copy(update={"evidence": (record,)})
    claim = observation(
        context,
        numeric_claims=[
            {"evidence_id": record.id, "path": ["value"], "value": "100.000000000000000001"}
        ],
    )
    assert validate_output(claim, context).valid
    assert resolve_numeric(record.payload, ("value",)) == Decimal("100.000000000000000001")


@pytest.mark.parametrize(
    "text",
    [
        "RSI is 42.",
        "A guaranteed reversal is available.",
        "Price will recover.",
        "Buy now.",
        "Set a stop-loss below the range.",
        "Hidden demand is present.",
        "Institutional buying explains the movement.",
    ],
)
def test_unsupported_numeric_forecast_and_execution_prose(
    research_context: ResearchContext, text: str
) -> None:
    assert not validate_output(observation(research_context, text=text), research_context).valid


def test_future_evidence_and_wrong_scope_are_rejected(research_context: ResearchContext) -> None:
    for change in (
        {"workspace_id": uuid4()},
        {"symbol_id": uuid4()},
        {"source_id": uuid4()},
        {"available_at": OBSERVATION + timedelta(minutes=1)},
    ):
        record = research_context.evidence[0].model_copy(update=change)
        context = research_context.model_copy(update={"evidence": (record,)})
        assert not validate_output(observation(context), context).valid


def test_retrospective_outcome_cannot_become_original_observation(
    research_context: ResearchContext,
) -> None:
    record = research_context.evidence[0].model_copy(
        update={
            "phase": "subsequent",
            "available_at": OBSERVATION + timedelta(hours=1),
            "artifact_type": "outcome",
        }
    )
    context = research_context.model_copy(
        update={
            "mode": ResearchMode.RETROSPECTIVE,
            "evidence_cutoff": OBSERVATION + timedelta(hours=2),
            "evidence": (record,),
        }
    )
    assert not validate_output(observation(context), context).valid
    assert validate_output(observation(context, kind="hindsight"), context).valid
    assert not validate_output(
        observation(context, kind="hindsight"),
        context.model_copy(update={"mode": ResearchMode.AS_OF}),
    ).valid


def test_hypotheses_cannot_claim_confirmed_behavior(research_context: ResearchContext) -> None:
    with pytest.raises(ValidationError):
        Hypothesis(
            description=observation(research_context),
            alternatives=("Other explanations exist.",),
            missing_evidence=("Unknown.",),
            limitations=("Unknown.",),
        )


def test_bundle_must_preserve_all_specialist_responsibilities(
    research_context: ResearchContext,
) -> None:
    with pytest.raises(ValidationError):
        SpecialistBundle(findings=tuple(finding(research_context, "momentum") for _ in range(4)))


def test_review_cannot_approve_required_corrections() -> None:
    with pytest.raises(ValidationError):
        CriticalReview(
            verdict="APPROVED",
            findings=[
                {
                    "severity": "blocking",
                    "challenged_claim": "Unsupported explanation",
                    "explanation": "Not supported",
                    "evidence_ids": [],
                    "required_correction": "Remove it",
                }
            ],
            limitations=["Unknown"],
        )


@pytest.mark.asyncio
async def test_compact_mode_executes_all_roles_with_four_calls(
    research_context: ResearchContext,
) -> None:
    agents = ScriptedAgents(research_context)
    result = await run_graph(research_context, agents)
    assert result["status"] == "completed"
    assert [role for role, _ in agents.calls] == [
        AgentRole.COMPACT,
        AgentRole.CHIEF,
        AgentRole.CONTRARIAN,
        AgentRole.REVIEWER,
    ]
    assert result["validation"] and result["validation"].valid


@pytest.mark.asyncio
async def test_detailed_mode_parallelizes_only_independent_specialists(
    research_context: ResearchContext,
) -> None:
    agents = ScriptedAgents(research_context)
    result = await run_graph(
        research_context, agents, "detailed", ai_research_specialist_concurrency=2
    )
    assert result["status"] == "completed" and len(agents.calls) == 7
    assert agents.peak == 2


@pytest.mark.asyncio
async def test_revision_is_bounded_and_repeats_required_review(
    research_context: ResearchContext,
) -> None:
    agents = ScriptedAgents(research_context, revise=True)
    result = await run_graph(research_context, agents)
    assert result["revision"] == 1 and result["status"] == "completed"
    assert len(agents.calls) == 7


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "verdict,status",
    [
        ("BLOCKED", "blocked"),
        ("INSUFFICIENT_EVIDENCE", "insufficient_evidence"),
        ("REVISION_REQUIRED", "blocked"),
    ],
)
async def test_no_veto_or_unresolved_review_can_be_published(
    research_context: ResearchContext, verdict: str, status: str
) -> None:
    result = await run_graph(
        research_context,
        ScriptedAgents(research_context, verdict=verdict),
        ai_research_revision_allowance=0,
    )
    assert result["status"] == status


@pytest.mark.asyncio
async def test_provider_failure_never_generates_successful_fallback(
    research_context: ResearchContext,
) -> None:
    class Failure(ScriptedAgents):
        async def evaluate(self, *args: object, **kwargs: object) -> Contract:
            raise TimeoutError("Mock provider timeout")

    with pytest.raises(TimeoutError):
        await run_graph(research_context, Failure(research_context))


def test_feature_is_disabled_and_unconfigured_by_default() -> None:
    assert not availability(Settings(_env_file=None))[0]
    assert not availability(
        Settings(_env_file=None, market_research_enabled=True, ai_research_enabled=True)
    )[0]


def test_historical_eligibility_requires_compatible_population_and_cutoff(
    research_context: ResearchContext,
) -> None:
    request = experiment_request(cohort_dimensions=["symbol", "trend", "volatility"])
    snapshot = snapshot_fixture()
    run = BacktestExperimentRun(
        id=uuid4(),
        workspace_id=WORKSPACE,
        status="completed",
        research_identity="x",
        filters_json={
            "statisticsVersion": STATISTICS_VERSION,
            "featureVersion": FEATURES_VERSION,
            "outcomeVersion": request.outcome_definition.identity,
            "timezoneRuleFingerprints": timezone_fingerprints(
                tuple(item.timezone for item in request.sessions)
            ),
            "request": request.model_dump(mode="json", by_alias=True),
            "engineVersion": snapshot.engine_version,
            "series": [
                {
                    "symbolId": str(SYMBOL),
                    "sourceId": str(SOURCE),
                    "exchange": "binance",
                    "marketType": "crypto",
                }
            ],
        },
        research_state_json={"completedAt": (OBSERVATION - timedelta(days=1)).isoformat()},
    )
    assert research_eligibility(run, snapshot, research_context)[0] == "AVAILABLE"
    run.research_state_json = {"completedAt": (OBSERVATION + timedelta(days=1)).isoformat()}
    assert research_eligibility(run, snapshot, research_context)[0] == "TEMPORALLY_UNAVAILABLE"
    run.workspace_id = uuid4()
    assert research_eligibility(run, snapshot, research_context)[0] == "INCOMPATIBLE_RESEARCH"


def test_identities_include_mode_configuration_and_evidence(
    research_context: ResearchContext,
) -> None:
    original = fingerprint(research_context.model_dump(mode="json"))
    assert original == fingerprint(research_context.model_dump(mode="json"))
    assert original != fingerprint(
        research_context.model_copy(update={"mode": ResearchMode.RETROSPECTIVE}).model_dump(
            mode="json"
        )
    )


def test_future_higher_timeframe_measurements_are_rejected_before_model_calls() -> None:
    snapshot = snapshot_fixture()
    later = snapshot.higher.rsi.model_copy(
        update={"timestamp": OBSERVATION + timedelta(minutes=25)}
    )
    snapshot = snapshot.model_copy(
        update={"higher": snapshot.higher.model_copy(update={"rsi": later})}
    )
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        observation_at=OBSERVATION,
    )
    request = AssessmentRequest(workspace_id=WORKSPACE, snapshot_id=row.id, request_id=uuid4())
    with pytest.raises(AppError) as failure:
        bounded_snapshot_context(row, snapshot, request, "binance", "crypto", 200000)
    assert failure.value.code == "future_snapshot_evidence"


def test_contradictory_indicator_evidence_is_retained(research_context: ResearchContext) -> None:
    a, b = research_context.evidence[:2]
    claim = observation(
        research_context,
        evidence_ids=[a.id],
        contradictory_evidence_ids=[b.id],
        kind="interpretation",
        uncertainty="unresolved",
    )
    output = finding(research_context, "momentum").model_copy(update={"disagreements": (claim,)})
    assert validate_output(output, research_context).valid
    assert output.disagreements[0].contradictory_evidence_ids == (b.id,)


def test_context_selection_configuration_is_bounded_and_versioned() -> None:
    settings = Settings(
        _env_file=None,
        ai_research_context_selection_json='{"maxCasesPerExperiment":0,"maxFactsPerFrame":32}',
    )
    config = agent_configuration(settings, "compact")
    assert config.context_selection.max_cases_per_experiment == 0
    assert config.context_selection.max_facts_per_frame == 32
    assert len(config.prompt_hashes) == 8
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ai_research_context_selection_json='{"maxFactsPerFrame":10000}')


def test_absorption_cannot_be_presented_as_confirmed_fact(
    research_context: ResearchContext,
) -> None:
    assert not validate_output(
        observation(research_context, text="Absorption was confirmed."), research_context
    ).valid
    hypothesis = observation(
        research_context,
        kind="hypothesis",
        uncertainty="possible",
        text="Potential absorption remains one possible explanation.",
    )
    assert validate_output(hypothesis, research_context).valid


def test_explicit_limits_do_not_become_participant_assertions(
    research_context: ResearchContext,
) -> None:
    output = finding(research_context, "volume_volatility").model_copy(
        update={"limitations": ("Candle data cannot establish hidden liquidity.",)}
    )
    assert validate_output(output, research_context).valid


def test_request_identity_normalizes_cutoff_and_evidence_selection() -> None:
    import datetime

    first, second = uuid4(), uuid4()
    values = {
        "workspace_id": WORKSPACE,
        "snapshot_id": uuid4(),
        "request_id": uuid4(),
        "mode": "retrospective",
        "evidence_cutoff": OBSERVATION,
        "experiment_ids": (first, second),
    }
    left = AssessmentRequest.model_validate(values)
    right = AssessmentRequest.model_validate(
        {
            **values,
            "evidence_cutoff": OBSERVATION.astimezone(datetime.timezone(timedelta(hours=5))),
            "experiment_ids": (second, first),
        }
    )
    assert fingerprint(left.model_dump(mode="json")) == fingerprint(right.model_dump(mode="json"))


def test_unclosed_hourly_candle_is_unavailable_even_when_open_time_is_in_the_past() -> None:
    snapshot = snapshot_fixture()
    still_open = snapshot.higher.rsi.model_copy(update={"timestamp": OBSERVATION.replace(minute=0)})
    snapshot = snapshot.model_copy(
        update={"higher": snapshot.higher.model_copy(update={"rsi": still_open})}
    )
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=WORKSPACE,
        symbol_id=SYMBOL,
        source_id=SOURCE,
        observation_at=OBSERVATION,
    )
    request = AssessmentRequest(workspace_id=WORKSPACE, snapshot_id=row.id, request_id=uuid4())
    with pytest.raises(AppError) as failure:
        bounded_snapshot_context(row, snapshot, request, "binance", "crypto", 200000)
    assert failure.value.code == "future_snapshot_evidence"
