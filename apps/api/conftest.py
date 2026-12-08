import os
import socket
from collections.abc import Iterator
from ipaddress import ip_address
from urllib.parse import urlsplit

import pytest

from app.config import Settings, get_settings
from app.core.database_safety import validate_test_database_target


test_target = os.environ.get("TEST_DATABASE_URL", "").strip()
if test_target:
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
        if target.hostname == "postgres":
            database_addresses.update(
                (str(address[4][0]), int(address[4][1]))
                for address in socket.getaddrinfo("postgres", target.port or 5432)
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
