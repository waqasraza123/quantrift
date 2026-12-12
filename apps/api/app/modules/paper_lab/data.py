from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_research.service import fingerprint
from app.modules.candle_ingestion_performance.models import CandleIngestionConflict
from app.modules.candles.models import Candle
from app.modules.candles.repository import CandleRepository
from app.modules.candles.timeframes import timeframe_duration
from app.modules.market_research.quality import invalid_candle_ids
from app.modules.paper_lab.models import PaperCandleReference, PaperSimulationRun
from app.modules.paper_lab.schemas import RunConfiguration


def candle_identity(row: Candle) -> str:
    return fingerprint(
        {
            "id": str(row.id),
            "workspace": str(row.workspace_id),
            "symbol": str(row.symbol_id),
            "source": str(row.source_id),
            "timeframe": row.timeframe,
            "timestamp": row.timestamp.astimezone(UTC).isoformat(),
            "final": row.is_final,
            "values": [
                candle_value(value)
                for value in (row.open, row.high, row.low, row.close, row.volume)
            ],
        }
    )


def candle_value(value: Decimal | int | None) -> str | None:
    if value is None:
        return None
    rendered = format(Decimal(value), "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered


async def window(
    session: AsyncSession,
    run: PaperSimulationRun,
    config: RunConfiguration,
    first: datetime,
    last: datetime,
    *,
    pinned: bool,
) -> dict[tuple[UUID, datetime], Candle]:
    rows = []
    for series in config.series:
        rows.extend(
            await CandleRepository(session).fetch_window(
                run.workspace_id,
                series.symbol_id,
                config.timeframe.value,
                first,
                last,
                series.source_id,
            )
        )
    conflicts = await session.scalar(
        select(CandleIngestionConflict.id)
        .where(
            CandleIngestionConflict.workspace_id == run.workspace_id,
            CandleIngestionConflict.timeframe == config.timeframe.value,
            CandleIngestionConflict.timestamp.between(first, last),
            CandleIngestionConflict.conflict_type == "final_conflict",
            or_(
                *(
                    and_(
                        CandleIngestionConflict.symbol_id == item.symbol_id,
                        CandleIngestionConflict.source_id == item.source_id,
                    )
                    for item in config.series
                )
            ),
        )
        .limit(1)
    )
    if conflicts or invalid_candle_ids(rows, config.timeframe):
        raise AppError(
            409,
            "paper_invalid_history",
            "Conflicted or invalid historical candles suspend simulation.",
        )
    indexed = {(row.symbol_id, row.timestamp): row for row in rows}
    count = (last - first) // timeframe_duration(config.timeframe) + 1
    if len(indexed) != count * len(config.series):
        raise AppError(
            409,
            "paper_missing_history",
            "A required finalized historical candle is missing; "
            "no virtual transaction was applied.",
        )
    if pinned:
        pins = (
            await session.scalars(
                select(PaperCandleReference).where(
                    PaperCandleReference.run_id == run.id,
                    PaperCandleReference.workspace_id == run.workspace_id,
                    PaperCandleReference.timestamp.between(first, last),
                )
            )
        ).all()
        if len(pins) != len(rows) or any(
            (row := indexed.get((pin.symbol_id, pin.timestamp))) is None
            or row.id != pin.candle_id
            or candle_identity(row) != pin.fingerprint
            for pin in pins
        ):
            raise AppError(
                409,
                "paper_changed_history",
                "Historical inputs differ from the immutable dataset references. "
                "Restore original inputs or explicitly create a new simulation version.",
            )
    return indexed
