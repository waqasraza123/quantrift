from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.ai_research.service import fingerprint
from app.modules.auth.identity import IdentityContext
from app.modules.auth.models import AuthApiKey
from app.modules.permissions.registry import Permission
from app.modules.research_copilot.context import SnapshotContextLoader
from app.modules.research_copilot.models import ResearchToolExecution
from app.modules.research_copilot.schemas import (
    SIMULATION_TOOLS,
    NATIVE_TOOLS,
    SCANNER_TOOLS,
    ContextSelection,
    ToolRequest,
    ToolResult,
)
from app.modules.research_copilot.tools import ResearchToolRegistry


class ReadOnlyResearchGateway:
    def __init__(
        self, session: AsyncSession, settings: Settings, identity: IdentityContext
    ) -> None:
        self.session, self.settings, self.identity = session, settings, identity

    async def invoke(self, context: ContextSelection, request: ToolRequest) -> ToolResult:
        if request.name in SCANNER_TOOLS or (request.arguments.evidence_id or "").startswith(
            "scanner:"
        ):
            raise AppError(
                403,
                "scanner_external_denied",
                "Private research digests are excluded from external integrations.",
            )
        if request.name in NATIVE_TOOLS or (request.arguments.evidence_id or "").startswith(
            "native:"
        ):
            raise AppError(
                403,
                "native_external_denied",
                "Native indicator evidence is excluded from external research integration.",
            )
        if request.name in SIMULATION_TOOLS or context.simulation_id is not None:
            raise AppError(
                403,
                "paper_external_denied",
                "Virtual accounting and private simulations are excluded from external research integration.",
            )
        if not self.settings.research_copilot_external_enabled:
            raise AppError(
                503,
                "copilot_external_disabled",
                "External read-only research integration is disabled.",
            )
        credential = self.identity.api_key
        if credential is None or credential.workspace_id is None:
            raise AppError(
                401,
                "copilot_read_key_required",
                "A dedicated workspace-scoped read-only API credential is required.",
            )
        expected_workspace = credential.workspace_id
        key = await self.session.scalar(
            select(AuthApiKey)
            .where(AuthApiKey.id == credential.id)
            .execution_options(populate_existing=True)
        )
        allowed = {
            Permission.ANALYSIS_READ.value,
            Permission.MARKET_DATA_READ.value,
            Permission.WORKSPACE_READ.value,
        }
        if (
            key is None
            or key.status != "active"
            or key.workspace_id != expected_workspace
            or (key.expires_at is not None and key.expires_at <= utc_now())
            or Permission.ANALYSIS_READ.value not in key.scopes_json
            or not set(key.scopes_json).issubset(allowed)
        ):
            raise AppError(
                403,
                "copilot_read_key_scope",
                "Credential is revoked, expired or has scopes outside the approved read-only contract.",
            )
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {"scope": f"copilot_external:{key.workspace_id}"},
        )
        count = await self.session.scalar(
            select(func.count())
            .select_from(ResearchToolExecution)
            .where(
                ResearchToolExecution.workspace_id == key.workspace_id,
                ResearchToolExecution.api_key_id.is_not(None),
                ResearchToolExecution.created_at >= utc_now() - timedelta(minutes=1),
            )
        )
        if (count or 0) >= self.settings.research_copilot_external_per_minute:
            raise AppError(
                429, "copilot_external_rate_limit", "Read-only research request limit was reached."
            )
        resolved = await SnapshotContextLoader(
            self.session, self.settings, key.workspace_id
        ).resolve(context)
        record = ResearchToolExecution(
            id=uuid4(),
            workspace_id=key.workspace_id,
            api_key_id=key.id,
            identity_key=fingerprint(
                {
                    "context": resolved.model_dump(mode="json"),
                    "request": request.model_dump(mode="json"),
                }
            ),
            name=request.name,
            status="started",
            scope_json=resolved.model_dump(mode="json"),
            arguments_json=request.arguments.model_dump(mode="json"),
        )
        self.session.add(record)
        await self.session.commit()
        try:
            result = await ResearchToolRegistry(
                self.session,
                self.settings,
                resolved,
                allowed_snapshot_ids=frozenset(
                    identifier
                    for identifier in (
                        resolved.selection.snapshot_id,
                        request.arguments.other_snapshot_id,
                    )
                    if identifier is not None
                ),
            ).invoke(request)
            if (
                len(result.model_dump_json().encode())
                > self.settings.research_copilot_max_context_bytes
            ):
                result = ToolResult(
                    name=request.name,
                    status="BUDGET_EXCEEDED",
                    limitations=("Research exceeds the configured integration payload limit.",),
                )
        except AppError:
            result = ToolResult(
                name=request.name,
                status="INCOMPATIBLE",
                limitations=(
                    "Requested research could not be retrieved within this approved read-only context.",
                ),
            )
        record.status, record.result_json = "completed", result.model_dump(mode="json")
        await self.session.commit()
        return result
