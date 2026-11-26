"""Checks for single values: times, UTC offsets, numbers, text, choices and ``extra``.

Each check returns the value in the form it is stored, or raises InvalidInput naming the
field.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
from typing import Any

from fitbot.errors import InvalidInput

_OFFSET_RE = re.compile(r"^[+-](\d{2}):(\d{2})$")
# The range of UTC offsets in use anywhere: UTC-12:00 to UTC+14:00.
_OFFSET_MIN = dt.timedelta(hours=-12)
_OFFSET_MAX = dt.timedelta(hours=14)


def parse_time(value: Any, field: str) -> dt.datetime:
    """An ISO 8601 time with a UTC offset or Z, as a UTC datetime."""
    if not isinstance(value, str):
        raise InvalidInput("must be an ISO 8601 time", field)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidInput(f"not an ISO 8601 time: {value!r}", field) from exc
    if parsed.tzinfo is None:
        raise InvalidInput("must include a UTC offset or Z", field)
    return parsed.astimezone(dt.timezone.utc)


def format_time(value: dt.datetime) -> str:
    """UTC with milliseconds and a Z, so stored times sort and compare as text."""
    utc = value.astimezone(dt.timezone.utc)
    return utc.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now() -> str:
    return format_time(dt.datetime.now(dt.timezone.utc))


def parse_offset(value: Any, field: str) -> dt.timedelta:
    """A UTC offset written +HH:MM or -HH:MM."""
    match = _OFFSET_RE.match(value) if isinstance(value, str) else None
    if not match:
        raise InvalidInput("must look like +05:30 or -04:00", field)
    hours, minutes = int(match.group(1)), int(match.group(2))
    delta = dt.timedelta(hours=hours, minutes=minutes)
    delta = -delta if value.startswith("-") else delta
    if minutes >= 60 or not _OFFSET_MIN <= delta <= _OFFSET_MAX:
        raise InvalidInput("out of the range of UTC offsets in use", field)
    return delta


def local_time(utc: str, offset: str) -> str:
    """The local time a UTC time and an offset imply, written with that offset."""
    zone = dt.timezone(parse_offset(offset, "offset"))
    return parse_time(utc, "time").astimezone(zone).isoformat(timespec="milliseconds")


def check_number(value: Any, field: str, low: float | None, high: float | None,
                 integer: bool) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InvalidInput("must be a number", field)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidInput("must be finite", field)
        if integer:
            if not value.is_integer():
                raise InvalidInput("must be a whole number", field)
            value = int(value)
    if low is not None and value < low:
        raise InvalidInput(f"below the minimum {low:g}", field)
    if high is not None and value > high:
        raise InvalidInput(f"above the maximum {high:g}", field)
    return value


def check_bool(value: Any, field: str) -> int:
    if not isinstance(value, bool):
        raise InvalidInput("must be true or false", field)
    return 1 if value else 0


def check_text(value: Any, field: str, max_length: int | None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidInput("must be non-empty text", field)
    if max_length is not None and len(value) > max_length:
        raise InvalidInput(f"longer than {max_length} characters", field)
    return value


def check_choice(value: Any, field: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise InvalidInput(f"must be one of: {', '.join(choices)}", field)
    return value


def _depth(value: Any, level: int = 1) -> int:
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return max([level, *(_depth(child, level + 1) for child in children)])


def check_extra(value: Any, max_bytes: int, max_depth: int) -> str:
    """``extra`` is a JSON object within the size and depth limits, stored compact."""
    if value is None:
        return "{}"
    if not isinstance(value, dict):
        raise InvalidInput("must be a JSON object", "extra")
    try:
        text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except ValueError as exc:
        raise InvalidInput(f"not valid JSON: {exc}", "extra") from exc
    if len(text.encode("utf-8")) > max_bytes:
        raise InvalidInput(f"larger than {max_bytes} bytes", "extra")
    if _depth(value) > max_depth:
        raise InvalidInput(f"nested deeper than {max_depth} levels", "extra")
    return text
