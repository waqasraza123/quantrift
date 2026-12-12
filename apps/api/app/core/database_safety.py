import re
from urllib.parse import parse_qsl, unquote, urlsplit

PRODUCTION_ENV_VALUES = {"prod", "production"}
LOCAL_TEST_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres"})
TEST_DATABASE_NAME = re.compile(r"(?:^|[_-])test(?:[_-]|$)", re.IGNORECASE)
NEON_ENDPOINT = re.compile(r"ep-[a-z0-9-]+(?:\.[a-z0-9-]+)+\.neon\.tech", re.ASCII)


class UnsafeDatabaseTargetError(RuntimeError):
    pass


def neon_endpoint(hostname: str | None) -> str:
    first, separator, suffix = (hostname or "").lower().partition(".")
    return first.removesuffix("-pooler") + separator + suffix


def validate_neon_test_target(
    url: str,
    *,
    approved_endpoint: str,
    protected_endpoints: set[str],
    app_env: str | None,
    env: str | None,
) -> str:
    try:
        target = urlsplit(url)
        endpoint = neon_endpoint(target.hostname)
        approved = neon_endpoint(approved_endpoint)
        protected = {neon_endpoint(host) for host in protected_endpoints if host}
        valid = (
            app_env == "test"
            and not environment_is_production_like(app_env, env)
            and target.scheme in {"postgres", "postgresql", "postgresql+asyncpg"}
            and bool(NEON_ENDPOINT.fullmatch(endpoint))
            and target.hostname == endpoint
            and endpoint == approved
            and any(NEON_ENDPOINT.fullmatch(host) for host in protected)
            and endpoint not in protected
            and target.port in {None, 5432}
            and unquote(target.username or "") == "quantrift_test_owner"
            and bool(target.password)
            and unquote(target.path) == "/quantrift_test"
            and not target.fragment
            and parse_qsl(target.query, keep_blank_values=True) == [("ssl", "verify-full")]
        )
    except ValueError:
        valid = False
    if not valid:
        raise UnsafeDatabaseTargetError("Refusing unapproved Neon integration database")
    return endpoint


def environment_is_production_like(app_env: str | None, env: str | None) -> bool:
    normalized_app_env = (app_env or "").strip().lower()
    normalized_env = (env or "").strip().lower()
    return normalized_app_env in PRODUCTION_ENV_VALUES or normalized_env in PRODUCTION_ENV_VALUES


def database_urls_match(first_url: str | None, second_url: str | None) -> bool:
    if first_url is None or second_url is None:
        return False
    if first_url.strip() == second_url.strip():
        return True
    try:
        first, second = urlsplit(first_url), urlsplit(second_url)
        return (
            first.scheme.split("+", 1)[0] in {"postgres", "postgresql"}
            and second.scheme.split("+", 1)[0] in {"postgres", "postgresql"}
            and first.hostname == second.hostname
            and (first.port or 5432) == (second.port or 5432)
            and unquote(first.path) == unquote(second.path)
        )
    except ValueError:
        return False


def validate_test_database_target(
    test_database_url: str | None,
    database_url: str | None,
    app_env: str | None,
    env: str | None,
    operation_name: str,
) -> None:
    if database_urls_match(test_database_url, database_url) and environment_is_production_like(
        app_env, env
    ):
        raise UnsafeDatabaseTargetError(
            f"Refusing {operation_name} because TEST_DATABASE_URL equals DATABASE_URL "
            "while APP_ENV or ENV is production-like"
        )
    try:
        target = urlsplit(test_database_url or "")
        valid = (
            target.scheme in {"postgres", "postgresql", "postgresql+asyncpg"}
            and target.hostname in LOCAL_TEST_HOSTS
            and target.port != 0
            and TEST_DATABASE_NAME.search(unquote(target.path).lstrip("/")) is not None
            and not target.fragment
            and not any(
                key.lower() in {"host", "hostaddr", "port", "dbname", "database", "service"}
                for key, _ in parse_qsl(target.query)
            )
        )
    except ValueError:
        valid = False
    if not valid:
        raise UnsafeDatabaseTargetError(
            f"Refusing {operation_name}: use an explicit local disposable PostgreSQL database "
            "with a separate 'test' name component and no connection-target query overrides"
        )


def validate_smoke_database_target(
    database_url_env: str,
    target_database_url: str,
    database_url: str | None,
    app_env: str | None,
    env: str | None,
    include_write_tests: bool,
) -> None:
    if database_url_env == "TEST_DATABASE_URL":
        validate_test_database_target(
            test_database_url=target_database_url,
            database_url=database_url,
            app_env=app_env,
            env=env,
            operation_name="smoke checks",
        )
    if include_write_tests and environment_is_production_like(app_env, env):
        msg = "Refusing smoke write tests while APP_ENV or ENV is production-like"
        raise UnsafeDatabaseTargetError(msg)

    if include_write_tests and database_url_env != "TEST_DATABASE_URL":
        validate_test_database_target(
            test_database_url=target_database_url,
            database_url=database_url,
            app_env=app_env,
            env=env,
            operation_name="smoke write tests",
        )
