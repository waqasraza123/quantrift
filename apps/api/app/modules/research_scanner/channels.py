from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.auth.email import RESEND_EMAILS_URL
from app.modules.auth.models import AuthPasswordCredential
from app.modules.notifications.adapters.base import (
    NotificationAdapter,
    NotificationAdapterRequest,
    NotificationAdapterResult,
)
from app.modules.notifications.models import NotificationDeliveryChannel
from app.modules.users.models import User


def email_available(settings: Settings) -> bool:
    return bool(
        settings.research_email_delivery_enabled
        and settings.auth_email_provider == "resend"
        and settings.resend_api_key
        and settings.auth_email_from_address
    )


async def authorized_email_channel(
    session: AsyncSession, workspace_id: UUID, user_id: UUID, channel_id: UUID
) -> tuple[NotificationDeliveryChannel, str]:
    channel = await session.scalar(
        select(NotificationDeliveryChannel).where(
            NotificationDeliveryChannel.id == channel_id,
            NotificationDeliveryChannel.workspace_id == workspace_id,
            NotificationDeliveryChannel.channel_type == "email",
            NotificationDeliveryChannel.status == "active",
        )
    )
    user = await session.get(User, user_id)
    credential = await session.scalar(
        select(AuthPasswordCredential).where(
            AuthPasswordCredential.user_id == user_id,
            AuthPasswordCredential.status == "active",
            AuthPasswordCredential.email_verified_at.is_not(None),
        )
    )
    if (
        channel is None
        or user is None
        or credential is None
        or credential.email.casefold() != user.email.casefold()
        or channel.config_json.get("research_digest_enabled") is not True
        or channel.config_json.get("provider") != "resend"
    ):
        raise AppError(
            403,
            "research_email_channel",
            "Choose an approved workspace research-email channel and verify your account email before opting in.",
        )
    return channel, credential.email


class InAppResearchAdapter(NotificationAdapter):
    channel_type = "in_app"

    async def deliver(self, request: NotificationAdapterRequest) -> NotificationAdapterResult:
        return NotificationAdapterResult(
            delivered=True, skipped=False, blocked=False, metadata_json={"provider": "in_app"}
        )


class ResearchEmailAdapter(NotificationAdapter):
    channel_type = "email"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.settings, self.client = settings, client

    async def deliver(self, request: NotificationAdapterRequest) -> NotificationAdapterResult:
        settings = self.settings
        if not email_available(settings) or settings.resend_api_key is None:
            return NotificationAdapterResult(
                delivered=False,
                skipped=True,
                blocked=False,
                error_message="Research email delivery is not configured.",
            )
        recipient = request.config_json.get("verified_recipient")
        if not isinstance(recipient, str):
            return NotificationAdapterResult(
                delivered=False,
                skipped=False,
                blocked=True,
                error_message="A verified research recipient is required.",
            )
        headers = {
            "Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}",
            "Idempotency-Key": f"quantrift-research/{request.event_id}",
            "Content-Type": "application/json",
        }
        body = {
            "from": settings.auth_email_from_address,
            "to": [recipient],
            "subject": request.title,
            "text": "\n".join(
                self.settings.auth_public_web_base_url.rstrip("/") + line
                if line.startswith("/terminal")
                else line
                for line in request.summary.splitlines()
            ),
        }
        try:
            if self.client is not None:
                response = await self.client.post(
                    RESEND_EMAILS_URL,
                    headers=headers,
                    json=body,
                    timeout=settings.resend_timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=settings.resend_timeout_seconds) as client:
                    response = await client.post(RESEND_EMAILS_URL, headers=headers, json=body)
            payload = response.json() if response.is_success else None
        except (httpx.HTTPError, ValueError):
            return NotificationAdapterResult(
                delivered=False,
                skipped=False,
                blocked=False,
                error_message="Research email provider did not confirm delivery.",
            )
        delivered = (
            isinstance(payload, dict) and isinstance(payload.get("id"), str) and bool(payload["id"])
        )
        return NotificationAdapterResult(
            delivered=delivered,
            skipped=False,
            blocked=False,
            response_status_code=response.status_code,
            error_message=None
            if delivered
            else "Research email provider did not confirm delivery.",
            metadata_json={"provider": "resend"},
        )
