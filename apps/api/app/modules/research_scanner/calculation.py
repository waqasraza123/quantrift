import asyncio
from threading import Event
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.modules.indicator_studio.contracts import CalculationRequest, CalculationResponse
from app.modules.indicator_studio.datasets import HistoricalFrame, instrument, load_frame
from app.modules.indicator_studio.engine import calculate_observation
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicator_studio.service import StudioRuntime
from app.modules.indicators.native import CALCULATION_VERSION
from app.modules.market_research.schemas import FrameQuality
from app.modules.research_scanner.contracts import DISCOVERY_VERSION
from app.modules.research_scanner.universe import public_spot


async def calculate_dataset(
    session: AsyncSession, settings: Settings, runtime: StudioRuntime, request: CalculationRequest
) -> tuple[CalculationResponse, ...]:
    if (
        request.candle_limit > settings.native_indicator_history_limit
        or len(request.configuration.indicators) > settings.native_indicator_max_instances
        or len(request.configuration.panes) > settings.native_indicator_max_panes
    ):
        raise AppError(
            422,
            "research_native_limits",
            "The registered research template exceeds current native indicator resource limits.",
        )
    symbol, source = await instrument(
        session, request.workspace_id, request.symbol_id, request.source_id
    )
    if not public_spot(source, symbol):
        raise AppError(
            409,
            "research_dataset_market",
            "The selected dataset must retain its public spot-market identity.",
        )
    frames: list[HistoricalFrame] = []
    for timeframe in request.configuration.comparison_timeframes:
        frames.append(
            await load_frame(
                session,
                request.workspace_id,
                symbol,
                source,
                timeframe,
                request.observation_at,
                request.candle_limit,
            )
        )
    results: list[CalculationResponse] = []
    for frame in frames:
        payload = request.model_copy(update={"timeframe": frame.identity.timeframe})
        async with runtime.semaphore:
            stop = Event()
            task = asyncio.create_task(
                asyncio.to_thread(
                    calculate_observation,
                    payload,
                    frame,
                    tuple(frames),
                    REGISTRY,
                    runtime.cache,
                    settings.native_indicator_workload_limit,
                    settings.native_indicator_overlay_limit,
                    stop,
                )
            )
            try:
                async with asyncio.timeout(settings.native_indicator_deadline_seconds):
                    results.append(await asyncio.shield(task))
            except (TimeoutError, asyncio.CancelledError):
                stop.set()
                await asyncio.gather(task, return_exceptions=True)
                raise
    return tuple(results)


async def verify_recorded_inputs(
    session: AsyncSession, recorded: dict[str, Any], request: CalculationRequest
) -> None:
    if (
        recorded.get("calculation_version") != CALCULATION_VERSION
        or recorded.get("discovery_version") != DISCOVERY_VERSION
    ):
        raise AppError(
            409,
            "research_calculation_version",
            "The original historical calculation version is unavailable; no implicit upgrade is permitted.",
        )
    symbol, source = await instrument(
        session, request.workspace_id, request.symbol_id, request.source_id
    )
    if not public_spot(source, symbol):
        raise AppError(
            409, "research_dataset_market", "Original public spot provenance is unavailable."
        )
    identities = [recorded["dataset"], *recorded["comparison_datasets"]]
    for identity in {item["timeframe"]: item for item in identities}.values():
        from app.modules.candles.timeframes import Timeframe

        frame = await load_frame(
            session,
            request.workspace_id,
            symbol,
            source,
            Timeframe(identity["timeframe"]),
            request.observation_at,
            request.candle_limit,
        )
        original_quality = (
            recorded["quality"]
            if identity["timeframe"] == recorded["dataset"]["timeframe"]
            else next(
                (
                    item["quality"]
                    for item in recorded["regimes"]
                    if item["timeframe"] == identity["timeframe"]
                ),
                None,
            )
        )
        if (
            original_quality is None
            or frame.identity.model_dump(mode="json") != identity
            or frame.quality != FrameQuality.model_validate(original_quality)
        ):
            raise AppError(
                409,
                "research_dataset_revision",
                "Original historical inputs changed; stored evidence is retained, but it cannot be silently replaced with revised chart data.",
            )
