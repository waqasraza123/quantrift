import re
import unicodedata
from uuid import UUID

from app.modules.ai_research.schemas import Claim, NumericClaim, ResearchContext, ValidationResult
from app.modules.ai_research.validation import (
    BOUNDARY,
    NUMERIC_PROSE,
    PARTICIPANT_ASSERTION,
    LIMITATION_NEGATION,
    models,
    strings,
    validate_output,
    validate_evidence_claims,
)
from app.modules.market_research.schemas import CandleReference
from app.modules.research_copilot.privacy import has_private_information
from app.modules.research_copilot.schemas import (
    ChartReference,
    Citation,
    ConversationalAnswer,
    ResolvedContext,
    ToolResult,
    SIMULATION_ARTIFACTS,
)
from app.modules.research_copilot.tools import AI_ARTIFACTS


def normalized_narrative(value: str) -> str:
    plain = unicodedata.normalize("NFKC", value)
    plain = "".join(character for character in plain if unicodedata.category(character) != "Cf")
    return re.sub(r"[*_`~\\]", "", plain)


def validate_answer(
    answer: ConversationalAnswer,
    context: ResolvedContext,
    contexts: dict[UUID, ResearchContext],
    results: tuple[ToolResult, ...],
) -> ValidationResult:
    evidence = {item.id: item for result in results for item in result.evidence}
    errors = []
    if contexts:
        base = next(iter(contexts.values())).model_copy(
            update={
                "evidence": tuple(evidence.values()),
                "evidence_cutoff": context.evidence_cutoff,
                "mode": context.selection.mode,
            }
        )
        scopes = frozenset(
            (item.workspace_id, item.symbol_id, item.source_id) for item in contexts.values()
        )
        scopes = scopes | frozenset(
            (context.workspace_id, item.symbol_id, item.source_id)
            for item in evidence.values()
            if item.artifact_type in SIMULATION_ARTIFACTS
        )
        errors.extend(validate_output(answer, base, authorized_scopes=scopes).errors)
    elif evidence and all(item.artifact_type in SIMULATION_ARTIFACTS for item in evidence.values()):
        scopes = frozenset(
            (context.workspace_id, item.symbol_id, item.source_id) for item in evidence.values()
        )
        errors.extend(
            validate_evidence_claims(
                answer,
                tuple(evidence.values()),
                scopes,
                context.selection.mode,
                context.evidence_cutoff,
                context.observation_at or context.evidence_cutoff,
            ).errors
        )
    elif answer.observations or answer.contradictions or answer.visualizations:
        errors.append("No authoritative research evidence was retrieved for historical claims")
    for item in models(answer):
        for field in ("summary", "text", "limitations", "unresolved_questions"):
            for value in strings(getattr(item, field, ())):
                plain = normalized_narrative(value)
                if has_private_information(plain):
                    errors.append("Response contains prohibited private information")
                if NUMERIC_PROSE.search(plain) or BOUNDARY.search(plain):
                    errors.append("Ungrounded numerical or execution prose is not permitted")
                if PARTICIPANT_ASSERTION.search(plain) and not LIMITATION_NEGATION.search(plain):
                    errors.append("Unsupported participant behavior or causal assertion")
        if getattr(item, "kind", None) == "general_education":
            plain = normalized_narrative(item.text)
            if (context.symbol and context.symbol.casefold() in plain.casefold()) or re.search(
                r"\b(this|selected|our|your)\s+(snapshot|observation|market|pattern|price|symbol|experiment)\b",
                plain,
                re.I,
            ):
                errors.append(
                    "General education cannot establish facts about the selected historical observation"
                )
        if isinstance(item, Claim):
            cited = [
                evidence[identifier] for identifier in item.evidence_ids if identifier in evidence
            ]
            if item.kind == "observation" and any(
                record.artifact_type in AI_ARTIFACTS for record in cited
            ):
                errors.append("Saved AI interpretations cannot establish observable market facts")
            if item.kind in {"observation", "historical"} and not any(
                record.artifact_type not in AI_ARTIFACTS for record in cited
            ):
                errors.append("Market facts require original deterministic research references")
        if isinstance(item, NumericClaim) and item.evidence_id in evidence:
            record = evidence[item.evidence_id]
            if record.artifact_type in AI_ARTIFACTS:
                errors.append(
                    "Numerical claims must cite original deterministic evidence rather than prior AI text"
                )
            if record.artifact_type == "hypothetical_decision" and item.path != (
                "decision",
                "quantity",
            ):
                errors.append(
                    "Decision numerical claims may describe only the manually defined virtual quantity; original reasoning is not authoritative market data"
                )
            if record.artifact_type == "virtual_portfolio" and any(
                part in {"name", "identityKey"} for part in item.path
            ):
                errors.append("Portfolio labels cannot establish authoritative accounting values")
            if record.artifact_type == "experiment":
                cohort = record.payload.get("cohort")
                if (
                    not isinstance(cohort, dict)
                    or "eligibleOutcomeCount" not in cohort
                    or "frequencies" not in cohort
                ):
                    errors.append(
                        "Historical numerical evidence must retain its cohort and denominators"
                    )
    for visual in answer.visualizations:
        if any(identifier not in evidence for identifier in visual.evidence_ids):
            errors.append("Visualization references unavailable research evidence")
        required = {
            "indicator_comparison": {"snapshot", "snapshot_evidence"},
            "sample_summary": {"experiment"},
            "frequency_distribution": {"experiment"},
            "baseline_comparison": {"experiment"},
            "chronological_comparison": {"experiment"},
            "reviewer_findings": {"review"},
            "historical_cases": {"historical_case"},
        }
        if visual.kind in required and any(
            evidence[identifier].artifact_type not in required[visual.kind]
            for identifier in visual.evidence_ids
            if identifier in evidence
        ):
            errors.append(
                "Visualization type is incompatible with its deterministic artifact contract"
            )
    contradiction_ids = {
        item.id for item in evidence.values() if item.payload.get("kind") == "contradiction"
    }
    cited = {
        identifier
        for claim in (*answer.observations, *answer.contradictions)
        for identifier in claim.evidence_ids + claim.contradictory_evidence_ids
    }
    if answer.observations and not contradiction_ids.issubset(cited):
        errors.append("Relevant retrieved contradictory evidence was omitted")
    if not contexts and not evidence and not answer.education and not answer.limitations:
        errors.append("Missing research must remain an explicit limitation")
    return ValidationResult(valid=not errors, errors=tuple(dict.fromkeys(errors)))


def build_citations(
    answer: ConversationalAnswer,
    contexts: dict[UUID, ResearchContext],
    results: tuple[ToolResult, ...],
) -> tuple[Citation, ...]:
    identifiers = {
        identifier
        for claim in (*answer.observations, *answer.contradictions)
        for identifier in claim.evidence_ids + claim.contradictory_evidence_ids
    }
    identifiers.update(
        identifier for visual in answer.visualizations for identifier in visual.evidence_ids
    )
    records = {item.id: item for result in results for item in result.evidence}
    citations = []
    for identifier in sorted(identifiers):
        record = records[identifier]
        if record.artifact_type in SIMULATION_ARTIFACTS:
            citations.append(
                Citation(
                    evidence=record,
                    snapshot_id=None,
                    simulation_id=UUID(str(record.payload["simulationId"])),
                )
            )
            continue
        context = next(
            item
            for item in contexts.values()
            if (item.symbol_id, item.source_id) == (record.symbol_id, record.source_id)
        )
        origin = next(
            (
                result.snapshot_id
                for result in results
                if result.snapshot_id and any(item.id == identifier for item in result.evidence)
            ),
            context.snapshot_id,
        )
        snapshot_id = (
            record.artifact_id
            if record.artifact_type in {"snapshot", "snapshot_evidence", "pattern"}
            else UUID(str(record.payload["snapshotId"]))
            if record.artifact_type == "historical_case"
            else origin
        )
        references = []
        payload = record.payload
        raw_references = payload.get("references", [])
        if isinstance(raw_references, list):
            for candidate in raw_references[-12:]:
                try:
                    reference = CandleReference.model_validate(candidate)
                    references.append(
                        ChartReference(
                            snapshot_id=snapshot_id,
                            timeframe=reference.timeframe,
                            candle_id=reference.candle_id,
                            timestamp=reference.timestamp,
                            available_at=reference.available_at,
                        )
                    )
                except ValueError:
                    continue
        if record.artifact_type == "pattern":
            pivots = payload.get("pivots", [])
            if isinstance(pivots, list):
                for pivot in pivots:
                    if isinstance(pivot, dict) and isinstance(pivot.get("candle"), dict):
                        reference = CandleReference.model_validate(pivot["candle"])
                        references.append(
                            ChartReference(
                                snapshot_id=snapshot_id,
                                timeframe=reference.timeframe,
                                candle_id=reference.candle_id,
                                timestamp=reference.timestamp,
                                available_at=reference.available_at,
                                pattern_id=str(payload.get("id")),
                            )
                        )
        citations.append(
            Citation(evidence=record, snapshot_id=snapshot_id, chart_references=tuple(references))
        )
    return tuple(citations)
