import hashlib
from datetime import timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.job_queue.dispatcher import JobQueueDispatcher
from app.modules.job_queue.models import JobQueueItem
from app.modules.notifications.adapters.base import NotificationAdapter, NotificationAdapterRequest
from app.modules.notifications.models import NotificationMessage
from app.modules.research_scanner.channels import (
    InAppResearchAdapter,
    ResearchEmailAdapter,
    authorized_email_channel,
)
from app.modules.research_scanner.contracts import DeliveryAttempt, DeliveryReceipt, ScheduleWrite


async def deliver_message(
    session: AsyncSession,
    settings: Settings,
    job: JobQueueItem,
    message: NotificationMessage,
    preferences: ScheduleWrite,
    schedule_id: UUID,
    adapters: dict[str, NotificationAdapter] | None = None,
) -> None:
    attempt, owner = job.attempts, job.locked_by
    if message.status == "delivered":
        return
    if message.user_id is None:
        raise AppError(
            403, "research_delivery_owner", "Research delivery requires a recipient owner."
        )
    config: dict[str, object] = {}
    channel_id = schedule_id
    if message.channel == "email":
        if preferences.notifications.email_channel_id is None:
            raise AppError(409, "research_email_channel", "Research email channel is unavailable.")
        channel, recipient = await authorized_email_channel(
            session,
            message.workspace_id,
            message.user_id,
            preferences.notifications.email_channel_id,
        )
        channel_id, config = channel.id, {"verified_recipient": recipient}
    target_identity = hashlib.sha256(
        f"{channel_id}:{config.get('verified_recipient', 'in_app')}".encode()
    ).hexdigest()
    previous = DeliveryReceipt.model_validate(message.result_json or {})
    first_attempt = previous.first_attempt_at
    if previous.target_identity not in {None, target_identity}:
        raise AppError(
            409,
            "research_delivery_target_changed",
            "The original delivery target changed; a historical digest cannot silently change recipients.",
        )
    if (
        message.channel == "email"
        and first_attempt is not None
        and (utc_now() - first_attempt).total_seconds()
        > settings.scheduled_research_delivery_retry_window_seconds
    ):
        message.status = "failed"
        message.error_message = "Automatic email retries stopped after the bounded delivery window; review provider history before resending."
        await session.flush()
        raise AppError(
            409,
            "research_delivery_window",
            "Automatic email delivery window expired; provider history requires review.",
        )
    if message.attempts >= settings.scheduled_research_retry_limit:
        message.status = "failed"
        message.error_message = "Research delivery exhausted its bounded provider attempts."
        await session.flush()
        raise AppError(
            409,
            "research_delivery_attempts",
            "Research delivery exhausted its bounded provider attempts.",
        )
    providers: dict[str, NotificationAdapter] = (
        adapters
        if adapters is not None
        else {"in_app": InAppResearchAdapter(), "email": ResearchEmailAdapter(settings)}
    )
    provider = providers.get(message.channel)
    if provider is None:
        raise AppError(
            409, "research_delivery_provider", "Research delivery provider is unavailable."
        )
    job.locked_until = max(
        job.locked_until or utc_now(),
        utc_now()
        + timedelta(
            seconds=max(
                settings.job_queue_lock_seconds,
                settings.scheduled_research_job_deadline_seconds + 60,
                settings.resend_timeout_seconds + 30,
            )
        ),
    )
    message.status = "sending"
    message.attempts += 1
    message.last_attempted_at = utc_now()
    history = (
        *previous.history,
        DeliveryAttempt(
            at=message.last_attempted_at, attempt=message.attempts, provider=message.channel
        ),
    )
    receipt = DeliveryReceipt(
        first_attempt_at=first_attempt or message.last_attempted_at,
        target_identity=target_identity,
        provider=message.channel,
        history=history,
    )
    message.result_json = receipt.model_dump(mode="json")
    await JobQueueDispatcher(session).leased_record(job.id, attempt, owner)
    await session.commit()
    result = await provider.deliver(
        NotificationAdapterRequest(
            workspace_id=message.workspace_id,
            event_id=message.id,
            channel_id=channel_id,
            event_type=message.event_type,
            severity="info",
            title=message.title,
            summary=message.body
            + "\n\n"
            + settings.auth_public_web_base_url.rstrip("/")
            + str(message.payload_json["url"]),
            payload_json=message.payload_json,
            config_json=config,
            secret_ref=None,
            timeout_seconds=settings.notification_delivery_timeout_seconds,
            user_agent=settings.notification_webhook_user_agent,
        )
    )
    await JobQueueDispatcher(session).leased_record(job.id, attempt, owner)
    history = (
        *receipt.history[:-1],
        receipt.history[-1].model_copy(
            update={"delivered": result.delivered, "provider_status": result.response_status_code}
        ),
    )
    message.result_json = receipt.model_copy(update={"history": history}).model_dump(mode="json")
    message.status = "delivered" if result.delivered else "failed"
    message.error_message = (
        None
        if result.delivered
        else "Research delivery was not confirmed; inspect configured channel availability."
    )
    message.delivered_at = utc_now() if result.delivered else None
    await session.flush()
    if not result.delivered:
        raise AppError(
            503,
            "research_delivery_retry",
            "Research delivery was not confirmed; a bounded delivery retry will not rerun research.",
        )
