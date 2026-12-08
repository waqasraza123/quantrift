import hashlib
from datetime import datetime
from decimal import Decimal, localcontext
from uuid import UUID

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import normalize_timestamp
from app.modules.market_regimes.research import classify_research_regime
from app.modules.market_research.configuration import ENGINE_VERSION, ResearchConfiguration
from app.modules.market_research.divergences import detect_divergences
from app.modules.market_research.evidence import evidence
from app.modules.market_research.fingerprint import research_input_hash
from app.modules.market_research.hypotheses import VOLUME_LIMITATION, build_hypotheses
from app.modules.market_research.measurements import describe_deviations, describe_volume
from app.modules.market_research.momentum import describe_oscillator, describe_rsi
from app.modules.market_research.patterns import detect_boundary_breaks, detect_double_structures
from app.modules.market_research.quality import available_window
from app.modules.market_research.schemas import (
    FrameQuality,
    FrameResearch,
    ResearchSnapshot,
    VolumeObservation,
)
from app.modules.market_research.series import calculate_research_series
from app.modules.market_research.structure import detect_structure
from app.modules.market_research.volume import swing_volume_comparison


class MarketResearchEngine:
    def __init__(self, frame_cache: dict[str, FrameResearch] | None = None) -> None:
        self.frame_cache = frame_cache

    def build(
        self,
        *,
        workspace_id: UUID,
        symbol_id: UUID,
        symbol: str,
        source_id: UUID,
        observation_at: datetime,
        candles: list[Candle],
        configuration: ResearchConfiguration,
        conflicts: dict[str, tuple[UUID, ...]] | None = None,
        taker_buy: dict[UUID, Decimal] | None = None,
    ) -> ResearchSnapshot:
        observation_at = normalize_timestamp(observation_at)
        candles = sorted(
            candles, key=lambda candle: (candle.timeframe, candle.timestamp, str(candle.id))
        )
        with localcontext() as context:
            context.prec = 60
            frames: list[FrameResearch] = []
            selected_candles: list[Candle] = []
            for timeframe in (configuration.higher_timeframe, configuration.lower_timeframe):
                rows, quality = available_window(
                    candles,
                    workspace_id,
                    symbol_id,
                    source_id,
                    timeframe,
                    observation_at,
                    configuration.candle_window,
                    (conflicts or {}).get(timeframe.value, ()),
                )
                selected_candles.extend(rows)
                cache_key = hashlib.sha256(
                    (
                        f"{workspace_id}:{symbol_id}:{source_id}:{timeframe.value}:"
                        + quality.model_dump_json()
                        + configuration.model_dump_json()
                        + research_input_hash(
                            rows,
                            {timeframe.value: (conflicts or {}).get(timeframe.value, ())},
                            taker_buy or {},
                        )
                    ).encode()
                ).hexdigest()
                frame = self.frame_cache.get(cache_key) if self.frame_cache is not None else None
                if frame is None:
                    frame = self.build_frame(
                        rows,
                        timeframe.value,
                        quality,
                        configuration,
                        (taker_buy or {}).get(rows[-1].id) if rows else None,
                    )
                    if self.frame_cache is not None:
                        self.frame_cache[cache_key] = frame
                frames.append(frame)
            higher, lower = frames
            facts = [item for frame in frames for item in frame.evidence]
            if (
                higher.trend in {"UPTREND", "DOWNTREND"}
                and lower.trend in {"UPTREND", "DOWNTREND"}
                and higher.trend != lower.trend
            ):
                refs = [
                    candle
                    for candle in candles
                    if candle.id
                    in {
                        ref.candle_id
                        for frame in frames
                        for item in frame.evidence[-1:]
                        for ref in item.references[-1:]
                    }
                ]
                if refs:
                    facts.append(
                        evidence(
                            "timeframe_disagreement",
                            "Higher and lower timeframe trends disagree.",
                            refs,
                            {"higher_trend": higher.trend, "lower_trend": lower.trend},
                            "contradiction",
                        )
                    )
            digest = research_input_hash(selected_candles, conflicts or {}, taker_buy or {})
            return ResearchSnapshot(
                workspace_id=workspace_id,
                symbol_id=symbol_id,
                symbol=symbol,
                source_id=source_id,
                observation_at=observation_at,
                higher_timeframe=configuration.higher_timeframe.value,
                lower_timeframe=configuration.lower_timeframe.value,
                higher=higher,
                lower=lower,
                supporting_evidence=tuple(item for item in facts if item.kind != "contradiction"),
                contradictory_evidence=tuple(
                    item for item in facts if item.kind == "contradiction"
                ),
                hypotheses=(*higher.hypotheses, *lower.hypotheses),
                warnings=tuple(
                    dict.fromkeys(
                        [
                            *higher.warnings,
                            *lower.warnings,
                            VOLUME_LIMITATION,
                            "Statistical distance is not a probability or a forecast.",
                        ]
                    )
                ),
                engine_version=ENGINE_VERSION,
                configuration_version=f"{configuration.version}:{configuration.revision}",
                configuration=configuration,
                input_hash=digest,
            )

    def build_frame(
        self,
        rows: list[Candle],
        timeframe: str,
        quality: FrameQuality,
        config: ResearchConfiguration,
        taker_buy: Decimal | None,
    ) -> FrameResearch:
        if quality.status != "READY":
            return FrameResearch(
                timeframe=timeframe,
                quality=quality,
                volume=VolumeObservation(window=config.volume_window),
                warnings=(f"{timeframe}: {quality.status}; indicators and patterns withheld.",),
            )
        series = calculate_research_series(rows, config)
        structure = detect_structure(rows, series, config)
        divergences, divergence_facts = detect_divergences(rows, structure.swings, config)
        doubles, double_facts = detect_double_structures(rows, structure.swings, config)
        breaks, break_facts = detect_boundary_breaks(rows, structure.swings, series, config)
        patterns = sorted(
            [*divergences, *doubles, *breaks], key=lambda item: (item.first_observable_at, item.id)
        )
        facts = [*divergence_facts, *double_facts, *break_facts]
        volume_comparison = swing_volume_comparison(rows, structure.swings)
        if volume_comparison is not None:
            facts.append(volume_comparison)
        hypotheses, hypothesis_facts = build_hypotheses(rows, patterns, facts, config)
        rsi, macd, ppo = (
            describe_rsi(rows, series, config),
            describe_oscillator(rows, series.macd, config),
            describe_oscillator(rows, series.ppo, config),
        )
        volume = describe_volume(rows, series, config, taker_buy)
        deviations = describe_deviations(rows, series, config)
        trend, volatility, regime_warnings = classify_research_regime(structure, series, config)
        measurement_values: dict[str, Decimal | str | int | None] = {
            "close": rows[-1].close,
            "rsi": series.rsi[-1],
            "rsi_period": config.rsi_period,
            "macd_line": series.macd[-1].line,
            "macd_signal": series.macd[-1].signal,
            "macd_histogram": series.macd[-1].histogram,
            "ppo_line": series.ppo[-1].line,
            "ppo_signal": series.ppo[-1].signal,
            "ppo_histogram": series.ppo[-1].histogram,
            "atr": series.atr[-1],
            "atr_period": config.atr_period,
            "relative_volume": volume.relative_volume,
            "volume_z_score": volume.z_score,
            "volume_baseline": volume.rolling_average,
            "taker_buy_volume": taker_buy,
            "reference_mean": deviations.reference_mean,
            "atr_normalized_deviation": deviations.atr_normalized_deviation,
            "bollinger_upper": deviations.bollinger_upper,
            "bollinger_lower": deviations.bollinger_lower,
            "bollinger_bandwidth": deviations.bollinger_bandwidth,
            "bollinger_percent_b": deviations.bollinger_percent_b,
            "trend": trend,
            "volatility": volatility,
        }
        measurement_values.update(
            {f"price_z_{period}": value for period, value in deviations.price_z_scores.items()}
        )
        measurement_values.update(
            {
                f"ema_deviation_{period}": value
                for period, value in deviations.moving_average_deviation_pct.items()
            }
        )
        summary_fact = evidence(
            "frame_measurements",
            "Deterministic measurements over the referenced closed-candle window.",
            rows,
            measurement_values,
        )
        retained = patterns[-config.max_observations :]
        required_ids = {identity for pattern in retained for identity in pattern.evidence_ids}
        retained_hypotheses = [
            hypothesis
            for hypothesis in hypotheses
            if set(hypothesis.supporting_evidence_ids).intersection(required_ids)
        ]
        required_ids.update(
            identity
            for hypothesis in retained_hypotheses
            for identity in (
                *hypothesis.supporting_evidence_ids,
                *hypothesis.contradictory_evidence_ids,
            )
        )
        retained_facts = [
            fact
            for fact in [*facts, *hypothesis_facts]
            if fact.id in required_ids
            or fact.kind == "contradiction"
            or fact.name == "swing_movement_volume"
        ]
        observed_ids = {rows[-1].id} | {
            pivot.candle.candle_id for pattern in retained for pivot in pattern.pivots
        }
        observable_facts = [
            evidence(
                "closed_candle_observation",
                "Recorded finalized OHLCV values; candle direction does not identify "
                "aggressive trade side.",
                [row],
                {
                    "open": row.open,
                    "high": row.high,
                    "low": row.low,
                    "close": row.close,
                    "total_volume": row.volume,
                },
                "observable",
            )
            for row in rows
            if row.id in observed_ids
        ]
        warnings = [*regime_warnings]
        if len(patterns) > config.max_observations:
            warnings.append(
                f"{timeframe}: observation output truncated to "
                f"{config.max_observations} most recent records."
            )
        if volume.relative_volume is None:
            warnings.append(
                f"{timeframe}: volume baseline is zero or unavailable; relative volume is UNKNOWN."
            )
        if deviations.bollinger_percent_b is None:
            warnings.append(f"{timeframe}: zero band width; percent B is UNKNOWN.")
        return FrameResearch(
            timeframe=timeframe,
            quality=quality,
            structure=structure.model_copy(
                update={"swings": structure.swings[-config.max_observations :]}
            ),
            trend=trend,
            volatility=volatility,
            momentum_condition=macd.conditions[0],
            atr=series.atr[-1],
            reference_close=rows[-1].close,
            rsi=rsi,
            macd=macd,
            ppo=ppo,
            volume=volume,
            deviations=deviations,
            patterns=tuple(retained),
            evidence=tuple([*observable_facts, *retained_facts, summary_fact]),
            hypotheses=tuple(retained_hypotheses),
            warnings=tuple(warnings),
        )
