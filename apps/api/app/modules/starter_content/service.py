import logging
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.time import utc_now
from app.modules.candles.models import Candle
from app.modules.starter_content.builder import (
    SYMBOLS,
    TOTAL_STEPS,
    StarterContentBuilder,
    sample_source_id,
)
from app.modules.starter_content.models import WorkspaceStarterContent
from app.modules.starter_content.schemas import StarterContentRead
from app.modules.symbols.models import Symbol

logger = logging.getLogger(__name__)


class StarterContentService:
    def __init__(self, session: AsyncSession, settings: Settings, workspace_id: UUID) -> None:
        self.session = session
        self.settings = settings
        self.workspace_id = workspace_id

    async def status(self, can_initialize: bool) -> StarterContentRead:
        state = await self.session.get(
            WorkspaceStarterContent, self.workspace_id, populate_existing=True
        )
        source_id = state.source_id if state else None
        symbol_id = None
        if state and state.status == "ready":
            symbol_id = await self.session.scalar(
                select(Symbol.id).where(Symbol.symbol == SYMBOLS[0])
            )
        return StarterContentRead(
            status=state.status if state else "pending",
            step=state.step if state else 0,
            total_steps=TOTAL_STEPS,
            can_initialize=can_initialize,
            source_id=source_id,
            symbol_id=symbol_id,
            sample_data=source_id is not None,
            busy=bool(state and state.lease_until and state.lease_until > utc_now()),
        )

    async def advance(self, expected_step: int | None = None) -> StarterContentRead:
        lock_state = (
            select(WorkspaceStarterContent)
            .where(WorkspaceStarterContent.workspace_id == self.workspace_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        state = await self.session.scalar(lock_state)
        if state is None:
            await self.session.execute(
                insert(WorkspaceStarterContent)
                .values(workspace_id=self.workspace_id, status="pending", step=0)
                .on_conflict_do_nothing(index_elements=[WorkspaceStarterContent.workspace_id])
            )
            state = await self.session.scalar(lock_state)
        if state is None:
            raise RuntimeError("Starter state was not created")
        if (
            state.status != "pending"
            or (state.lease_until and state.lease_until > utc_now())
            or (expected_step is not None and expected_step != state.step)
        ):
            await self.session.rollback()
            return await self.status(True)
        if state.step == 0:
            existing = await self.session.scalar(
                select(Candle.id)
                .where(
                    Candle.workspace_id == self.workspace_id,
                    Candle.source_id != sample_source_id(self.workspace_id),
                )
                .limit(1)
            )
            if existing is not None:
                state.status = "existing_data"
                await self.session.commit()
                return await self.status(True)
        step = state.step
        lease_id = uuid4().hex
        state.lease_id = lease_id
        state.lease_until = utc_now() + timedelta(minutes=2)
        await self.session.commit()
        try:
            connection = await self.session.connection()
            async with AsyncSession(
                bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as step_session:
                await StarterContentBuilder(
                    step_session, self.settings, self.workspace_id
                ).prepare_step(step)
                await step_session.commit()
            checkpoint = await self.session.scalar(
                update(WorkspaceStarterContent)
                .where(
                    WorkspaceStarterContent.workspace_id == self.workspace_id,
                    WorkspaceStarterContent.lease_id == lease_id,
                    WorkspaceStarterContent.status == "pending",
                )
                .values(
                    step=step + 1,
                    source_id=sample_source_id(self.workspace_id),
                    status="ready" if step + 1 >= TOTAL_STEPS else "pending",
                    lease_id=None,
                    lease_until=None,
                )
                .returning(WorkspaceStarterContent.step)
            )
            if checkpoint is None:
                await self.session.rollback()
            else:
                await self.session.commit()
        except BaseException:
            try:
                await self.session.rollback()
                await self.session.execute(
                    update(WorkspaceStarterContent)
                    .where(
                        WorkspaceStarterContent.workspace_id == self.workspace_id,
                        WorkspaceStarterContent.lease_id == lease_id,
                    )
                    .values(lease_id=None, lease_until=None)
                )
                await self.session.commit()
            except (SQLAlchemyError, OSError, TimeoutError) as error:
                logger.warning(
                    "starter_lease_cleanup_failed", extra={"error_type": type(error).__name__}
                )
            raise
        return await self.status(True)

    async def disable(self) -> StarterContentRead:
        await self.session.execute(
            insert(WorkspaceStarterContent)
            .values(
                workspace_id=self.workspace_id,
                status="disabled",
                step=0,
            )
            .on_conflict_do_update(
                index_elements=[WorkspaceStarterContent.workspace_id],
                set_={"status": "disabled", "lease_id": None, "lease_until": None},
            )
        )
        await self.session.commit()
        return await self.status(True)
