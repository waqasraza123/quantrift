from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, localcontext
from uuid import UUID

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import HistoricalZone
from app.modules.indicators.native.parameters import StructureParameters, ZoneParameters
from app.modules.market_research.configuration import ResearchConfiguration
from app.modules.market_research.engine import MarketResearchEngine
from app.modules.market_research.quality import available_window
from app.modules.market_research.schemas import FrameResearch, SwingObservation


@dataclass(frozen=True)
class ResearchArtifacts:
    frame: FrameResearch
    zones: tuple[HistoricalZone, ...]


class HistoricalResearchAdapter:
    def __init__(
        self, candles: list[Candle], observation_at: datetime, conflicts: tuple[UUID, ...] = ()
    ) -> None:
        self.candles, self.observation_at, self.conflicts = candles, observation_at, conflicts
        self.cache: dict[str, ResearchArtifacts] = {}
        self.frames: dict[str, tuple[list[Candle], FrameResearch]] = {}

    def resolve(self, parameters: StructureParameters) -> ResearchArtifacts:
        key = parameters.model_dump_json()
        found = self.cache.get(key)
        if found is not None:
            return found
        first = self.candles[0]
        core = StructureParameters.model_validate(
            {name: getattr(parameters, name) for name in StructureParameters.model_fields}
        )
        frame_key = core.model_dump_json()
        cached_frame = self.frames.get(frame_key)
        if cached_frame is None:
            config = ResearchConfiguration(
                higher_timeframe=Timeframe.FOUR_HOURS,
                lower_timeframe=Timeframe.FIVE_MINUTES,
                candle_window=max(100, parameters.lookback),
                swing_left=parameters.left,
                swing_right=parameters.confirmation,
                price_atr_tolerance=parameters.atr_tolerance,
                max_observations=150,
            )
            rows, quality = available_window(
                self.candles,
                first.workspace_id,
                first.symbol_id,
                first.source_id,
                Timeframe(first.timeframe),
                self.observation_at,
                parameters.lookback,
                self.conflicts,
            )
            with localcontext() as calculation_context:
                calculation_context.prec = 60
                frame = MarketResearchEngine().build_frame(
                    rows, first.timeframe, quality, config, None
                )
            self.frames[frame_key] = rows, frame
        else:
            rows, frame = cached_frame
        zones = (
            cluster_zones(rows, frame.structure.swings, frame.atr, self.observation_at, parameters)
            if isinstance(parameters, ZoneParameters) and rows
            else ()
        )
        found = ResearchArtifacts(frame, zones)
        self.cache[key] = found
        return found


@dataclass
class PivotCluster:
    anchor: Decimal
    pivots: list[SwingObservation]


def cluster_zones(
    candles: list[Candle],
    pivots: tuple[SwingObservation, ...],
    atr: Decimal | None,
    cutoff: datetime,
    parameters: ZoneParameters,
) -> tuple[HistoricalZone, ...]:
    if atr is None or atr <= 0 or not candles:
        return ()
    width = atr * parameters.half_width_atr
    eligible = sorted(
        (
            pivot
            for pivot in pivots
            if pivot.status == "confirmed"
            and pivot.confirmed_at is not None
            and pivot.confirmed_at <= cutoff
        ),
        key=lambda pivot: (pivot.occurred_at, pivot.kind, pivot.id),
        reverse=True,
    )
    clusters: list[PivotCluster] = []
    for pivot in eligible:
        cluster = next((item for item in clusters if abs(item.anchor - pivot.price) <= width), None)
        if cluster is None:
            clusters.append(PivotCluster(pivot.price, [pivot]))
        elif all(
            abs(existing.index - pivot.index) >= parameters.min_separation
            for existing in cluster.pivots
        ):
            cluster.pivots.append(pivot)
    candidates: list[HistoricalZone] = []
    with localcontext() as context:
        context.prec = 50
        for cluster in clusters:
            if len(cluster.pivots) < parameters.min_tests:
                continue
            ordered = sorted(cluster.pivots, key=lambda pivot: (pivot.occurred_at, pivot.id))
            age = len(candles) - 1 - ordered[-1].index
            recency = Decimal(2) ** (-Decimal(max(0, age)) / parameters.half_life)
            score = (
                parameters.touch_weight * Decimal(len(ordered)).sqrt()
                + parameters.recency_weight * recency
            )
            highs = sum(pivot.kind == "high" for pivot in ordered)
            candidates.append(
                HistoricalZone(
                    id=f"zone:{ordered[-1].id}",
                    anchor=cluster.anchor,
                    lower=cluster.anchor - width,
                    upper=cluster.anchor + width,
                    score=score,
                    high_tests=highs,
                    low_tests=len(ordered) - highs,
                    distinct_tests=len(ordered),
                    first_observation=ordered[0].occurred_at,
                    most_recent_observation=ordered[-1].occurred_at,
                    available_at=cutoff,
                    observation_cutoff=cutoff,
                    pivot_ids=tuple(pivot.id for pivot in ordered),
                    explanation=f"{len(ordered)} distinct confirmed pivot observations ({highs} highs and {len(ordered) - highs} lows), separated by at least {parameters.min_separation} candles. Fixed anchor; width uses ATR at the selected cutoff. Score {score:.4f} measures historical importance, not the probability of holding. Retrospective zone identified at {cutoff.isoformat()}.",
                )
            )
    candidates.sort(
        key=lambda zone: (
            -zone.score,
            -zone.most_recent_observation.timestamp(),
            zone.anchor,
            zone.id,
        )
    )
    selected: list[HistoricalZone] = []
    for candidate in candidates:
        if all(
            candidate.upper < previous.lower or candidate.lower > previous.upper
            for previous in selected
        ):
            selected.append(candidate)
        if len(selected) == parameters.max_zones:
            break
    return tuple(selected)
