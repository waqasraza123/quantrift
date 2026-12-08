import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.modules.ai_research.schemas import (
    AgentConfiguration,
    AgentRole,
    Consolidation,
    Contract,
    CriticalReview,
    ResearchContext,
    SpecialistBundle,
    SpecialistFinding,
    ValidationResult,
)
from app.modules.ai_research.validation import models, validate_output
from app.core.errors import AppError
from app.modules.ai_research.schemas import Claim


class ResearchAgentClient(Protocol):
    async def evaluate(
        self, role: AgentRole, revision: int, schema: type[Contract], payload: dict[str, object]
    ) -> Contract: ...


class ResearchState(TypedDict):
    context: ResearchContext
    specialists: tuple[SpecialistFinding, ...]
    assessment: Consolidation | None
    contrarian: CriticalReview | None
    reviewer: CriticalReview | None
    validation: ValidationResult | None
    revision: int
    status: str


def build_research_graph(
    client: ResearchAgentClient,
    configuration: AgentConfiguration,
    on_stage: Callable[[str, int], Awaitable[None]],
    on_validation: Callable[[int, Contract], Awaitable[None]] | None = None,
) -> CompiledStateGraph[ResearchState, None, ResearchState, ResearchState]:
    def inputs(state: ResearchState) -> dict[str, object]:
        return {
            "context": state["context"].model_dump(mode="json"),
            "specialists": [item.model_dump(mode="json") for item in state["specialists"]],
            "assessment": state["assessment"].model_dump(mode="json")
            if state["assessment"]
            else None,
            "contrarian": state["contrarian"].model_dump(mode="json")
            if state["contrarian"]
            else None,
            "reviewer": state["reviewer"].model_dump(mode="json") if state["reviewer"] else None,
            "validation": state["validation"].model_dump(mode="json")
            if state["validation"]
            else None,
        }

    async def specialists(state: ResearchState) -> dict[str, object]:
        await on_stage("specialists", 0)
        payload = {"context": state["context"].model_dump(mode="json")}
        if configuration.execution_mode == "compact":
            output = await client.evaluate(AgentRole.COMPACT, 0, SpecialistBundle, payload)
            findings = SpecialistBundle.model_validate(output.model_dump()).findings
        else:
            semaphore = asyncio.Semaphore(configuration.specialist_concurrency)

            async def evaluate(role: AgentRole) -> SpecialistFinding:
                async with semaphore:
                    result = await client.evaluate(role, 0, SpecialistFinding, payload)
                    finding = SpecialistFinding.model_validate(result.model_dump())
                    if finding.role != role.value:
                        raise ValueError(
                            "Specialist output does not match the assigned responsibility"
                        )
                    return finding

            tasks = [
                asyncio.create_task(evaluate(role))
                for role in (
                    AgentRole.STRUCTURE,
                    AgentRole.MOMENTUM,
                    AgentRole.VOLUME,
                    AgentRole.STATISTICS,
                )
            ]
            try:
                findings = tuple(await asyncio.gather(*tasks))
            finally:
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        for item in findings:
            validation = validate_output(item, state["context"])
            if not validation.valid:
                if on_validation is not None:
                    await on_validation(0, validation)
                raise AppError(
                    422,
                    "research_evidence_validation",
                    "Specialist output failed deterministic evidence validation.",
                )
        return {"specialists": findings}

    async def chief(state: ResearchState) -> dict[str, object]:
        await on_stage("chief", state["revision"])
        output = await client.evaluate(
            AgentRole.CHIEF, state["revision"], Consolidation, inputs(state)
        )
        return {
            "assessment": Consolidation.model_validate(output.model_dump()),
            "contrarian": None,
            "reviewer": None,
        }

    async def contrarian(state: ResearchState) -> dict[str, object]:
        await on_stage("contrarian", state["revision"])
        output = await client.evaluate(
            AgentRole.CONTRARIAN, state["revision"], CriticalReview, inputs(state)
        )
        return {"contrarian": CriticalReview.model_validate(output.model_dump())}

    async def reviewer(state: ResearchState) -> dict[str, object]:
        await on_stage("independent_review", state["revision"])
        output = await client.evaluate(
            AgentRole.REVIEWER, state["revision"], CriticalReview, inputs(state)
        )
        return {"reviewer": CriticalReview.model_validate(output.model_dump())}

    async def validate(state: ResearchState) -> dict[str, object]:
        await on_stage("deterministic_validation", state["revision"])
        errors = []
        for output in (state["assessment"], state["contrarian"], state["reviewer"]):
            if output is None:
                errors.append("Required assessment or review stage is missing")
            else:
                errors.extend(validate_output(output, state["context"]).errors)
        assessment = state["assessment"]
        if assessment and any(
            claim.kind != "observation" or claim.uncertainty != "observed"
            for claim in assessment.confirmed_observations
        ):
            errors.append("Confirmed observations must contain only supported observed facts")
        if assessment:
            retained = {
                identifier
                for item in models(assessment)
                if isinstance(item, Claim)
                for identifier in item.evidence_ids + item.contradictory_evidence_ids
            }
            disagreements = {
                identifier
                for specialist in state["specialists"]
                for claim in specialist.disagreements
                for identifier in claim.evidence_ids + claim.contradictory_evidence_ids
            }
            contradictions = {
                item.id
                for item in state["context"].evidence
                if item.payload.get("kind") == "contradiction"
            }
            if not (disagreements | contradictions).issubset(retained):
                errors.append(
                    "Final assessment omits retained contradictory or specialist disagreement evidence"
                )
            descriptions = {
                item.description.text.strip().casefold() for item in assessment.hypotheses
            }
            if len(descriptions) < 2:
                errors.append("Competing explanations must contain distinct hypotheses")
        validation = ValidationResult(valid=not errors, errors=tuple(dict.fromkeys(errors)))
        if on_validation is not None:
            await on_validation(state["revision"], validation)
        return {"validation": validation}

    def next_stage(state: ResearchState) -> Literal["revise", "finish"]:
        reviews = (state["contrarian"], state["reviewer"])
        if any(
            review and review.verdict in {"BLOCKED", "INSUFFICIENT_EVIDENCE"} for review in reviews
        ):
            return "finish"
        invalid = not state["validation"] or not state["validation"].valid
        corrections = any(review and review.verdict == "REVISION_REQUIRED" for review in reviews)
        return (
            "revise"
            if (invalid or corrections) and state["revision"] < configuration.revisions
            else "finish"
        )

    async def revise(state: ResearchState) -> dict[str, object]:
        return {"revision": state["revision"] + 1}

    async def finish(state: ResearchState) -> dict[str, object]:
        reviews = (state["contrarian"], state["reviewer"])
        status = "blocked"
        if any(review and review.verdict == "INSUFFICIENT_EVIDENCE" for review in reviews):
            status = "insufficient_evidence"
        elif (
            state["validation"]
            and state["validation"].valid
            and all(review and review.verdict == "APPROVED" for review in reviews)
        ):
            status = "completed"
        return {"status": status}

    graph = StateGraph(ResearchState)
    for name, handler in (
        ("specialists", specialists),
        ("chief", chief),
        ("contrarian", contrarian),
        ("reviewer", reviewer),
        ("validate", validate),
        ("revise", revise),
        ("finish", finish),
    ):
        graph.add_node(name, handler)
    graph.add_edge(START, "specialists")
    graph.add_edge("specialists", "chief")
    graph.add_edge("chief", "contrarian")
    graph.add_edge("contrarian", "reviewer")
    graph.add_edge("reviewer", "validate")
    graph.add_conditional_edges("validate", next_stage)
    graph.add_edge("revise", "chief")
    graph.add_edge("finish", END)
    return graph.compile()
