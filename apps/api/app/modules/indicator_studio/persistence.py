from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.core.time import utc_now
from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import (
    DrawingRead,
    DrawingWrite,
    ProfileRead,
    ProfileWrite,
    StudioConfiguration,
)
from app.modules.indicator_studio.datasets import instrument
from app.modules.indicator_studio.models import (
    NativeChartDrawing,
    NativeIndicatorProfile,
    NativeStudioPreference,
)
from app.modules.indicator_studio.registry import REGISTRY


class StudioPersistence:
    def __init__(
        self, session: AsyncSession, settings: Settings, workspace_id: UUID, user_id: UUID
    ) -> None:
        self.session, self.settings, self.workspace_id, self.user_id = (
            session,
            settings,
            workspace_id,
            user_id,
        )

    async def lock(self) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"native-studio:{self.workspace_id}:{self.user_id}"},
        )

    def configuration(self, value: StudioConfiguration) -> StudioConfiguration:
        normalized = REGISTRY.validate_configuration(value)
        if (
            normalized.historical_context is not None
            and normalized.historical_context.observation_at > utc_now()
        ):
            raise AppError(
                422, "native_profile_future_context", "Saved chart context must be historical."
            )
        if (
            normalized.historical_context is not None
            and normalized.historical_context.workspace_id != self.workspace_id
        ):
            raise AppError(
                422,
                "native_profile_context_scope",
                "Saved historical context must belong to this workspace.",
            )
        if (
            len(normalized.indicators) > self.settings.native_indicator_max_instances
            or len(normalized.panes) > self.settings.native_indicator_max_panes
        ):
            raise AppError(422, "native_configuration_limit", "Reduce the indicator or pane count.")
        if len(normalized.model_dump_json().encode()) > 100000:
            raise AppError(
                413, "native_configuration_size", "Configuration exceeds the import size limit."
            )
        return normalized

    @staticmethod
    def profile_read(row: NativeIndicatorProfile) -> ProfileRead:
        return ProfileRead(
            id=row.id,
            name=row.name,
            revision=row.revision,
            configuration=StudioConfiguration.model_validate(row.configuration_json),
            updated_at=row.updated_at,
        )

    async def profiles(self, limit: int, offset: int) -> list[ProfileRead]:
        rows = await self.session.scalars(
            select(NativeIndicatorProfile)
            .where(
                NativeIndicatorProfile.workspace_id == self.workspace_id,
                NativeIndicatorProfile.user_id == self.user_id,
            )
            .order_by(NativeIndicatorProfile.updated_at.desc(), NativeIndicatorProfile.id)
            .offset(offset)
            .limit(limit)
        )
        return [self.profile_read(row) for row in rows]

    async def save_profile(
        self, payload: ProfileWrite, identifier: UUID | None = None
    ) -> ProfileRead:
        normalized = self.configuration(payload.configuration)
        await self.lock()
        if identifier is None:
            count = await self.session.scalar(
                select(func.count())
                .select_from(NativeIndicatorProfile)
                .where(
                    NativeIndicatorProfile.workspace_id == self.workspace_id,
                    NativeIndicatorProfile.user_id == self.user_id,
                )
            )
            if (count or 0) >= self.settings.native_indicator_max_profiles:
                raise AppError(
                    409, "native_profile_limit", "Delete an unused profile before creating another."
                )
            row = NativeIndicatorProfile(
                id=uuid4(),
                workspace_id=self.workspace_id,
                user_id=self.user_id,
                name=payload.name.strip(),
                revision=1,
                configuration_json=normalized.model_dump(mode="json"),
            )
            self.session.add(row)
        else:
            row = await self.session.scalar(
                select(NativeIndicatorProfile)
                .where(
                    NativeIndicatorProfile.id == identifier,
                    NativeIndicatorProfile.workspace_id == self.workspace_id,
                    NativeIndicatorProfile.user_id == self.user_id,
                )
                .with_for_update()
            )
            if row is None:
                raise AppError(404, "native_profile_missing", "Profile not found.")
            if payload.expected_revision != row.revision:
                raise AppError(
                    409,
                    "native_profile_changed",
                    "Profile changed in another session. Reload before saving.",
                )
            row.name, row.configuration_json = (
                payload.name.strip(),
                normalized.model_dump(mode="json"),
            )
            row.revision += 1
        if not row.name:
            raise AppError(422, "native_profile_name", "Choose a nonempty profile name.")
        await self.session.flush()
        await self.session.refresh(row)
        return self.profile_read(row)

    async def delete_profile(self, identifier: UUID, revision: int) -> None:
        result = await self.session.execute(
            delete(NativeIndicatorProfile)
            .where(
                NativeIndicatorProfile.id == identifier,
                NativeIndicatorProfile.workspace_id == self.workspace_id,
                NativeIndicatorProfile.user_id == self.user_id,
                NativeIndicatorProfile.revision == revision,
            )
            .returning(NativeIndicatorProfile.id)
        )
        if result.scalar_one_or_none() is None:
            raise AppError(
                409,
                "native_profile_changed",
                "Profile is missing or has changed. Reload before deleting.",
            )

    async def preference(self) -> NativeStudioPreference | None:
        return await self.session.scalar(
            select(NativeStudioPreference).where(
                NativeStudioPreference.workspace_id == self.workspace_id,
                NativeStudioPreference.user_id == self.user_id,
            )
        )

    async def save_preference(
        self, configuration: StudioConfiguration, revision: int | None
    ) -> NativeStudioPreference:
        normalized = self.configuration(configuration)
        await self.lock()
        row = await self.preference()
        if row is None:
            if revision is not None:
                raise AppError(
                    409, "native_preference_changed", "Reload the current layout before saving."
                )
            row = NativeStudioPreference(
                workspace_id=self.workspace_id,
                user_id=self.user_id,
                configuration_json=normalized.model_dump(mode="json"),
                revision=1,
            )
            self.session.add(row)
        else:
            if revision != row.revision:
                raise AppError(
                    409,
                    "native_preference_changed",
                    "Layout changed in another session; reload before saving.",
                )
            row.configuration_json, row.revision = (
                normalized.model_dump(mode="json"),
                row.revision + 1,
            )
        await self.session.flush()
        return row

    @staticmethod
    def drawing_read(row: NativeChartDrawing) -> DrawingRead:
        return DrawingRead.model_validate(
            {
                **row.drawing_json,
                "id": row.id,
                "revision": row.revision,
                "deleted": row.deleted,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )

    async def drawings(
        self,
        symbol_id: UUID,
        source_id: UUID,
        timeframe: Timeframe,
        observation: datetime,
        include_deleted: bool,
    ) -> list[DrawingRead]:
        query = select(NativeChartDrawing).where(
            NativeChartDrawing.workspace_id == self.workspace_id,
            NativeChartDrawing.user_id == self.user_id,
            NativeChartDrawing.symbol_id == symbol_id,
            NativeChartDrawing.source_id == source_id,
            NativeChartDrawing.timeframe == timeframe.value,
            NativeChartDrawing.observation_at <= observation,
        )
        if not include_deleted:
            query = query.where(NativeChartDrawing.deleted.is_(False))
        rows = await self.session.scalars(
            query.order_by(NativeChartDrawing.created_at.desc(), NativeChartDrawing.id).limit(
                self.settings.native_indicator_max_drawings * 2
            )
        )
        return [self.drawing_read(row) for row in rows]

    async def save_drawing(self, payload: DrawingWrite) -> DrawingRead:
        if payload.observation_at > utc_now():
            raise AppError(422, "native_drawing_future", "Drawing context cannot be in the future.")
        symbol, source = await instrument(
            self.session, self.workspace_id, payload.symbol_id, payload.source_id
        )
        await self.lock()
        row = await self.session.scalar(
            select(NativeChartDrawing)
            .where(
                NativeChartDrawing.id == payload.id,
                NativeChartDrawing.workspace_id == self.workspace_id,
                NativeChartDrawing.user_id == self.user_id,
            )
            .with_for_update()
        )
        content = payload.model_dump(mode="json", exclude={"expected_revision"})
        market = source.config_json.get("market")
        content.update(
            {
                "exchange": source.provider,
                "market": market if isinstance(market, str) else symbol.market_type,
            }
        )
        if row is None:
            if payload.expected_revision is not None:
                raise AppError(
                    404,
                    "native_drawing_missing",
                    "Drawing is unavailable or belongs to another user.",
                )
            count = await self.session.scalar(
                select(func.count())
                .select_from(NativeChartDrawing)
                .where(
                    NativeChartDrawing.workspace_id == self.workspace_id,
                    NativeChartDrawing.user_id == self.user_id,
                    NativeChartDrawing.deleted.is_(False),
                )
            )
            if (count or 0) >= self.settings.native_indicator_max_drawings:
                raise AppError(
                    409, "native_drawing_limit", "Delete an existing drawing before adding another."
                )
            row = NativeChartDrawing(
                id=payload.id,
                workspace_id=self.workspace_id,
                user_id=self.user_id,
                symbol_id=payload.symbol_id,
                source_id=payload.source_id,
                timeframe=payload.timeframe.value,
                observation_at=payload.observation_at,
                drawing_json=content,
                revision=1,
                deleted=payload.deleted,
            )
            self.session.add(row)
        else:
            if payload.expected_revision != row.revision:
                raise AppError(
                    409,
                    "native_drawing_changed",
                    "Drawing changed in another session; reload it before editing.",
                )
            if (row.symbol_id, row.source_id, row.timeframe, row.observation_at) != (
                payload.symbol_id,
                payload.source_id,
                payload.timeframe.value,
                payload.observation_at,
            ):
                raise AppError(
                    409,
                    "native_drawing_context",
                    "A drawing's original historical context cannot be replaced.",
                )
            old = row.drawing_json
            if old.get("locked") and any(
                old.get(key) != content.get(key)
                for key in ("points", "text", "appearance", "tool", "deleted")
            ):
                raise AppError(
                    409,
                    "native_drawing_locked",
                    "Unlock this drawing before editing or deleting it.",
                )
            if row.deleted and not payload.deleted:
                count = await self.session.scalar(
                    select(func.count())
                    .select_from(NativeChartDrawing)
                    .where(
                        NativeChartDrawing.workspace_id == self.workspace_id,
                        NativeChartDrawing.user_id == self.user_id,
                        NativeChartDrawing.deleted.is_(False),
                    )
                )
                if (count or 0) >= self.settings.native_indicator_max_drawings:
                    raise AppError(
                        409,
                        "native_drawing_limit",
                        "Delete an active drawing before restoring another.",
                    )
            row.drawing_json, row.revision, row.deleted = content, row.revision + 1, payload.deleted
        await self.session.flush()
        await self.session.refresh(row)
        stale = (
            select(NativeChartDrawing.id)
            .where(
                NativeChartDrawing.workspace_id == self.workspace_id,
                NativeChartDrawing.user_id == self.user_id,
                NativeChartDrawing.deleted.is_(True),
            )
            .order_by(NativeChartDrawing.updated_at.desc(), NativeChartDrawing.id)
            .offset(self.settings.native_indicator_max_drawings)
        )
        await self.session.execute(
            delete(NativeChartDrawing).where(NativeChartDrawing.id.in_(stale))
        )
        return self.drawing_read(row)
