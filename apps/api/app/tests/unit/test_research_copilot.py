import asyncio
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.core.errors import AppError
from app.modules.ai_research.context import bounded_snapshot_context
from app.modules.ai_research.schemas import (
    AssessmentRequest,
    Claim,
    EvidenceRecord,
    NumericClaim,
    ResearchContext,
)
from app.modules.market_research.models import MarketResearchSnapshot
from app.modules.research_copilot.context import eligible_memory_context
from app.modules.research_copilot.graph import build_conversation_graph
from app.modules.research_copilot.privacy import safe_user_text
from app.modules.research_copilot.schemas import (
    ContextSelection,
    ConversationalAnswer,
    Education,
    Intent,
    Preferences,
    ResolvedContext,
    ToolArguments,
    ToolName,
    ToolPlan,
    ToolRequest,
    ToolResult,
    VisualRequest,
)
from app.modules.research_copilot.service import availability, configuration
from app.modules.research_copilot.tools import ResearchToolRegistry
from app.modules.research_copilot.validation import build_citations, validate_answer
from app.tests.unit.test_market_research import OBSERVATION, snapshot_fixture


@pytest.fixture
def context() -> ResearchContext:
    snapshot = snapshot_fixture()
    row = MarketResearchSnapshot(
        id=uuid4(),
        workspace_id=snapshot.workspace_id,
        symbol_id=snapshot.symbol_id,
        source_id=snapshot.source_id,
        observation_at=snapshot.observation_at,
        snapshot_json=snapshot.model_dump(mode="json"),
    )
    return bounded_snapshot_context(
        row,
        snapshot,
        AssessmentRequest(workspace_id=row.workspace_id, snapshot_id=row.id, request_id=uuid4()),
        "binance",
        "crypto",
        200000,
    )


def resolved(context: ResearchContext) -> ResolvedContext:
    return ResolvedContext(
        selection=ContextSelection(
            snapshot_id=context.snapshot_id,
            mode=context.mode,
            evidence_cutoff=context.evidence_cutoff,
        ),
        workspace_id=context.workspace_id,
        symbol_id=context.symbol_id,
        source_id=context.source_id,
        symbol=context.symbol,
        exchange=context.exchange,
        market_type=context.market_type,
        observation_at=context.observation_at,
        evidence_cutoff=context.evidence_cutoff,
        higher_timeframe=context.higher_timeframe,
        lower_timeframe=context.lower_timeframe,
        snapshot_engine_version=context.snapshot_engine_version,
        configuration_version=context.snapshot_configuration_version,
    )


def answer(
    context: ResearchContext, *, record: EvidenceRecord | None = None, **updates: object
) -> ConversationalAnswer:
    selected = record or context.evidence[0]
    claim = Claim(
        kind="observation",
        text="The stored frame identifies the observed structure.",
        evidence_ids=(selected.id,),
        uncertainty="observed",
    )
    return ConversationalAnswer(
        summary=claim.text,
        observations=(claim,),
        contradictions=(),
        education=(),
        limitations=("Candle observations do not establish participant intentions.",),
        unresolved_questions=(),
        visualizations=(),
        additional_requests=(),
    ).model_copy(update=updates)


def validate(
    output: ConversationalAnswer,
    context: ResearchContext,
    records: tuple[EvidenceRecord, ...] | None = None,
):
    result = ToolResult(
        name=ToolName.SNAPSHOT,
        status="AVAILABLE",
        snapshot_id=context.snapshot_id,
        evidence=records if records is not None else (context.evidence[0],),
    )
    return validate_answer(output, resolved(context), {context.snapshot_id: context}, (result,))


def test_configuration_disabled_by_default_and_provider_required() -> None:
    settings = Settings(_env_file=None)
    assert not availability(settings)[0]
    assert not availability(
        settings.model_copy(update={"research_copilot_enabled": True, "openai_api_key": None})
    )[0]
    assert availability(
        settings.model_copy(
            update={
                "research_copilot_enabled": True,
                "llm_default_provider": "openai",
                "openai_api_key": SecretStr("synthetic-key"),
            }
        )
    )[0]
    config = configuration(settings)
    assert config.max_model_calls == 3 and config.max_tool_calls == 5
    assert config.max_output_tokens == 4096 and config.prompt_hash


@pytest.mark.parametrize("name", list(ToolName))
def test_tool_registry_is_finite_typed_read_only(name: ToolName) -> None:
    kwargs = (
        {"other_snapshot_id": uuid4()}
        if name == ToolName.COMPARE
        else {"evidence_id": "snapshot:authorized:lower"}
        if name == ToolName.EVIDENCE
        else {}
    )
    request = ToolRequest(name=name, arguments=ToolArguments(**kwargs))
    assert request.name == name
    with pytest.raises(ValidationError):
        ToolRequest.model_validate({"name": name, "arguments": {"sql": "SELECT secret"}})


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "execute_sql", "arguments": {}},
        {"name": ToolName.SNAPSHOT, "arguments": {"assessment_id": str(uuid4())}},
        {"name": ToolName.OUTCOMES, "arguments": {"limit": 1000}},
        {"name": ToolName.COMPARE, "arguments": {}},
        {"name": ToolName.EVIDENCE, "arguments": {}},
    ],
)
def test_unapproved_tool_requests_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ToolRequest.model_validate(payload)


@pytest.mark.parametrize(
    "text",
    [
        "api_key=not-a-real-key",
        '{"api_key":"synthetic-private-value"}',
        '{"openai_api_key":"synthetic-private-value"}',
        "Bearer abcdefghijklmnopqrstuvwxyz",
        "my portfolio is worth a fortune",
        "allocate for me",
        "-----BEGIN PRIVATE KEY-----",
    ],
)
def test_private_financial_memory_and_credentials_rejected(text: str) -> None:
    with pytest.raises(AppError, match="Do not include"):
        safe_user_text(text, 4000)


def test_explicit_preferences_do_not_accept_financial_instructions() -> None:
    assert Preferences(explanation_depth="detailed").higher_timeframe == "1h"
    with pytest.raises(ValidationError):
        Preferences.model_validate({"risk_tolerance": "high"})
    with pytest.raises(ValidationError):
        Preferences(higher_timeframe="5m", lower_timeframe="1h")


def test_modes_require_explicit_cutoff_and_aware_time(context: ResearchContext) -> None:
    with pytest.raises(ValidationError):
        ContextSelection(snapshot_id=context.snapshot_id, mode="retrospective")
    with pytest.raises(ValidationError):
        ContextSelection(evidence_cutoff=OBSERVATION.replace(tzinfo=None))
    with pytest.raises(ValidationError):
        ContextSelection(experiment_id=uuid4())


def test_retrospective_memory_never_becomes_asof_memory(context: ResearchContext) -> None:
    active = resolved(context)
    candidate = active.model_copy(
        update={
            "selection": active.selection.model_copy(update={"mode": "retrospective"}),
            "evidence_cutoff": OBSERVATION + timedelta(days=1),
        }
    )
    assert not eligible_memory_context(candidate, active, same_context=True)
    assert not eligible_memory_context(active, active, same_context=False)
    assert eligible_memory_context(active, active, same_context=True)


def test_real_evidence_citations_and_chart_targets(context: ResearchContext) -> None:
    record = next(
        item
        for item in context.evidence
        if item.artifact_type == "snapshot_evidence" and item.payload.get("references")
    )
    output = answer(context, record=record)
    assert validate(output, context, (record,)).valid
    result = ToolResult(
        name=ToolName.SNAPSHOT,
        status="AVAILABLE",
        snapshot_id=context.snapshot_id,
        evidence=(record,),
    )
    citations = build_citations(output, {context.snapshot_id: context}, (result,))
    assert citations[0].snapshot_id == context.snapshot_id
    assert citations[0].chart_references
    assert all(
        reference.available_at <= context.evidence_cutoff
        for reference in citations[0].chart_references
    )


def test_fabricated_citation_and_cross_workspace_rejected(context: ResearchContext) -> None:
    output = answer(context)
    bad = output.observations[0].model_copy(update={"evidence_ids": ("fabricated",)})
    assert not validate(output.model_copy(update={"observations": (bad,)}), context).valid
    record = context.evidence[0].model_copy(update={"workspace_id": uuid4()})
    assert not validate(output, context, (record,)).valid


@pytest.mark.parametrize("value,valid", [("25", True), ("26", False)])
def test_numeric_readings_match_deterministic_values(
    context: ResearchContext, value: str, valid: bool
) -> None:
    record = context.evidence[0].model_copy(update={"payload": {"rsi": {"value": "25"}}})
    output = answer(context, record=record)
    claim = output.observations[0].model_copy(
        update={
            "numeric_claims": (
                NumericClaim(evidence_id=record.id, path=("rsi", "value"), value=Decimal(value)),
            )
        }
    )
    assert (
        validate(output.model_copy(update={"observations": (claim,)}), context, (record,)).valid
        == valid
    )


@pytest.mark.parametrize(
    "path,value,valid",
    [
        (("cohort", "eligibleOutcomeCount"), "10", True),
        (("cohort", "eligibleOutcomeCount"), "100", False),
        (("cohort", "frequencies", "reversal", "denominator"), "10", True),
        (("cohort", "frequencies", "reversal", "frequency"), "0.6", True),
        (("cohort", "frequencies", "reversal", "frequency"), "0.9", False),
        (("cohort", "frequencies", "reversal", "interval", "lower"), "0.3", False),
    ],
)
def test_historical_denominators_and_suppressed_bounds(
    context: ResearchContext, path: tuple[str, ...], value: str, valid: bool
) -> None:
    record = context.evidence[0].model_copy(
        update={
            "artifact_type": "experiment",
            "payload": {
                "cohort": {
                    "eligibleOutcomeCount": 10,
                    "frequencies": {
                        "reversal": {
                            "successes": 6,
                            "denominator": 10,
                            "frequency": "0.6",
                            "interval": {
                                "lower": None,
                                "upper": None,
                                "status": "dependent_observations",
                            },
                        }
                    },
                }
            },
        }
    )
    output = answer(context, record=record)
    claim = output.observations[0].model_copy(
        update={
            "kind": "historical",
            "numeric_claims": (
                NumericClaim(evidence_id=record.id, path=path, value=Decimal(value)),
            ),
        }
    )
    assert (
        validate(output.model_copy(update={"observations": (claim,)}), context, (record,)).valid
        == valid
    )


@pytest.mark.parametrize(
    "text",
    [
        "b**uy** now",
        "The market will recover.",
        "Hidden demand caused by institutional buying is established.",
        "A guaranteed reversal is expected.",
        "The RSI value is 25.",
    ],
)
def test_unsupported_narratives_are_rejected(context: ResearchContext, text: str) -> None:
    output = answer(context)
    claim = output.observations[0].model_copy(update={"text": text})
    assert not validate(output.model_copy(update={"observations": (claim,)}), context).valid


def test_education_cannot_launder_selected_market_claims(context: ResearchContext) -> None:
    output = answer(
        context,
        observations=(),
        education=(Education(concept="rsi", text="The selected snapshot proves exhaustion."),),
    )
    assert not validate(output, context).valid
    assert validate(
        answer(
            context,
            observations=(),
            education=(
                Education(
                    concept="rsi",
                    text="RSI and MACD use different calculations, so disagreement is possible.",
                ),
            ),
        ),
        context,
    ).valid


def test_ai_findings_are_interpretation_not_measurement(context: ResearchContext) -> None:
    record = context.evidence[0].model_copy(update={"artifact_type": "review"})
    output = answer(context, record=record)
    assert not validate(output, context, (record,)).valid
    claim = output.observations[0].model_copy(
        update={"kind": "interpretation", "uncertainty": "possible"}
    )
    assert validate(output.model_copy(update={"observations": (claim,)}), context, (record,)).valid


def test_future_evidence_and_dropped_contradictions_are_blocked(context: ResearchContext) -> None:
    future = context.evidence[0].model_copy(
        update={
            "available_at": context.evidence_cutoff + timedelta(minutes=1),
            "phase": "subsequent",
        }
    )
    assert not validate(answer(context), context, (future,)).valid
    contrary = context.evidence[0].model_copy(
        update={"id": "evidence:contrary", "payload": {"kind": "contradiction"}}
    )
    output = answer(context)
    assert not validate(output, context, (context.evidence[0], contrary)).valid
    claim = output.observations[0].model_copy(update={"contradictory_evidence_ids": (contrary.id,)})
    assert validate(
        output.model_copy(update={"observations": (claim,)}),
        context,
        (context.evidence[0], contrary),
    ).valid


def test_visualizations_require_matching_artifacts(context: ResearchContext) -> None:
    output = answer(
        context,
        visualizations=(
            VisualRequest(kind="frequency_distribution", evidence_ids=(context.evidence[0].id,)),
        ),
    )
    assert not validate(output, context).valid


@pytest.mark.asyncio
async def test_outcomes_denied_before_any_database_access_in_asof(context: ResearchContext) -> None:
    registry = ResearchToolRegistry(None, Settings(_env_file=None), resolved(context))
    result = await registry.invoke(ToolRequest(name=ToolName.OUTCOMES, arguments=ToolArguments()))
    assert result.status == "TEMPORALLY_UNAVAILABLE" and not result.evidence


@pytest.mark.asyncio
async def test_snapshot_substitution_requires_explicit_context(context: ResearchContext) -> None:
    registry = ResearchToolRegistry(
        None,
        Settings(_env_file=None),
        resolved(context),
        allowed_snapshot_ids=frozenset({context.snapshot_id, uuid4()}),
    )
    result = await registry.invoke(
        ToolRequest(name=ToolName.SNAPSHOT, arguments=ToolArguments(snapshot_id=uuid4()))
    )
    assert result.status == "CLARIFICATION_REQUIRED"


class ScriptedConversation:
    def __init__(
        self,
        context: ResearchContext,
        *,
        intent: Intent = Intent.INDICATORS,
        more: bool = False,
        error: Exception | None = None,
    ) -> None:
        self.contexts = {context.snapshot_id: context}
        self.context, self.intent, self.more, self.error = context, intent, more, error
        self.calls: list[str] = []
        self.requests: list[ToolRequest] = []
        self.stages: list[str] = []

    async def call(self, key, schema, payload):
        self.calls.append(key)
        if self.error:
            raise self.error
        if key == "planner":
            return ToolPlan(
                intent=self.intent,
                requests=(ToolRequest(name=ToolName.MOMENTUM, arguments=ToolArguments()),),
                needs_clarification=False,
                clarification="",
            )
        request = (
            (ToolRequest(name=ToolName.STRUCTURE, arguments=ToolArguments()),) if self.more else ()
        )
        return answer(self.context, additional_requests=request)

    async def run(self, request):
        self.requests.append(request)
        return ToolResult(
            name=request.name,
            status="AVAILABLE",
            snapshot_id=self.context.snapshot_id,
            evidence=(self.context.evidence[0],),
            limitations=("Serial dependence and selection bias remain possible.",),
        )

    async def stage(self, name):
        self.stages.append(name)

    async def execute(self):
        state = {
            "context": resolved(self.context),
            "question": "Why do momentum indicators disagree?",
            "memory": {},
            "plan": None,
            "tools": (),
            "answer": None,
            "retrieval_round": 0,
            "status": "running",
        }
        return await build_conversation_graph(self, self, self.stage).ainvoke(state)


@pytest.mark.asyncio
async def test_graph_retrieves_then_validates_grounded_response(context: ResearchContext) -> None:
    script = ScriptedConversation(context)
    result = await script.execute()
    assert result["status"] == "completed"
    assert script.calls == ["planner", "answer_0"]
    assert script.stages[-1] == "validation" and len(script.requests) == 1


@pytest.mark.asyncio
async def test_bounded_extra_retrieval_never_publishes_incomplete_answer(
    context: ResearchContext,
) -> None:
    script = ScriptedConversation(context, more=True)
    result = await script.execute()
    assert result["status"] == "incomplete" and result["answer"] is None
    assert script.calls == ["planner", "answer_0", "answer_1"] and len(script.requests) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("intent", [Intent.RETROSPECTIVE, Intent.UNSUPPORTED])
async def test_unsupported_and_future_questions_do_not_retrieve(
    context: ResearchContext, intent: Intent
) -> None:
    script = ScriptedConversation(context, intent=intent)
    result = await script.execute()
    assert result["status"] == "completed" and not script.requests
    assert script.calls == ["planner"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("mock timeout"),
        AppError(422, "copilot_model_refusal", "Mock refusal"),
        asyncio.CancelledError(),
    ],
)
async def test_graph_errors_and_cancellation_never_fabricate_answers(
    context: ResearchContext, error: Exception
) -> None:
    script = ScriptedConversation(context, error=error)
    with pytest.raises(type(error)):
        await script.execute()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,kind",
    [
        (ToolName.ASSESSMENT, "assessment"),
        (ToolName.SPECIALISTS, "specialist"),
        (ToolName.CONTRARIAN, "review"),
    ],
)
async def test_saved_findings_are_retrieved_without_new_assessment(
    context, monkeypatch, tool, kind
):
    from types import SimpleNamespace
    from app.modules.ai_research.schemas import CriticalReview
    from app.tests.unit.test_ai_research import consolidation, finding

    identifier = uuid4()

    class SavedAssessments:
        def __init__(self, *args):
            pass

        async def get(self, workspace_id, assessment_id):
            assert workspace_id == context.workspace_id and assessment_id == identifier
            return SimpleNamespace(
                id=identifier, snapshot_id=context.snapshot_id, status="completed"
            )

        async def read(self, row):
            return SimpleNamespace(
                context=context,
                assessment=consolidation(context),
                specialists=(finding(context, "momentum"),),
                contrarian=CriticalReview(
                    verdict="APPROVED",
                    findings=(),
                    limitations=("Participant behavior is unresolved.",),
                ),
                reviewer=CriticalReview(
                    verdict="APPROVED",
                    findings=(),
                    limitations=("Historical results are not forecasts.",),
                ),
                validation=None,
            )

    monkeypatch.setattr(
        "app.modules.research_copilot.tools.ResearchAssessmentService", SavedAssessments
    )
    registry = ResearchToolRegistry(None, Settings(_env_file=None), resolved(context))
    result = await registry.assessment(
        ToolRequest(name=tool, arguments=ToolArguments(assessment_id=identifier)),
        context.snapshot_id,
        context,
    )
    assert result.status == "AVAILABLE" and result.evidence[-1].artifact_type == kind
    assert result.evidence[-1].artifact_id == identifier


@pytest.mark.asyncio
async def test_saved_retrospective_assessment_is_ineligible_for_asof(context, monkeypatch):
    from types import SimpleNamespace

    identifier = uuid4()

    class SavedAssessments:
        def __init__(self, *args):
            pass

        async def get(self, *args):
            return SimpleNamespace(
                id=identifier, snapshot_id=context.snapshot_id, status="completed"
            )

        async def read(self, row):
            return SimpleNamespace(
                context=context.model_copy(
                    update={
                        "mode": "retrospective",
                        "evidence_cutoff": OBSERVATION + timedelta(days=1),
                    }
                )
            )

    monkeypatch.setattr(
        "app.modules.research_copilot.tools.ResearchAssessmentService", SavedAssessments
    )
    registry = ResearchToolRegistry(None, Settings(_env_file=None), resolved(context))
    result = await registry.assessment(
        ToolRequest(name=ToolName.ASSESSMENT, arguments=ToolArguments(assessment_id=identifier)),
        context.snapshot_id,
        context,
    )
    assert result.status == "TEMPORALLY_UNAVAILABLE" and not result.evidence


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool,kind", [(ToolName.SUMMARY, "experiment"), (ToolName.CASES, "historical_case")]
)
async def test_completed_research_tool_preserves_original_denominators_and_limits(
    context, monkeypatch, tool, kind
):
    identifier = uuid4()
    payload = (
        {
            "cohort": {
                "eligibleOutcomeCount": 10,
                "frequencies": {
                    "reversal": {
                        "successes": 6,
                        "denominator": 10,
                        "frequency": "0.6",
                        "interval": {"lower": None, "upper": None},
                    }
                },
            }
        }
        if kind == "experiment"
        else {
            "snapshotId": str(context.snapshot_id),
            "features": {"rsi": "25"},
            "similarity": "0.8",
        }
    )
    record = context.evidence[0].model_copy(update={"artifact_type": kind, "payload": payload})

    class ExistingResearch:
        def __init__(self, *args):
            pass

        async def build(self, request):
            assert request.experiment_ids == (identifier,)
            return context.model_copy(
                update={
                    "evidence": (record,),
                    "limitations": (
                        "Overlapping observations suppress nominal confidence intervals.",
                    ),
                }
            )

    monkeypatch.setattr(
        "app.modules.research_copilot.tools.ResearchContextBuilder", ExistingResearch
    )
    registry = ResearchToolRegistry(None, Settings(_env_file=None), resolved(context))
    result = await registry.historical(
        ToolRequest(name=tool, arguments=ToolArguments(experiment_id=identifier)),
        context.snapshot_id,
    )
    assert result.status == "AVAILABLE" and result.evidence[0].payload == payload
    assert "suppress" in result.limitations[0]
    assert "outcomes" not in result.evidence[0].payload


@pytest.mark.asyncio
async def test_snapshot_comparison_respects_configuration_and_selected_id(context, monkeypatch):
    snapshot = snapshot_fixture()
    other = uuid4()
    registry = ResearchToolRegistry(
        None,
        Settings(_env_file=None),
        resolved(context),
        allowed_snapshot_ids=frozenset({context.snapshot_id, other}),
    )

    async def load(*args):
        return (
            None,
            snapshot.model_copy(update={"engine_version": "incompatible"}),
            context.model_copy(update={"snapshot_id": other}),
        )

    monkeypatch.setattr(registry.loader, "load", load)
    result = await registry.compare(
        ToolRequest(name=ToolName.COMPARE, arguments=ToolArguments(other_snapshot_id=other)),
        context.snapshot_id,
        snapshot,
        context,
    )
    assert result.status == "INCOMPATIBLE" and not result.evidence


def test_tool_limitations_preserve_cohort_and_baseline_warnings(context):
    from app.modules.research_copilot.tools import research_limitations

    record = context.evidence[0].model_copy(
        update={
            "artifact_type": "experiment",
            "payload": {
                "warnings": ["Multiple comparisons may bias the selected sample."],
                "cohort": {"warnings": ["Observation overlap remains unresolved."]},
                "baselineComparisons": [
                    {"warnings": ["Baseline population comparability is limited."]}
                ],
            },
        }
    )
    limits = research_limitations(context.model_copy(update={"evidence": (record,)}))
    assert "Observation overlap remains unresolved." in limits
    assert "Baseline population comparability is limited." in limits
    assert "Multiple comparisons may bias the selected sample." in limits


def test_education_without_market_context_is_explicitly_separate(context):
    active = resolved(context).model_copy(
        update={
            "selection": ContextSelection(),
            "symbol_id": None,
            "source_id": None,
            "symbol": None,
            "observation_at": None,
        }
    )
    output = answer(
        context,
        observations=(),
        education=(
            Education(concept="rsi", text="RSI and MACD use different smoothing principles."),
        ),
    )
    assert validate_answer(output, active, {}, ()).valid
    assert not validate_answer(answer(context), active, {}, ()).valid


@pytest.mark.asyncio
async def test_tool_results_with_credentials_are_withheld(context, monkeypatch):
    registry = ResearchToolRegistry(None, Settings(_env_file=None), resolved(context))

    async def unsafe_result(request):
        return ToolResult(
            name=request.name,
            status="AVAILABLE",
            evidence=(
                context.evidence[0].model_copy(
                    update={"payload": {"notes": "api_key=synthetic-private-value"}}
                ),
            ),
        )

    monkeypatch.setattr(registry, "_invoke", unsafe_result)
    result = await registry.invoke(ToolRequest(name=ToolName.SNAPSHOT, arguments=ToolArguments()))
    assert result.status == "INCOMPATIBLE" and not result.evidence
    assert "synthetic-private-value" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_comparison_can_reference_two_authorized_symbols_without_scope_relaxation(
    context, monkeypatch
):
    snapshot, other, symbol = snapshot_fixture(), uuid4(), uuid4()
    record = context.evidence[0].model_copy(
        update={"id": f"snapshot:{other}:lower", "artifact_id": other, "symbol_id": symbol}
    )
    second = context.model_copy(
        update={"snapshot_id": other, "symbol_id": symbol, "evidence": (record,)}
    )
    registry = ResearchToolRegistry(
        None,
        Settings(_env_file=None),
        resolved(context),
        allowed_snapshot_ids=frozenset({context.snapshot_id, other}),
    )
    registry.contexts[context.snapshot_id] = context

    async def load(*args):
        return None, snapshot.model_copy(update={"symbol_id": symbol}), second

    monkeypatch.setattr(registry.loader, "load", load)
    result = await registry.compare(
        ToolRequest(name=ToolName.COMPARE, arguments=ToolArguments(other_snapshot_id=other)),
        context.snapshot_id,
        snapshot,
        context,
    )
    assert result.status == "AVAILABLE"
    output = answer(context)
    claim = output.observations[0].model_copy(
        update={"evidence_ids": (context.evidence[0].id, record.id)}
    )
    assert validate_answer(
        output.model_copy(update={"observations": (claim,)}),
        resolved(context),
        registry.contexts,
        (result,),
    ).valid
    wrong = record.model_copy(update={"workspace_id": uuid4()})
    assert not validate_answer(
        output.model_copy(update={"observations": (claim,)}),
        resolved(context),
        registry.contexts,
        (result.model_copy(update={"evidence": (*result.evidence, wrong)}),),
    ).valid
