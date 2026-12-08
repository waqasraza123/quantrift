from pathlib import Path

import pytest

from app.config import Settings


def test_operator_dotenv_is_not_loaded_implicitly_during_pytest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / ".env").write_text("PAPER_LAB_ENABLED=true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPER_LAB_ENABLED", raising=False)
    assert Settings().paper_lab_enabled is False


def test_explicit_fixture_dotenv_remains_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = tmp_path / "fixture.env"
    fixture.write_text("PAPER_LAB_ENABLED=true\n", encoding="utf-8")
    monkeypatch.delenv("PAPER_LAB_ENABLED", raising=False)
    assert Settings(_env_file=fixture).paper_lab_enabled is True
