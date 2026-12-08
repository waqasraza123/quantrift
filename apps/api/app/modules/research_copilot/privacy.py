import re
import unicodedata

from app.core.errors import AppError

SECRET = re.compile(
    r"""-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+)?PRIVATE KEY|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9_.-]{20,})|\b(?:[a-z][a-z0-9_-]*[_-])?(?:api[_ -]?key|secret[_ -]?key|password|access[_ -]?token)["']?\s*[:=]\s*["']?\S+|\b(?:my|our)\s+(?:account\s+)?(?:balance|holdings|net worth|portfolio|position|savings|income|risk tolerance)\b|\b(?:invest|allocate|buy|sell)\s+(?:my|for me)\b""",
    re.I,
)


def has_private_information(value: str) -> bool:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(
        character for character in normalized if unicodedata.category(character) != "Cf"
    )
    return SECRET.search(normalized) is not None


def safe_user_text(value: str, limit: int) -> str:
    text = value.strip()
    if not text or len(text) > limit:
        raise AppError(
            422,
            "copilot_message_length",
            "Message is empty or exceeds the configured length limit.",
        )
    if has_private_information(text):
        raise AppError(
            422,
            "copilot_private_information",
            "Do not include credentials, personal balances or personal investment instructions in research conversations.",
        )
    return text
