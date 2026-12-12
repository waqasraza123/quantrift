import asyncio
import os
import socket
from collections.abc import Iterator
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import asyncpg
import pytest
from dotenv import dotenv_values

from app.config import Settings, get_settings
from app.core.database_safety import (
    UnsafeDatabaseTargetError,
    validate_neon_test_target,
    validate_test_database_target,
)


async def verify_neon_marker(target: str, endpoint: str) -> None:
    try:
        dsn = target.replace("postgresql+asyncpg://", "postgresql://", 1).partition("?")[0]
        connection = await asyncpg.connect(dsn, ssl="verify-full", timeout=10, command_timeout=5)
        try:
            async with connection.transaction(readonly=True):
                matches = await connection.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM quantrift_test_guard.authorization "
                    "WHERE endpoint=$1 AND database_name=current_database() "
                    "AND database_role=current_user)",
                    endpoint,
                )
        finally:
            await connection.close(timeout=5)
    except Exception:
        matches = False
    if not matches:
        raise UnsafeDatabaseTargetError("Neon integration database authorization marker is missing")


test_target = os.environ.get("TEST_DATABASE_URL", "").strip()
neon_test_target = os.environ.get("TEST_NEON_DATABASE_URL", "").strip()
if neon_test_target:
    if test_target:
        raise UnsafeDatabaseTargetError("Configure exactly one integration database")
    configured = dotenv_values(Path(__file__).resolve().parent / ".env")
    protected_endpoints = set(os.environ.get("TEST_NEON_PROTECTED_ENDPOINTS", "").split(","))
    for name in ("DATABASE_URL", "DIRECT_URL"):
        for raw in (os.environ.get(name), configured.get(name)):
            if raw:
                protected_endpoints.add(urlsplit(raw).hostname or "")
    endpoint = validate_neon_test_target(
        neon_test_target,
        approved_endpoint=os.environ.get("TEST_NEON_APPROVED_ENDPOINT", ""),
        protected_endpoints={host.strip() for host in protected_endpoints},
        app_env=os.environ.get("APP_ENV"),
        env=os.environ.get("ENV"),
    )
    asyncio.run(verify_neon_marker(neon_test_target, endpoint))
    test_target = neon_test_target
elif test_target:
    validate_test_database_target(
        test_database_url=test_target,
        database_url=os.environ.get("DATABASE_URL"),
        app_env=os.environ.get("APP_ENV"),
        env=os.environ.get("ENV"),
        operation_name="pytest bootstrap",
    )
Settings.model_config["env_file"] = None
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = test_target
os.environ["DIRECT_URL"] = test_target
get_settings.cache_clear()


@pytest.fixture(autouse=True)
def local_test_connections_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex
    database_addresses: set[tuple[str, int]] = set()
    if test_target:
        target = urlsplit(test_target)
        if target.hostname == "postgres" or neon_test_target:
            database_addresses.update(
                (str(address[4][0]), int(address[4][1]))
                for address in socket.getaddrinfo(target.hostname, target.port or 5432)
            )

    def permitted(address: object) -> bool:
        if isinstance(address, (str, bytes)):
            return True
        if not isinstance(address, tuple) or len(address) < 2:
            return False
        host, port = str(address[0]), int(address[1])
        if (host, port) in database_addresses:
            return True
        if host == "localhost":
            return True
        try:
            return ip_address(host).is_loopback
        except ValueError:
            return False

    def guarded_connect(connection: socket.socket, address: object) -> None:
        if not permitted(address):
            raise OSError(
                "External connections are disabled in QuantRift tests; use a mock provider"
            )
        connect(connection, address)

    def guarded_connect_ex(connection: socket.socket, address: object) -> int:
        if not permitted(address):
            raise OSError(
                "External connections are disabled in QuantRift tests; use a mock provider"
            )
        return connect_ex(connection, address)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    yield
