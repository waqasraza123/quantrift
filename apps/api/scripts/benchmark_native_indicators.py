import argparse
import json
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from app.modules.candles.models import Candle
from app.modules.candles.timeframes import Timeframe
from app.modules.indicator_studio.contracts import CalculationRequest, DatasetIdentity
from app.modules.indicator_studio.datasets import HistoricalFrame, candle_fingerprint
from app.modules.indicator_studio.engine import calculate_observation
from app.modules.indicator_studio.registry import REGISTRY
from app.modules.indicator_studio.templates import template
from app.modules.indicators.native.cache import CalculationCache
from app.modules.market_research.quality import available_window


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Explicitly authorized synthetic native indicator benchmark; no database or provider connectivity."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument(
        "--candles", type=int, default=1500, choices=range(300, 3001), metavar="300..3000"
    )
    arguments = parser.parse_args()
    if not arguments.execute:
        parser.error("Pass --execute only after explicitly authorizing benchmark execution.")
    workspace, symbol, source = (
        uuid5(NAMESPACE_URL, name)
        for name in ("benchmark-workspace", "benchmark-symbol", "benchmark-source")
    )
    observation = datetime(2026, 5, 10, 12, tzinfo=UTC)
    rows = []
    for index in range(arguments.candles):
        close = Decimal(1000) + Decimal(index % 47) / 10 + Decimal(index) / 100
        timestamp = observation - timedelta(minutes=5 * (arguments.candles - index))
        rows.append(
            Candle(
                id=uuid5(symbol, timestamp.isoformat()),
                workspace_id=workspace,
                symbol_id=symbol,
                source_id=source,
                timeframe="5m",
                timestamp=timestamp,
                open=close - Decimal("0.1"),
                high=close + 1,
                low=close - 1,
                close=close,
                volume=Decimal(100 + index % 19),
                is_final=True,
            )
        )
    rows, quality = available_window(
        rows, workspace, symbol, source, Timeframe.FIVE_MINUTES, observation, arguments.candles
    )
    dataset = HistoricalFrame(
        DatasetIdentity(
            workspace_id=workspace,
            symbol_id=symbol,
            source_id=source,
            symbol="SYNTHETIC",
            exchange="synthetic",
            market="historical",
            timeframe="5m",
            observation_at=observation,
            start_at=rows[0].timestamp,
            end_at=rows[-1].timestamp,
            fingerprint=candle_fingerprint(rows),
            candle_count=len(rows),
        ),
        rows,
        quality,
    )
    request = CalculationRequest(
        workspace_id=workspace,
        symbol_id=symbol,
        source_id=source,
        timeframe="5m",
        observation_at=observation,
        configuration=template("complete_intelligence"),
        candle_limit=min(2000, arguments.candles),
        warmup_candles=max(0, arguments.candles - 2000),
    )
    cache = CalculationCache(128, 32_000_000, 120)
    report = {"synthetic_candles": len(rows), "scenarios": []}
    tracemalloc.start()
    for label in ("cold", "cached", "ema_period_update"):
        if label == "ema_period_update":
            instances = request.configuration.indicators
            changed = instances[0].model_copy(
                update={"parameters": {**instances[0].parameters, "period": 21}}
            )
            request = request.model_copy(
                update={
                    "configuration": request.configuration.model_copy(
                        update={"indicators": (changed, *instances[1:])}
                    )
                }
            )
        started = time.perf_counter()
        result = calculate_observation(
            request, dataset, (dataset,), REGISTRY, cache, 20_000_000, 150
        )
        elapsed = time.perf_counter() - started
        report["scenarios"].append(
            {
                "name": label,
                "elapsed_ms": elapsed * 1000,
                "payload_bytes": len(result.model_dump_json().encode()),
                "dependency_calculations": result.dependency_calculations,
                "dependency_cache_hits": result.numerical_cache_hits,
                "cache_entries": len(cache.entries),
                "cache_accounted_bytes": cache.bytes,
            }
        )
    report["python_peak_traced_bytes"] = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
