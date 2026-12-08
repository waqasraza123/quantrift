from datetime import datetime
from decimal import Decimal

from app.modules.backtest_experiments.research.schemas import ResearchExperimentCreate
from app.modules.backtest_experiments.research.session_rules import research_timezone
from app.modules.market_research.evidence import observation_id
from app.modules.market_research.schemas import ResearchSnapshot


def session_labels(at: datetime, request: ResearchExperimentCreate) -> list[str]:
    labels = []
    for session in request.sessions:
        local = at.astimezone(research_timezone(session.timezone))
        minute = local.hour * 60 + local.minute
        included = (
            session.start_minute <= minute < session.end_minute
            if session.start_minute < session.end_minute
            else minute >= session.start_minute or minute < session.end_minute
        )
        if included:
            labels.append(session.name)
    return sorted(labels) or ["outside_configured_sessions"]


def deviation_bucket(value: Decimal | None, boundaries: tuple[Decimal, ...]) -> str | None:
    if value is None:
        return None
    for index, boundary in enumerate(boundaries):
        if value < boundary:
            return f"below_{boundary}" if index == 0 else f"{boundaries[index - 1]}_to_{boundary}"
    return f"at_least_{boundaries[-1]}"


def snapshot_features(
    snapshot: ResearchSnapshot, metadata: dict[str, object], request: ResearchExperimentCreate
) -> dict[str, object]:
    frame = snapshot.lower
    active = [
        pattern
        for pattern in frame.patterns
        if pattern.status == "confirmed"
        and pattern.first_observable_at <= snapshot.observation_at
        and (pattern.confirmed_at is None or pattern.confirmed_at <= snapshot.observation_at)
    ]
    patterns = [
        pattern
        for pattern in active
        if not request.pattern_types or pattern.kind in request.pattern_types
    ]
    logical_ids = sorted(
        {
            observation_id(
                str(snapshot.workspace_id),
                str(snapshot.symbol_id),
                str(snapshot.source_id),
                pattern.timeframe,
                pattern.kind,
                pattern.first_observable_at.isoformat(),
                *(pivot.occurred_at.isoformat() for pivot in pattern.pivots),
                snapshot.configuration_version,
            )
            for pattern in patterns
        }
    )
    z_score = frame.deviations.price_z_scores.get(str(request.deviation_period))
    return {
        "symbol": snapshot.symbol,
        "symbol_id": str(snapshot.symbol_id),
        "source_id": str(snapshot.source_id),
        "exchange": metadata["exchange"],
        "market_type": metadata["marketType"],
        "timeframes": f"{snapshot.higher_timeframe}/{snapshot.lower_timeframe}",
        "pattern_type": sorted({pattern.kind for pattern in active}),
        "logical_event_ids": logical_ids,
        "pattern_ids": [pattern.id for pattern in active],
        "momentum_disagreement": [
            pattern.kind for pattern in active if "momentum_disagreement" in pattern.kind
        ]
        + [
            "oscillator_disagreement"
            for fact in frame.evidence
            if fact.name == "oscillator_disagreement"
        ],
        "rsi_condition": list(frame.rsi.conditions),
        "macd_condition": list(frame.macd.conditions),
        "ppo_condition": list(frame.ppo.conditions),
        "higher_trend": snapshot.higher.trend,
        "higher_volatility": snapshot.higher.volatility,
        "higher_rsi_condition": list(snapshot.higher.rsi.conditions),
        "higher_macd_condition": list(snapshot.higher.macd.conditions),
        "higher_ppo_condition": list(snapshot.higher.ppo.conditions),
        "trend": frame.trend,
        "volatility": frame.volatility,
        "volume_condition": frame.volume.condition,
        "price_deviation": deviation_bucket(z_score, request.deviation_boundaries),
        "price_z": str(z_score) if z_score is not None else None,
        "rsi_value": str(frame.rsi.values["value"])
        if frame.rsi.values.get("value") is not None
        else None,
        "day_of_week": (
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        )[snapshot.observation_at.weekday()],
        "utc_session": session_labels(snapshot.observation_at, request),
        "configuration_version": snapshot.configuration_version,
        "quality": "READY"
        if frame.quality.status == snapshot.higher.quality.status == "READY"
        else "INCOMPLETE",
        "snapshot_input_hash": snapshot.input_hash,
        "engine_version": snapshot.engine_version,
    }


def cohort_matches(features: dict[str, object], request: ResearchExperimentCreate) -> bool:
    if request.pattern_types and not set(request.pattern_types).intersection(
        str(value) for value in read_values(features.get("pattern_type"))
    ):
        return False
    return all(
        set(rule.values).intersection(
            str(value) for value in read_values(features.get(rule.dimension))
        )
        for rule in request.cohort_filters
    )


def read_values(value: object) -> list[object]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def dimension_values(features: dict[str, object], dimensions: tuple[str, ...]) -> dict[str, str]:
    return {
        dimension: "|".join(sorted(str(value) for value in read_values(features.get(dimension))))
        or "UNAVAILABLE"
        for dimension in dimensions
    }
