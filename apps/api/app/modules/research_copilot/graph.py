from collections.abc import Awaitable, Callable
from typing import Protocol, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.core.errors import AppError
from app.modules.ai_research.schemas import Contract, ResearchContext
from app.modules.research_copilot.prompts import TOOL_PURPOSES
from app.modules.research_copilot.schemas import (
    ConversationalAnswer,
    Intent,
    ResolvedContext,
    ToolPlan,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.validation import validate_answer


class ConversationModel(Protocol):
    async def call(
        self, key: str, schema: type[Contract], payload: dict[str, object]
    ) -> Contract: ...


class ConversationTools(Protocol):
    contexts: dict[UUID, ResearchContext]

    async def run(self, request: ToolRequest) -> ToolResult: ...


class ConversationState(TypedDict):
    context: ResolvedContext
    question: str
    memory: dict[str, object]
    plan: ToolPlan | None
    tools: tuple[ToolResult, ...]
    answer: ConversationalAnswer | None
    retrieval_round: int
    status: str


def limitation(text: str) -> ConversationalAnswer:
    return ConversationalAnswer(
        summary=text,
        observations=(),
        contradictions=(),
        education=(),
        limitations=(
            "No unavailable market evidence, outcome or numerical probability has been invented.",
        ),
        unresolved_questions=(),
        visualizations=(),
        additional_requests=(),
    )


def build_conversation_graph(
    model: ConversationModel, tools: ConversationTools, stage: Callable[[str], Awaitable[None]]
) -> CompiledStateGraph[ConversationState, None, ConversationState, ConversationState]:
    async def plan(state: ConversationState) -> dict[str, object]:
        await stage("context_resolved")
        result = await model.call(
            "planner",
            ToolPlan,
            {
                "question": state["question"],
                "context": state["context"].model_dump(mode="json"),
                "memory": state["memory"],
                "approvedTools": TOOL_PURPOSES,
            },
        )
        return {"plan": ToolPlan.model_validate(result.model_dump())}

    async def retrieve(state: ConversationState) -> dict[str, object]:
        await stage("retrieval_started")
        requests = (
            state["plan"].requests
            if state["retrieval_round"] == 0 and state["plan"]
            else state["answer"].additional_requests
            if state["answer"]
            else ()
        )
        results = list(state["tools"])
        if state["plan"] and (
            state["plan"].needs_clarification
            or state["plan"].intent == Intent.UNSUPPORTED
            or (
                state["plan"].intent == Intent.RETROSPECTIVE
                and state["context"].selection.mode == "as_of"
            )
        ):
            requests = ()
        for request in requests:
            results.append(await tools.run(request))
        await stage("retrieval_completed")
        return {"tools": tuple(results)}

    async def respond(state: ConversationState) -> dict[str, object]:
        await stage("response_generation")
        plan = state["plan"]
        if plan and plan.needs_clarification:
            return {
                "answer": limitation(
                    plan.clarification or "Select the historical reference you want to discuss."
                )
            }
        if plan and plan.intent == Intent.UNSUPPORTED:
            return {
                "answer": limitation(
                    "This copilot supports historical research and market education; this question is outside that scope."
                )
            }
        if (
            plan
            and plan.intent == Intent.RETROSPECTIVE
            and state["context"].selection.mode == "as_of"
        ):
            return {
                "answer": limitation(
                    "Later outcomes are unavailable in as-of mode. Explicitly select retrospective mode and an evidence cutoff to examine what happened afterward."
                )
            }
        result = await model.call(
            f"answer_{state['retrieval_round']}",
            ConversationalAnswer,
            {
                "question": state["question"],
                "context": state["context"].model_dump(mode="json"),
                "memory": state["memory"],
                "intent": plan.intent if plan else Intent.LIMITATIONS,
                "toolResults": [
                    item.model_dump(mode="json", exclude={"evidence"})
                    | {"evidenceIds": [record.id for record in item.evidence]}
                    for item in state["tools"]
                ],
                "evidence": [
                    record.model_dump(mode="json")
                    for record in {
                        record.id: record for item in state["tools"] for record in item.evidence
                    }.values()
                ],
            },
        )
        return {"answer": ConversationalAnswer.model_validate(result.model_dump())}

    def after_response(state: ConversationState) -> str:
        if state["answer"] and state["answer"].additional_requests:
            return "more" if state["retrieval_round"] == 0 else "incomplete"
        return "validate"

    async def more(state: ConversationState) -> dict[str, object]:
        return {"retrieval_round": state["retrieval_round"] + 1}

    async def validate(state: ConversationState) -> dict[str, object]:
        await stage("validation")
        if state["answer"] is None:
            raise AppError(
                422,
                "copilot_missing_answer",
                "The provider did not return a complete conversational answer.",
            )
        validation = validate_answer(
            state["answer"], state["context"], tools.contexts, state["tools"]
        )
        if not validation.valid:
            raise AppError(422, "copilot_evidence_validation", "; ".join(validation.errors)[:1000])
        return {"status": "completed"}

    async def incomplete(state: ConversationState) -> dict[str, object]:
        return {"status": "incomplete", "answer": None}

    graph = StateGraph(ConversationState)
    for name, function in (
        ("plan", plan),
        ("retrieve", retrieve),
        ("respond", respond),
        ("more", more),
        ("validate", validate),
        ("incomplete", incomplete),
    ):
        graph.add_node(name, function)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "retrieve")
    graph.add_edge("retrieve", "respond")
    graph.add_conditional_edges("respond", after_response)
    graph.add_edge("more", "retrieve")
    graph.add_edge("validate", END)
    graph.add_edge("incomplete", END)
    return graph.compile()
