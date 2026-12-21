import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

JAPANESE_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")

_BLOCKED_IMAGE_TERMS = (
    "child sexual",
    "csam",
    "minor nude",
    "underage nude",
    "loli nude",
    "explicit sexual",
    "rape",
)


class SafetyError(ValueError):
    pass


def contains_japanese(text: str) -> bool:
    return bool(JAPANESE_RE.search(text))


def detect_language(text: str) -> str:
    return "ja" if contains_japanese(text) else "en"


def validate_image_prompt(prompt: str) -> str:
    cleaned = " ".join(prompt.split())
    if len(cleaned) < 2:
        raise SafetyError("Image prompt is too short.")
    lowered = cleaned.lower()
    if any(term in lowered for term in _BLOCKED_IMAGE_TERMS):
        raise SafetyError("This image prompt is not allowed.")
    return cleaned[:1000]


def now_context() -> tuple[str, str, str]:
    utc_now = datetime.now(timezone.utc)
    jst_now = utc_now.astimezone(ZoneInfo("Asia/Tokyo"))
    return (
        utc_now.strftime("%Y-%m-%d %H:%M UTC"),
        jst_now.strftime("%Y-%m-%d %H:%M JST"),
        jst_now.strftime("%Y-%m-%d"),
    )


def current_time_answer(timezone_name: str = "UTC") -> str:
    normalized = timezone_name.strip().upper()
    zones = {
        "UTC": "UTC",
        "GMT": "UTC",
        "JST": "Asia/Tokyo",
        "ASIA/TOKYO": "Asia/Tokyo",
        "IST": "Asia/Kolkata",
        "ASIA/KOLKATA": "Asia/Kolkata",
        "EST": "America/New_York",
        "AMERICA/NEW_YORK": "America/New_York",
        "PST": "America/Los_Angeles",
        "AMERICA/LOS_ANGELES": "America/Los_Angeles",
        "CET": "Europe/Berlin",
        "EUROPE/BERLIN": "Europe/Berlin",
    }
    zone = zones.get(normalized)
    if zone is None:
        try:
            ZoneInfo(timezone_name)
            zone = timezone_name
        except Exception:
            return f"Unknown timezone: {timezone_name}. Use an IANA name such as Asia/Tokyo or UTC."
    now = datetime.now(ZoneInfo(zone))
    return f"{now.strftime('%Y-%m-%d %H:%M')} ({zone})"
