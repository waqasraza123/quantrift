import asyncio

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel

from app.config import Settings
from app.core.rate_limit import check_redis_connection
from app.db.session import check_database_connection, get_async_session_factory
from app.modules.live.operational import LiveWorkerHealth, collect_live_worker_health

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str


class DatabaseHealthResponse(BaseModel):
    status: str
    database: str
    reason: str | None = None


class ReadyHealthResponse(BaseModel):
    status: str
    database: str
    configuration: str
    reason: str | None = None


class WorkerStatusResponse(BaseModel):
    status: str
    database: str
    live_feed_worker: LiveWorkerHealth | dict[str, str]
    stale_monitor: dict[str, str]
    redis: dict[str, str]


class RedisHealthResponse(BaseModel):
    status: str
    redis: str


@router.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(
        status="healthy",
        service=settings.service_name,
        environment=settings.app_env.value,
    )


@router.get("/health/live", response_model=HealthResponse)
async def live_health(request: Request) -> HealthResponse:
    return await health(request)


@router.get("/health/db", response_model=DatabaseHealthResponse, response_model_exclude_none=True)
async def database_health(request: Request, response: Response) -> DatabaseHealthResponse:
    settings = request.app.state.settings
    database_is_healthy, message = await check_database_connection(settings)
    if database_is_healthy:
        return DatabaseHealthResponse(status="healthy", database="healthy")
    request.app.state.logger.warning("db_health_failed", extra={"reason": message})
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return DatabaseHealthResponse(status="unhealthy", database="unhealthy", reason=message)


@router.get("/health/ready", response_model=ReadyHealthResponse, response_model_exclude_none=True)
async def ready_health(request: Request, response: Response) -> ReadyHealthResponse:
    settings = request.app.state.settings
    database_is_healthy, message = await check_database_connection(settings, verify_schema=True)
    if database_is_healthy:
        return ReadyHealthResponse(
            status="ready",
            database="healthy",
            configuration="ready",
        )
    request.app.state.logger.warning("db_health_failed", extra={"reason": message})
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyHealthResponse(
        status="unready",
        database="healthy" if message == "schema_incompatible" else "unhealthy",
        configuration=(
            "unready" if message in {"not_configured", "invalid_configuration"} else "ready"
        ),
        reason=message,
    )


@router.get("/health/redis", response_model=RedisHealthResponse)
async def redis_health(request: Request, response: Response) -> RedisHealthResponse:
    settings: Settings = request.app.state.settings
    redis_is_healthy, message = await check_redis_connection(settings.redis_url)
    if redis_is_healthy:
        return RedisHealthResponse(status="healthy", redis="healthy")
    request.app.state.logger.warning("redis_health_failed", extra={"reason": message})
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return RedisHealthResponse(status="unhealthy", redis="unhealthy")


@router.get("/health/workers", response_model=WorkerStatusResponse)
async def workers_health(request: Request, response: Response) -> WorkerStatusResponse:
    settings: Settings = request.app.state.settings
    redis_status = await resolve_redis_status(settings)
    try:
        factory = get_async_session_factory(settings)
        if factory is None:
            raise RuntimeError("Database is not configured")
        async with asyncio.timeout(8), factory() as session:
            live_worker_health = await collect_live_worker_health(session)
    except Exception as error:
        request.app.state.logger.warning(
            "worker_health_database_failed", extra={"error_type": type(error).__name__}
        )
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return WorkerStatusResponse(
            status="degraded",
            database="unhealthy",
            live_feed_worker={"status": "not_configured"},
            stale_monitor={"status": "not_configured"},
            redis={"status": redis_status},
        )
    worker_status = live_worker_health.status
    response_status = "healthy" if worker_status in {"healthy", "not_running"} else "degraded"
    if response_status == "degraded":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return WorkerStatusResponse(
        status=response_status,
        database="healthy",
        live_feed_worker=live_worker_health,
        stale_monitor={"status": "available"},
        redis={"status": redis_status},
    )


async def resolve_redis_status(settings: Settings) -> str:
    if settings.redis_url is None:
        return "not_configured"
    redis_is_healthy, _ = await check_redis_connection(settings.redis_url)
    return "healthy" if redis_is_healthy else "unhealthy"
