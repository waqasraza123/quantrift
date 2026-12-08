from uuid import UUID, uuid4

from sqlalchemy import select

from app.modules.research_copilot.models import (
    ResearchConversationContext,
    ResearchConversationMessage,
    ResearchConversationSummary,
)
from app.modules.research_copilot.schemas import (
    CompletedResponse,
    CopilotConfiguration,
    MemorySummary,
    ResolvedContext,
)
from app.modules.research_copilot.service import CopilotService


async def assemble_memory(
    service: CopilotService,
    message: ResearchConversationMessage,
    active: ResolvedContext,
    config: CopilotConfiguration,
) -> dict[str, object]:
    rows = list(
        (
            await service.session.scalars(
                select(ResearchConversationMessage)
                .where(
                    ResearchConversationMessage.conversation_id == message.conversation_id,
                    ResearchConversationMessage.workspace_id == service.workspace_id,
                    ResearchConversationMessage.context_id == message.context_id,
                    ResearchConversationMessage.ordinal < message.ordinal,
                    ResearchConversationMessage.id != message.reply_to_id,
                    ResearchConversationMessage.status == "completed",
                )
                .order_by(ResearchConversationMessage.ordinal.desc())
                .limit(config.recent_messages * 2)
            )
        ).all()
    )
    rows.reverse()
    recent, older = rows[-config.recent_messages :], rows[: -config.recent_messages]
    summary = None
    if older:
        through = older[-1].ordinal
        stored = await service.session.scalar(
            select(ResearchConversationSummary).where(
                ResearchConversationSummary.context_id == message.context_id,
                ResearchConversationSummary.through_ordinal == through,
                ResearchConversationSummary.workspace_id == service.workspace_id,
            )
        )
        if stored:
            summary = MemorySummary.model_validate(stored.summary_json)
            if (
                summary.context_id != message.context_id
                or summary.mode != active.selection.mode
                or summary.evidence_cutoff > active.evidence_cutoff
                or summary.message_ids != tuple(row.id for row in older)
            ):
                summary = None
        else:
            questions = tuple(
                (row.text or "")[: config.history_entry_chars]
                for row in older
                if row.role == "user" and row.text
            )[-8:]
            reports = [
                CompletedResponse.model_validate(row.response_json)
                for row in older
                if row.response_json
            ]
            reports = [
                report
                for report in reports
                if report.context_id == message.context_id
                and report.mode == active.selection.mode
                and report.evidence_cutoff <= active.evidence_cutoff
            ]
            summary = MemorySummary(
                context_id=message.context_id,
                mode=active.selection.mode,
                evidence_cutoff=active.evidence_cutoff,
                message_ids=tuple(row.id for row in older),
                prior_questions=questions,
                evidence_ids=tuple(
                    dict.fromkeys(
                        item.evidence.id for report in reports for item in report.citations
                    )
                )[:30],
                unresolved_questions=tuple(
                    question
                    for report in reports
                    for question in report.answer.unresolved_questions
                )[-8:],
            )
            service.session.add(
                ResearchConversationSummary(
                    id=uuid4(),
                    workspace_id=service.workspace_id,
                    context_id=message.context_id,
                    through_ordinal=through,
                    summary_json=summary.model_dump(mode="json"),
                )
            )
            await service.session.flush()
    contexts = (
        await service.session.scalars(
            select(ResearchConversationContext)
            .where(
                ResearchConversationContext.conversation_id == message.conversation_id,
                ResearchConversationContext.workspace_id == service.workspace_id,
            )
            .order_by(ResearchConversationContext.ordinal.desc())
            .limit(12)
        )
    ).all()
    eligible = []
    for row in contexts:
        context = ResolvedContext.model_validate(row.context_json)
        if context.observation_at is None or context.observation_at > active.evidence_cutoff:
            continue
        if active.selection.mode == "as_of" and context.selection.mode != "as_of":
            continue
        eligible.append(
            {
                "contextId": str(row.id),
                "snapshotId": str(context.selection.snapshot_id),
                "symbol": context.symbol,
                "observationAt": context.observation_at.isoformat(),
                "higherTimeframe": context.higher_timeframe,
                "lowerTimeframe": context.lower_timeframe,
            }
        )
    history = []
    for row in recent:
        if row.role == "user":
            history.append(
                {
                    "kind": "untrusted_user_question",
                    "text": (row.text or "")[: config.history_entry_chars],
                }
            )
        elif row.response_json:
            report = CompletedResponse.model_validate(row.response_json)
            if (
                report.context_id != message.context_id
                or report.mode != active.selection.mode
                or report.evidence_cutoff > active.evidence_cutoff
            ):
                continue
            history.append(
                {
                    "kind": "conversation_artifact_not_market_evidence",
                    "text": report.answer.summary[: config.history_entry_chars],
                    "unresolvedQuestions": report.answer.unresolved_questions,
                }
            )
    return {
        "recentMessages": history,
        "summary": summary.model_dump(mode="json") if summary else None,
        "previouslySelectedContexts": eligible,
        "preferences": (await service.preferences()).model_dump(mode="json"),
    }
