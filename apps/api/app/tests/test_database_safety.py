import pytest

from app.core.database_safety import (
    UnsafeDatabaseTargetError,
    environment_is_production_like,
    validate_smoke_database_target,
    validate_test_database_target,
)


def test_environment_is_production_like_checks_app_env_and_env() -> None:
    assert environment_is_production_like("production", None) is True
    assert environment_is_production_like(None, "prod") is True
    assert environment_is_production_like("test", "development") is False


def test_integration_safety_rejects_matching_test_and_database_url_in_production() -> None:
    database_url = "postgresql://user:password@host.neon.tech/prod"

    with pytest.raises(UnsafeDatabaseTargetError, match="TEST_DATABASE_URL equals DATABASE_URL"):
        validate_test_database_target(
            test_database_url=database_url,
            database_url=database_url,
            app_env="production",
            env=None,
            operation_name="DB integration tests",
        )


def test_integration_safety_allows_missing_database_url() -> None:
    validate_test_database_target(
        test_database_url="postgresql://user:password@localhost:5432/test",
        database_url=None,
        app_env="production",
        env=None,
        operation_name="DB integration tests",
    )


def test_smoke_safety_rejects_unsafe_test_database_target() -> None:
    database_url = "postgresql://user:password@host.neon.tech/prod"

    with pytest.raises(UnsafeDatabaseTargetError, match="Refusing smoke checks"):
        validate_smoke_database_target(
            database_url_env="TEST_DATABASE_URL",
            target_database_url=database_url,
            database_url=database_url,
            app_env="production",
            env=None,
            include_write_tests=False,
        )


def test_smoke_safety_rejects_write_checks_in_production_like_env() -> None:
    with pytest.raises(UnsafeDatabaseTargetError, match="Refusing smoke write tests"):
        validate_smoke_database_target(
            database_url_env="TEST_DATABASE_URL",
            target_database_url="postgresql://user:password@localhost:5432/test",
            database_url=None,
            app_env="production",
            env=None,
            include_write_tests=True,
        )


@pytest.mark.parametrize(
    "target",
    [
        "postgresql://analyst:secret@production.neon.tech/quantrift_test",
        "postgresql://analyst:secret@localhost/quantrift",
        "postgresql://analyst:secret@localhost/contest",
        "postgresql://analyst:secret@localhost/quantrift_test?host=production.neon.tech",
        "postgresql://analyst:secret@localhost/quantrift_test?hostaddr=192.0.2.1",
        "postgresql://analyst:secret@localhost/quantrift_test?service=production",
        "postgresql://analyst:secret@localhost:invalid/quantrift_test",
        "postgresql://analyst:secret@localhost:0/quantrift_test",
        "sqlite:///quantrift_test",
        "",
    ],
)
def test_disposable_target_rejects_remote_ambiguous_or_redirected_connections(target: str) -> None:
    with pytest.raises(UnsafeDatabaseTargetError) as error:
        validate_test_database_target(target, None, "test", None, "isolated verification")
    assert "secret" not in str(error.value)
    assert "production.neon.tech" not in str(error.value)


@pytest.mark.parametrize(
    "target",
    [
        "postgresql://analyst:secret@127.0.0.1:55479/quantrift_test",
        "postgresql+asyncpg://analyst:secret@localhost/quantrift_test?ssl=disable",
        "postgresql://analyst:secret@[::1]/test_quantrift",
        "postgresql://analyst:secret@postgres/quantrift_test_fresh",
    ],
)
def test_disposable_local_database_names_are_accepted(target: str) -> None:
    validate_test_database_target(target, None, "test", None, "isolated verification")


def test_connection_identity_does_not_depend_on_credentials_driver_or_ssl_options() -> None:
    with pytest.raises(UnsafeDatabaseTargetError, match="TEST_DATABASE_URL equals DATABASE_URL"):
        validate_test_database_target(
            "postgresql+asyncpg://test:other@db.neon.tech/research?ssl=require",
            "postgres://admin:secret@db.neon.tech:5432/research?sslmode=require",
            "production", None, "isolated verification",
        )


def test_custom_smoke_write_target_requires_disposable_database() -> None:
    with pytest.raises(UnsafeDatabaseTargetError):
        validate_smoke_database_target(
            "CUSTOM_DATABASE_URL", "postgresql://user:secret@production.neon.tech/live",
            None, "test", None, True,
        )


def test_neon_target_requires_a_distinct_direct_endpoint_and_strict_tls() -> None:
    from app.core.database_safety import validate_neon_test_target

    dev = "ep-test-branch.region.aws.neon.tech"
    live = "ep-production.region.aws.neon.tech"
    url = f"postgresql://quantrift_test_owner:placeholder@{dev}/quantrift_test?ssl=verify-full"
    approved = {
        "approved_endpoint": dev,
        "protected_endpoints": {live.replace(".region", "-pooler.region")},
        "app_env": "test",
        "env": None,
    }
    assert validate_neon_test_target(url, **approved) == dev

    for unsafe in (
        url.replace(dev, dev.replace(".region", "-pooler.region")),
        url.replace("verify-full", "require"),
        url + f"&host={live}",
        url.replace(dev, live),
        url.replace("/quantrift_test?", "/neondb?"),
    ):
        with pytest.raises(UnsafeDatabaseTargetError, match="Refusing unapproved Neon"):
            validate_neon_test_target(unsafe, **approved)
    with pytest.raises(UnsafeDatabaseTargetError):
        validate_neon_test_target(url, **{**approved, "protected_endpoints": {dev, live}})
    with pytest.raises(UnsafeDatabaseTargetError):
        validate_neon_test_target(url, **{**approved, "env": "production"})
