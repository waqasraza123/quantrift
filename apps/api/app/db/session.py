import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from pydantic import SecretStr
from sqlalchemy import event, text
from sqlalchemy.engine import Dialect
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import ArgumentError, DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, build_async_database_url, get_settings
from app.core.errors import AppError


def get_async_engine(settings: Settings | None = None) -> AsyncEngine | None:
    database_url = (settings or get_settings()).database_url
    if database_url is None or not database_url.get_secret_value().strip():
        return None
    return database_engine(database_url)


@lru_cache(maxsize=4)
def database_engine(database_url: SecretStr) -> AsyncEngine:
    engine = create_async_engine(
        build_async_database_url(database_url),
        pool_pre_ping=True,
        pool_timeout=5,
        connect_args={"timeout": 10},
        hide_parameters=True,
    )
    event.listen(engine.sync_engine, "do_connect", connect_database)
    return engine


def connect_database(
    dialect: Dialect,
    _connection_record: object,
    args: list[object],
    kwargs: dict[str, object],
) -> DBAPIConnection:
    try:
        return dialect.connect(*args, **kwargs)
    except TimeoutError as error:
        raise AppError(503, "database_timeout", "Database connection timed out") from error
    except OSError as error:
        raise AppError(503, "database_unavailable", "Database is unavailable") from error


def get_async_session_factory(
    settings: Settings | None = None,
) -> async_sessionmaker[AsyncSession] | None:
    engine = get_async_engine(settings)
    if engine is None:
        return None
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def get_database_session(settings: Settings) -> AsyncIterator[AsyncSession]:
    try:
        session_factory = get_async_session_factory(settings)
    except ArgumentError as error:
        raise AppError(503, "database_configuration_invalid", "Database is unavailable") from error
    if session_factory is None:
        raise AppError(503, "database_unavailable", "Database is unavailable")
    async with session_factory() as session:
        yield session


async def check_database_connection(
    settings: Settings | None = None, *, verify_schema: bool = False
) -> tuple[bool, str]:
    try:
        engine = get_async_engine(settings)
    except ArgumentError:
        return False, "invalid_configuration"
    if engine is None:
        return False, "not_configured"
    query = (
        "SELECT c.context_time, c.timezone_name, c.confidence_score, c.context_json, "
        "q.candle_count, q.quality_version, q.summary_json, q.live_subscription_id, "
        "q.error_message, e.export_format, i.sequence_number, p.is_enabled, v.recommendation_type "
        "FROM market_session_contexts AS c CROSS JOIN data_quality_runs AS q "
        "CROSS JOIN intelligence_dataset_exports AS e "
        "CROSS JOIN intelligence_dataset_export_items AS i CROSS JOIN operator_playbooks AS p "
        "CROSS JOIN operator_playbook_evaluations AS v WHERE false"
        if verify_schema
        else "SELECT 1"
    )
    try:
        async with asyncio.timeout(8), engine.connect() as connection:
            await connection.execute(text(query))
    except (TimeoutError, PoolTimeoutError):
        return False, "timeout"
    except AppError as error:
        return False, "timeout" if error.code == "database_timeout" else "connection_failed"
    except DBAPIError as error:
        if verify_schema and getattr(error.orig, "sqlstate", None) in {"42703", "42P01"}:
            return False, "schema_incompatible"
        return False, "connection_failed"
    except Exception:
        return False, "connection_failed"

    return True, "connected"
