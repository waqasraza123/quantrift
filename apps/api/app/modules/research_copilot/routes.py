import asyncio
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.time import utc_now
from app.db.session import get_async_session_factory
from app.dependencies import database_session
from app.modules.auth.dependencies import get_current_identity
from app.modules.auth.identity import IdentityContext
from app.modules.billing.usage import finish_credit
from app.modules.market_research.routes import workspace_access
from app.modules.permissions.dependencies import require_permission
from app.modules.permissions.registry import Permission
from app.modules.research_copilot.gateway import ReadOnlyResearchGateway
from app.modules.research_copilot.models import (
    ResearchConversation,
    ResearchConversationContext,
    ResearchConversationEvent,
    ResearchConversationMessage,
)
from app.modules.research_copilot.privacy import safe_user_text
from app.modules.research_copilot.schemas import (
    ContextChange,
    ContextRead,
    ContextSelection,
    ConversationCreate,
    ConversationRead,
    ConversationRename,
    Contract,
    MessageRead,
    MessageRetry,
    MessageSubmit,
    Preferences,
    ProgressEvent,
    ToolName,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.service import CopilotService, availability

router = APIRouter(
    prefix="/research-copilot",
    tags=["research-copilot"],
    dependencies=[Depends(require_permission(Permission.ANALYSIS_READ))],
)
Session = Annotated[AsyncSession, Depends(database_session)]
Identity = Annotated[IdentityContext, Depends(get_current_identity)]
Write = Depends(require_permission(Permission.RESEARCH_CHAT_WRITE))


def service(
    request: Request, session: AsyncSession, identity: IdentityContext, workspace_id: UUID
) -> CopilotService:
    workspace_access(identity, workspace_id)
    if identity.user is None:
        raise AppError(
            401,
            "copilot_user_required",
            "Sign in with a workspace user to access personal research conversations.",
        )
    return CopilotService(session, request.app.state.settings, workspace_id, identity.user.id)


async def commit(session: AsyncSession, request: Request) -> None:
    try:
        await session.commit()
        session.info.pop("copilot_reservations", None)
    except BaseException:
        reservations = session.info.pop("copilot_reservations", set())
        await session.rollback()
        for identifier in reservations:
            await finish_credit(session, request.app.state.settings, identifier, success=False)
        raise


@router.get("/availability")
async def copilot_availability(request: Request, identity: Identity) -> dict[str, object]:
    enabled, reason = availability(request.app.state.settings)
    if identity.user is None:
        enabled, reason = (
            False,
            "Sign in with a workspace user to open personal research conversations.",
        )
    return {
        "available": enabled,
        "reason": reason,
        "canGenerate": identity.has_permission(Permission.RESEARCH_CHAT_WRITE),
        "maxMessageChars": request.app.state.settings.research_copilot_max_message_chars,
        "tools": [name.value for name in ToolName],
    }


@router.post(
    "/conversations", response_model=ConversationRead, status_code=201, dependencies=[Write]
)
async def create_conversation(
    payload: ConversationCreate, request: Request, session: Session, identity: Identity
) -> ConversationRead:
    manager = service(request, session, identity, payload.workspace_id)
    row = await manager.create(payload)
    await commit(session, request)
    return manager.read_conversation(row)


@router.get("/conversations", response_model=list[ConversationRead])
async def conversations(
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ConversationRead]:
    manager = service(request, session, identity, workspace_id)
    rows = (
        await session.scalars(
            select(ResearchConversation)
            .where(
                ResearchConversation.workspace_id == workspace_id,
                ResearchConversation.user_id == manager.user_id,
                ResearchConversation.deleted_at.is_(None),
            )
            .order_by(ResearchConversation.updated_at.desc(), ResearchConversation.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return [manager.read_conversation(row) for row in rows]


@router.get("/preferences", response_model=Preferences)
async def preferences(
    workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> Preferences:
    return await service(request, session, identity, workspace_id).preferences()


@router.put(
    "/preferences",
    response_model=Preferences,
    dependencies=[Depends(require_permission(Permission.PREFERENCES_WRITE))],
)
async def save_preferences(
    workspace_id: UUID, payload: Preferences, request: Request, session: Session, identity: Identity
) -> Preferences:
    result = await service(request, session, identity, workspace_id).save_preferences(payload)
    await commit(session, request)
    return result


@router.delete(
    "/preferences",
    response_model=Preferences,
    dependencies=[Depends(require_permission(Permission.PREFERENCES_WRITE))],
)
async def delete_preferences(
    workspace_id: UUID, request: Request, session: Session, identity: Identity
) -> Preferences:
    result = await service(request, session, identity, workspace_id).save_preferences(None)
    await commit(session, request)
    return result


@router.get("/conversations/{conversation_id}", response_model=ConversationRead)
async def conversation(
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> ConversationRead:
    manager = service(request, session, identity, workspace_id)
    return manager.read_conversation(await manager.conversation(conversation_id))


@router.patch(
    "/conversations/{conversation_id}", response_model=ConversationRead, dependencies=[Write]
)
async def rename(
    conversation_id: UUID,
    workspace_id: UUID,
    payload: ConversationRename,
    request: Request,
    session: Session,
    identity: Identity,
) -> ConversationRead:
    manager = service(request, session, identity, workspace_id)
    row = await manager.conversation(conversation_id, lock=True)
    row.title, row.updated_at = safe_user_text(payload.title, 120), utc_now()
    await commit(session, request)
    return manager.read_conversation(row)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> dict[str, bool]:
    manager = service(request, session, identity, workspace_id)
    row = await manager.conversation(conversation_id, lock=True)
    active = (
        await session.scalars(
            select(ResearchConversationMessage)
            .where(
                ResearchConversationMessage.conversation_id == conversation_id,
                ResearchConversationMessage.status.in_(["queued", "running"]),
            )
            .with_for_update()
        )
    ).all()
    for message in active:
        await manager.cancel(conversation_id, message.id)
    row.deleted_at = utc_now()
    await commit(session, request)
    for message in active:
        await manager.settle(message)
    return {"deleted": True}


@router.get("/conversations/{conversation_id}/contexts", response_model=list[ContextRead])
async def contexts(
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ContextRead]:
    manager = service(request, session, identity, workspace_id)
    await manager.conversation(conversation_id)
    rows = (
        await session.scalars(
            select(ResearchConversationContext)
            .where(
                ResearchConversationContext.conversation_id == conversation_id,
                ResearchConversationContext.workspace_id == workspace_id,
            )
            .order_by(ResearchConversationContext.ordinal.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return [manager.read_context(row) for row in rows]


@router.post(
    "/conversations/{conversation_id}/contexts", response_model=ContextRead, dependencies=[Write]
)
async def change_context(
    conversation_id: UUID,
    workspace_id: UUID,
    payload: ContextChange,
    request: Request,
    session: Session,
    identity: Identity,
) -> ContextRead:
    manager = service(request, session, identity, workspace_id)
    row = await manager.select_context(conversation_id, payload)
    await commit(session, request)
    return manager.read_context(row)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageRead])
async def messages(
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    context_id: UUID | None = None,
    after_ordinal: Annotated[int, Query(ge=-1, le=9223372036854775807)] = -1,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    recent: bool = False,
    before_ordinal: Annotated[int | None, Query(ge=0, le=9223372036854775807)] = None,
) -> list[MessageRead]:
    manager = service(request, session, identity, workspace_id)
    await manager.conversation(conversation_id)
    query = select(ResearchConversationMessage).where(
        ResearchConversationMessage.conversation_id == conversation_id,
        ResearchConversationMessage.workspace_id == workspace_id,
        ResearchConversationMessage.ordinal > after_ordinal,
    )
    if context_id:
        await manager.context(conversation_id, context_id)
        query = query.where(ResearchConversationMessage.context_id == context_id)
    if before_ordinal is not None:
        query = query.where(ResearchConversationMessage.ordinal < before_ordinal)
    rows = list(
        (
            await session.scalars(
                query.order_by(
                    ResearchConversationMessage.ordinal.desc()
                    if recent
                    else ResearchConversationMessage.ordinal
                ).limit(limit)
            )
        ).all()
    )
    if recent:
        rows.reverse()
    return await manager.read_messages(rows)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageRead,
    status_code=202,
    dependencies=[Write],
)
async def submit(
    conversation_id: UUID,
    workspace_id: UUID,
    payload: MessageSubmit,
    request: Request,
    session: Session,
    identity: Identity,
) -> MessageRead:
    manager = service(request, session, identity, workspace_id)
    try:
        row = await manager.submit(conversation_id, payload)
        await commit(session, request)
    except BaseException:
        reservations = session.info.pop("copilot_reservations", set())
        await session.rollback()
        for identifier in reservations:
            await finish_credit(session, request.app.state.settings, identifier, success=False)
        raise
    return await manager.read_message(row)


@router.get("/conversations/{conversation_id}/messages/{message_id}", response_model=MessageRead)
async def read_message(
    conversation_id: UUID,
    message_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> MessageRead:
    manager = service(request, session, identity, workspace_id)
    return await manager.read_message(await manager.message(conversation_id, message_id))


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/cancel", response_model=MessageRead
)
async def cancel_message(
    conversation_id: UUID,
    message_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
) -> MessageRead:
    manager = service(request, session, identity, workspace_id)
    row = await manager.cancel(conversation_id, message_id)
    await commit(session, request)
    await manager.settle(row)
    return await manager.read_message(row)


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/retry",
    response_model=MessageRead,
    status_code=202,
    dependencies=[Write],
)
async def retry(
    conversation_id: UUID,
    message_id: UUID,
    workspace_id: UUID,
    payload: MessageRetry,
    request: Request,
    session: Session,
    identity: Identity,
) -> MessageRead:
    manager = service(request, session, identity, workspace_id)
    old = await manager.message(conversation_id, message_id)
    if old.reply_to_id is None:
        raise AppError(
            409,
            "copilot_retry_unavailable",
            "This message is not a generated conversational response.",
        )
    parent = await manager.message(conversation_id, old.reply_to_id)
    try:
        row = await manager.submit(
            conversation_id,
            MessageSubmit(
                request_id=payload.request_id, context_id=payload.context_id, text=parent.text or ""
            ),
            retry_of=message_id,
        )
        await commit(session, request)
    except BaseException:
        reservations = session.info.pop("copilot_reservations", set())
        await session.rollback()
        for identifier in reservations:
            await finish_credit(session, request.app.state.settings, identifier, success=False)
        raise
    return await manager.read_message(row)


@router.get("/conversations/{conversation_id}/messages/{message_id}/events", response_model=None)
async def events(
    conversation_id: UUID,
    message_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    after: Annotated[int, Query(ge=0, le=2147483647)] = 0,
    stream: bool = False,
) -> StreamingResponse | list[dict[str, object]]:
    manager = service(request, session, identity, workspace_id)
    await manager.message(conversation_id, message_id)
    last_id = request.headers.get("last-event-id")
    if last_id:
        try:
            cursor = int(last_id)
            if cursor < 0 or cursor > 2147483647:
                raise ValueError("Invalid event cursor")
            after = max(after, cursor)
        except ValueError:
            raise AppError(
                422, "copilot_event_cursor", "Progress event cursor is invalid."
            ) from None

    async def fetch_events(reading: AsyncSession, cursor: int) -> list[ProgressEvent]:
        scoped = service(request, reading, identity, workspace_id)
        await scoped.message(conversation_id, message_id)
        rows = (
            await reading.scalars(
                select(ResearchConversationEvent)
                .where(
                    ResearchConversationEvent.message_id == message_id,
                    ResearchConversationEvent.workspace_id == workspace_id,
                    ResearchConversationEvent.ordinal > cursor,
                )
                .order_by(ResearchConversationEvent.ordinal)
                .limit(50)
            )
        ).all()
        return [
            ProgressEvent(
                id=str(row.ordinal),
                event=row.event,
                message_id=message_id,
                status=row.status,
                stage=row.stage,
                created_at=row.created_at,
            )
            for row in rows
        ]

    if not stream:
        return [
            row.model_dump(mode="json", by_alias=True) for row in await fetch_events(session, after)
        ]
    await session.rollback()
    factory = get_async_session_factory()
    if factory is None:
        raise AppError(
            503,
            "copilot_stream_unavailable",
            "Progress streaming requires a configured database session factory.",
        )

    async def generate() -> AsyncIterator[str]:
        cursor = after
        for _ in range(30):
            if await request.is_disconnected():
                return
            async with factory() as reading:
                rows = await fetch_events(reading, cursor)
            for row in rows:
                cursor = int(row.id)
                yield f"id: {row.id}\nevent: {row.event}\ndata: {row.model_dump_json(by_alias=True)}\n\n"
                if row.event in {"completed", "failed", "cancelled"}:
                    return
            if not rows:
                yield ": progress heartbeat\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations/{conversation_id}/export")
async def export(
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    session: Session,
    identity: Identity,
    after_ordinal: Annotated[int, Query(ge=-1, le=9223372036854775807)] = -1,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> JSONResponse:
    manager = service(request, session, identity, workspace_id)
    parent = await manager.conversation(conversation_id)
    rows = await messages(
        conversation_id,
        workspace_id,
        request,
        session,
        identity,
        after_ordinal=after_ordinal,
        limit=limit,
    )
    ids = {row.context_id for row in rows}
    if parent.current_context_id is not None:
        ids.add(parent.current_context_id)
    versions = (
        await session.scalars(
            select(ResearchConversationContext)
            .where(
                ResearchConversationContext.conversation_id == conversation_id,
                ResearchConversationContext.workspace_id == workspace_id,
                ResearchConversationContext.id.in_(ids),
            )
            .order_by(ResearchConversationContext.ordinal)
        )
    ).all()
    return JSONResponse(
        {
            "contextVersions": [
                manager.read_context(row).model_dump(mode="json", by_alias=True) for row in versions
            ],
            "contract": "research_conversation_export_v1",
            "conversation": manager.read_conversation(parent).model_dump(
                mode="json", by_alias=True
            ),
            "messages": [row.model_dump(mode="json", by_alias=True) for row in rows],
            "nextOrdinal": rows[-1].ordinal if len(rows) == limit else None,
            "limitations": [
                "Conversation text is not authoritative market evidence. Original citations, context versions and numerical paths are preserved."
            ],
        }
    )


class ExternalRequest(Contract):
    context: ContextSelection
    tool: ToolRequest


@router.post("/read-tools", response_model=ToolResult)
async def external_read_tool(
    payload: ExternalRequest, request: Request, session: Session, identity: Identity
) -> ToolResult:
    return await ReadOnlyResearchGateway(session, request.app.state.settings, identity).invoke(
        payload.context, payload.tool
    )
