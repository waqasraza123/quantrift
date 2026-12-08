import hashlib
from datetime import UTC, tzinfo
from functools import lru_cache
from importlib.resources import files
from io import BytesIO
from pathlib import Path
from zoneinfo import TZPATH, ZoneInfo, ZoneInfoNotFoundError


@lru_cache(maxsize=64)
def timezone_rule_bytes(name: str) -> bytes:
    if not name or name.startswith("/") or any(part in {"", ".", ".."} for part in name.split("/")):
        raise ValueError("Invalid timezone name")
    for root in TZPATH:
        candidate = Path(root).joinpath(*name.split("/"))
        if candidate.is_file():
            payload = candidate.read_bytes()
            if payload.startswith(b"TZif"):
                return payload
    try:
        payload = files("tzdata.zoneinfo").joinpath(*name.split("/")).read_bytes()
        if payload.startswith(b"TZif"):
            return payload
    except (ModuleNotFoundError, FileNotFoundError):
        pass
    raise ZoneInfoNotFoundError(f"Timezone rules are unavailable: {name}")


@lru_cache(maxsize=64)
def research_timezone(name: str) -> tzinfo:
    if name == "UTC":
        return UTC
    return ZoneInfo.from_file(BytesIO(timezone_rule_bytes(name)), key=name)


def timezone_fingerprints(names: tuple[str, ...]) -> dict[str, str]:
    return {
        name: "fixed_utc"
        if name == "UTC"
        else hashlib.sha256(timezone_rule_bytes(name)).hexdigest()
        for name in sorted(set(names))
    }
