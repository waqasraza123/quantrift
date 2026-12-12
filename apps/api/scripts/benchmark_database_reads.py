import asyncio
import json
from statistics import median
from time import perf_counter

from sqlalchemy import text

from app.db.session import get_async_engine

QUERY = "SELECT id FROM symbols WHERE is_active LIMIT 100"


async def benchmark() -> None:
    engine = get_async_engine()
    if engine is None:
        raise RuntimeError("Database is not configured")
    measurements: list[dict[str, object]] = []
    try:
        for index in range(4):
            sample: dict[str, object] = {"pool": "cold" if index == 0 else "warm"}
            started = perf_counter()
            async with asyncio.timeout(20), engine.connect() as connection:
                sample["acquisition_ms"] = milliseconds(started)
                transaction = await connection.begin()
                await connection.execute(text("SET TRANSACTION READ ONLY"))
                if await connection.scalar(text("SHOW transaction_read_only")) != "on":
                    raise RuntimeError("Read-only transaction was not established")
                elapsed = []
                for _ in range(3):
                    started = perf_counter()
                    rows = (await connection.execute(text(QUERY))).all()
                    elapsed.append(milliseconds(started))
                sample["sql_round_trip_median_ms"] = median(elapsed)
                started = perf_counter()
                json.dumps([str(row.id) for row in rows])
                sample["application_serialization_ms"] = milliseconds(started)
                plan = await connection.scalar(text("EXPLAIN (ANALYZE, FORMAT JSON) " + QUERY))
                sample["postgres_execution_ms"] = plan[0]["Execution Time"]
                started = perf_counter()
                await transaction.rollback()
                sample["transaction_completion_ms"] = milliseconds(started)
            measurements.append(sample)
    finally:
        await engine.dispose()
    print(json.dumps(measurements, indent=2))


def milliseconds(started: float) -> float:
    return round((perf_counter() - started) * 1000, 3)


if __name__ == "__main__":
    try:
        asyncio.run(benchmark())
    except Exception as error:
        raise SystemExit(f"Database benchmark failed ({type(error).__name__})") from None
