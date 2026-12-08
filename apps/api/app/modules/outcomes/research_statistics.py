import hashlib
from decimal import Decimal, localcontext
from typing import Literal

from pydantic import ConfigDict, Field

from app.core.schemas import ApiSchema
from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe, timeframe_duration
from app.modules.market_research.fingerprint import research_input_hash
from app.modules.market_research.schemas import ResearchSnapshot
from app.modules.outcomes.research import evaluate_research_outcomes


class ResearchOutcomeDefinition(ApiSchema):
    model_config = ConfigDict(frozen=True, extra="forbid")
    version: Literal["research_outcomes_v2"] = "research_outcomes_v2"
    directional_threshold_pct: Decimal = Field(default=Decimal("0.25"), gt=0, le=50)
    range_tolerance_atr: Decimal = Field(default=Decimal("0.25"), ge=0, le=5)
    mean_distance_reduction: Decimal = Field(default=Decimal("0.5"), gt=0, le=1)

    @property
    def identity(self) -> str:
        digest = hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:32]
        return f"{self.version}:{digest}"


def evaluate_statistical_outcomes(
    snapshot: ResearchSnapshot, future: list[Candle], definition: ResearchOutcomeDefinition
) -> dict[str, object]:
    result = evaluate_research_outcomes(snapshot, future)
    frame = snapshot.lower
    reference = frame.reference_close
    if reference is None or reference <= 0:
        raise ValueError("A positive historical reference close is required")
    with localcontext() as context:
        context.prec = 60
        change = (future[-1].close - reference) / reference * 100
        upward = max(Decimal(0), (max(row.high for row in future) - reference) / reference * 100)
        downward = min(Decimal(0), (min(row.low for row in future) - reference) / reference * 100)
        previous = reference
        squared_log_returns = Decimal(0)
        for row in future:
            squared_log_returns += (row.close / previous).ln() ** 2
            previous = row.close
        volatility = squared_log_returns.sqrt() * 100
        mean = frame.deviations.reference_mean
        initial_distance = abs(reference - mean) if mean is not None else None
        final_distance = abs(future[-1].close - mean) if mean is not None else None
        toward_mean = (
            final_distance <= initial_distance * (1 - definition.mean_distance_reduction)
            if initial_distance is not None and initial_distance > 0 and final_distance is not None
            else None
        )
        tolerance = (frame.atr or Decimal(0)) * definition.range_tolerance_atr
        low, high = frame.structure.range_low, frame.structure.range_high
        range_intact = (
            min(row.low for row in future) >= low - tolerance
            and max(row.high for row in future) <= high + tolerance
            if low is not None and high is not None
            else None
        )
        active = [
            pattern for pattern in frame.patterns if pattern.status in {"confirmed", "provisional"}
        ]
        boundaries = [
            any(
                row.low < pattern.level - pattern.tolerance
                if pattern.side == "low"
                else row.high > pattern.level + pattern.tolerance
                for row in future
            )
            for pattern in active
        ]
        horizon_closed = future[-1].timestamp + timeframe_duration(
            Timeframe(snapshot.lower_timeframe)
        )
        pattern_active = [
            not any(
                row.close < pattern.level - pattern.tolerance
                if pattern.side == "low"
                else row.close > pattern.level + pattern.tolerance
                for row in future
            )
            and horizon_closed < pattern.expires_at
            for pattern in active
        ]
        direction = (
            Decimal(1)
            if frame.trend == "UPTREND"
            else Decimal(-1)
            if frame.trend == "DOWNTREND"
            else None
        )
        classifications = {
            "continuation": direction * change >= definition.directional_threshold_pct
            if direction is not None
            else None,
            "reversal": direction * change <= -definition.directional_threshold_pct
            if direction is not None
            else None,
            "range_maintained": range_intact,
            "boundary_exceeded": any(boundaries) if active else None,
            "returned_toward_mean": toward_mean,
            "pattern_remained_active": all(pattern_active) if active else None,
        }
    result.update(
        {
            "version": definition.identity,
            "futureInputHash": research_input_hash(future, {}, {}),
            "definition": definition.model_dump(mode="json", by_alias=True),
            "outcomeStartAt": future[0].timestamp.isoformat(),
            "outcomeEndAt": horizon_closed.isoformat(),
            "measurements": {
                "changePct": str(change),
                "maximumUpwardPct": str(upward),
                "maximumDownwardPct": str(downward),
                "realizedVolatilityPct": str(volatility),
                "historicalMean": str(mean) if mean is not None else None,
                "initialMeanDistance": str(initial_distance)
                if initial_distance is not None
                else None,
                "finalMeanDistance": str(final_distance) if final_distance is not None else None,
            },
            "classifications": classifications,
            "patternActivity": [
                {"patternId": pattern.id, "remainedActive": remained, "boundaryExceeded": exceeded}
                for pattern, remained, exceeded in zip(
                    active, pattern_active, boundaries, strict=True
                )
            ],
        }
    )
    return result
