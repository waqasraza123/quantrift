from typing import cast

from app.core.errors import AppError


def artifact_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise AppError(
            409,
            "invalid_research_artifact",
            "Stored research artifact does not match its recorded contract.",
        )
    return cast(dict[str, object], value)


def artifact_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise AppError(
            409,
            "invalid_research_artifact",
            "Stored research artifact does not contain the expected bounded records.",
        )
    return [artifact_object(item) for item in value]
