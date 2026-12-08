import re

from app.core.errors import AppError
from app.modules.futures_scanner.schemas import Horizon, ScanRequest


QUESTION_PATTERN = re.compile(
    r"(?:can i (?:now )?ask this codebase to |(?:can you |please )?)"
    r"(?:find|show|give|scan)(?: me)?(?: the)?(?: top)? "
    r"(?P<long>\d+) (?:coins |contracts |candidates )?"
    r"(?:on |from )?binance (?:usdt |usd-m )?futures "
    r"(?:for )?long(?: candidates)? and (?P<short>\d+) "
    r"(?:for )?short(?: candidates)?"
    r"(?: (?:for )?(?P<horizon>intraday|swing|both))?",
    re.IGNORECASE,
)


def resolve_request(payload: ScanRequest) -> ScanRequest:
    if payload.question is None:
        return payload
    question = " ".join(payload.question.strip().rstrip("?.!").split())
    match = QUESTION_PATTERN.fullmatch(question)
    if match is None:
        raise AppError(
            422,
            "unsupported_futures_question",
            'Use "Find me top 10 coins on Binance Futures for long and 10 for short candidates" '
            "and choose Intraday, Swing or Both in the controls.",
        )
    long_count, short_count = int(match["long"]), int(match["short"])
    if long_count != short_count or not 1 <= long_count <= 25:
        raise AppError(
            422, "invalid_futures_count", "Request the same count, from 1 to 25, per side."
        )
    horizon = Horizon(match["horizon"].lower()) if match["horizon"] else payload.horizon
    return payload.model_copy(update={"limit_per_side": long_count, "horizon": horizon})
