import re
from decimal import Decimal, InvalidOperation
from datetime import datetime
from uuid import UUID
from collections.abc import Iterator

from pydantic import BaseModel

from app.modules.ai_research.schemas import (
    Claim,
    EvidenceRecord,
    Contract,
    CriticalReview,
    NumericClaim,
    ResearchContext,
    ResearchMode,
    ReviewFinding,
    ValidationResult,
)

BOUNDARY = re.compile(
    r"\b(buy|sell)\b|\b(buy|sell|short|long)\s+(now|here|this|the\s+(asset|pair|coin))\b|\b(entry price|stop[ -]?loss|take[ -]?profit|position siz\w*|leverage|place\s+(an?\s+)?order|guaranteed|will\s+(rise|fall|recover|reverse|break)|certain\s+(profit|reversal)|future probability|chance of\s+(profit|recovery))\b",
    re.I,
)
PARTICIPANT_ASSERTION = re.compile(
    r"\b(institutional (buying|selling|activity)|hidden (buyers|sellers|liquidity|demand)|market maker manipulation|proves? (absorption|exhaustion)|caused by)\b",
    re.I,
)
HYPOTHESIS_TERMS = re.compile(r"\b(absorption|exhaustion)\b", re.I)
LIMITATION_NEGATION = re.compile(
    r"\b(cannot|cannot establish|does not|do not|not established|no evidence|not supported|unavailable)\b",
    re.I,
)
NUMERIC_PROSE = re.compile(r"\d|[%‰]")
TEXT_FIELDS = {
    "text",
    "summary",
    "description",
    "alternatives",
    "missing_evidence",
    "limitations",
    "unresolved_questions",
    "challenged_claim",
    "explanation",
    "required_correction",
}


def models(value: object) -> Iterator[BaseModel]:
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            yield from models(getattr(value, name))
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from models(item)


def strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from strings(item)


def resolve_numeric(payload: dict[str, object], path: tuple[str, ...]) -> Decimal:
    value: object = payload
    for component in path:
        if isinstance(value, dict) and component in value:
            value = value[component]
        elif isinstance(value, list) and component.isdecimal() and int(component) < len(value):
            value = value[int(component)]
        else:
            raise ValueError(
                "Numeric evidence path is unavailable, including any suppressed confidence bound"
            )
    if (
        value is None
        or isinstance(value, bool)
        or not isinstance(value, (str, int, float, Decimal))
    ):
        raise ValueError("Numeric evidence must resolve to an available deterministic measurement")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("Referenced evidence is not numeric") from error
    if not number.is_finite():
        raise ValueError("Numeric evidence must be finite")
    return number


def validate_output(
    output: Contract,
    context: ResearchContext,
    *,
    authorized_scopes: frozenset[tuple[UUID, UUID, UUID]] | None = None,
) -> ValidationResult:
    scopes = authorized_scopes or frozenset(
        {(context.workspace_id, context.symbol_id, context.source_id)}
    )
    return validate_evidence_claims(
        output,
        context.evidence,
        scopes,
        context.mode,
        context.evidence_cutoff,
        context.observation_at,
    )


def validate_evidence_claims(
    output: Contract,
    records: tuple[EvidenceRecord, ...],
    allowed_scopes: frozenset[tuple[UUID, UUID, UUID]],
    mode: ResearchMode,
    cutoff: datetime,
    observation_at: datetime,
) -> ValidationResult:
    errors: list[str] = []
    evidence = {record.id: record for record in records}
    if len(evidence) != len(records):
        errors.append("Duplicate evidence identities in context")
    for record in records:
        if (record.workspace_id, record.symbol_id, record.source_id) not in allowed_scopes:
            errors.append("Evidence scope differs from assessment scope")
        if record.available_at > cutoff or (
            mode == ResearchMode.AS_OF
            and (record.phase == "subsequent" or record.available_at > observation_at)
        ):
            errors.append("Evidence is beyond the selected temporal cutoff")
    for item in models(output):
        for field in TEXT_FIELDS.intersection(type(item).model_fields):
            for text in strings(getattr(item, field)):
                if NUMERIC_PROSE.search(text):
                    errors.append(
                        "Narrative numeric literals are forbidden; use structured numeric references"
                    )
                if BOUNDARY.search(text):
                    errors.append("Research boundary violation or unsupported forecast")
                for sentence in re.split(r"[.!?;]", text):
                    if PARTICIPANT_ASSERTION.search(sentence) and not (
                        LIMITATION_NEGATION.search(sentence)
                        and not re.search(
                            r"\b(but|however|although|nevertheless)\b", sentence, re.I
                        )
                    ):
                        errors.append("Unsupported participant behavior or causal assertion")
        refs: tuple[str, ...] = ()
        if isinstance(item, Claim):
            refs = item.evidence_ids + item.contradictory_evidence_ids
            if HYPOTHESIS_TERMS.search(item.text) and (
                item.kind != "hypothesis" or item.uncertainty == "observed"
            ):
                errors.append(
                    "Absorption and exhaustion must remain unconfirmed explanatory hypotheses"
                )
            if item.kind in {"hypothesis", "interpretation"} and item.uncertainty == "observed":
                errors.append("Interpretations cannot be asserted as observed facts")
            if item.kind == "hindsight" and mode != ResearchMode.RETROSPECTIVE:
                errors.append("Hindsight claim is unavailable in as-of mode")
            if item.kind == "historical" and not any(
                evidence.get(identifier)
                and evidence[identifier].artifact_type in {"experiment", "historical_case"}
                for identifier in item.evidence_ids
            ):
                errors.append("Historical claims require a supplied historical experiment or case")
            for identifier in refs:
                record = evidence.get(identifier)
                if (
                    record
                    and record.phase == "subsequent"
                    and item.kind not in {"hindsight", "historical"}
                ):
                    errors.append(
                        "Subsequent evidence must be labeled hindsight or retrospective historical research"
                    )
            if any(numeric.evidence_id not in item.evidence_ids for numeric in item.numeric_claims):
                errors.append("Numeric evidence must also support its containing claim")
        elif isinstance(item, ReviewFinding):
            refs = item.evidence_ids
        elif isinstance(item, NumericClaim):
            refs = (item.evidence_id,)
            record = evidence.get(item.evidence_id)
            if record is not None:
                try:
                    if resolve_numeric(record.payload, item.path) != item.value:
                        errors.append("Numeric claim differs from authoritative evidence")
                except ValueError as error:
                    errors.append(str(error))
        for identifier in refs:
            if identifier not in evidence:
                errors.append("Unknown or unauthorized evidence identifier")
    if (
        isinstance(output, CriticalReview)
        and output.verdict == "APPROVED"
        and any(item.severity != "information" for item in output.findings)
    ):
        errors.append("Reviewer approval cannot retain required corrections")
    return ValidationResult(valid=not errors, errors=tuple(dict.fromkeys(errors)))
