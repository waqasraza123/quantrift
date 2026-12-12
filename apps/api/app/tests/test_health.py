import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import DBAPIError

from app.config import AppEnvironment, Settings
from app.main import create_app


@pytest.mark.asyncio
async def test_health_returns_service_status() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "service": "quantrift-api",
        "environment": "test",
    }


@pytest.mark.asyncio
async def test_database_health_handles_missing_database_url() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/db")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "database": "unhealthy",
        "reason": "not_configured",
    }


@pytest.mark.asyncio
async def test_live_health_works_without_database() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_billing_enabled_process_can_start_without_database() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            app_env=AppEnvironment.TEST,
            auth_mode="session",
            billing_enabled=True,
            database_url=None,
            redis_url=None,
        )
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/health/live")).status_code == 200
        assert (await client.get("/health/ready")).status_code == 503


@pytest.mark.asyncio
async def test_ready_health_handles_missing_database_url() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unready",
        "database": "unhealthy",
        "configuration": "unready",
        "reason": "not_configured",
    }


@pytest.mark.asyncio
async def test_redis_health_handles_missing_redis_url() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/redis")

    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "redis": "unhealthy"}


@pytest.mark.asyncio
async def test_worker_health_returns_safe_status_without_database() -> None:
    test_app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health/workers")

    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "unhealthy"
    assert payload["live_feed_worker"]["status"] == "not_configured"


@pytest.mark.asyncio
async def test_schema_failure_is_handled_without_leaking_sql() -> None:
    app = create_app(
        Settings(_env_file=None, app_env=AppEnvironment.TEST, database_url=None, redis_url=None)
    )

    class MissingColumnError(Exception):
        sqlstate = "42703"

    @app.get("/test-schema-failure")
    async def fail() -> None:
        raise DBAPIError("sensitive SQL", {"value": "sensitive parameter"}, MissingColumnError())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health/live")).status_code == 200
        response = await client.get("/test-schema-failure")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_schema_incompatible"
    assert "sensitive" not in response.text
