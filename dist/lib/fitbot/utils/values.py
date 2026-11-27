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
# The range of java.time.ZoneOffset, which Health Connect uses for offsets: -18:00 to +18:00.
_OFFSET_LIMIT = dt.timedelta(hours=18)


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


def duration_ms(start: str, end: str) -> int:
    """Milliseconds from one stored time to another."""
    delta = parse_time(end, "end_time") - parse_time(start, "start_time")
    return round(delta.total_seconds() * 1000)


def now() -> str:
    return format_time(dt.datetime.now(dt.timezone.utc))


def parse_offset(value: Any, field: str) -> dt.timedelta:
    """A UTC offset written Z, +HH:MM or -HH:MM."""
    if value == "Z":
        return dt.timedelta(0)
    match = _OFFSET_RE.match(value) if isinstance(value, str) else None
    if not match:
        raise InvalidInput("must look like Z, +05:30 or -04:00", field)
    hours, minutes = int(match.group(1)), int(match.group(2))
    delta = dt.timedelta(hours=hours, minutes=minutes)
    delta = -delta if value.startswith("-") else delta
    if minutes >= 60 or abs(delta) > _OFFSET_LIMIT:
        raise InvalidInput("must be between -18:00 and +18:00", field)
    return delta


def format_offset(delta: dt.timedelta) -> str:
    """An offset written +HH:MM, so one offset is always written the same way."""
    minutes = int(delta.total_seconds() // 60)
    sign = "-" if minutes < 0 else "+"
    return f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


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


def check_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise InvalidInput("must be true or false", field)
    return value


def check_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidInput("must be non-empty text", field)
    return value


def check_date(value: Any, field: str) -> str:
    """A calendar date, YYYY-MM-DD: a local date, with no time or zone."""
    if not isinstance(value, str):
        raise InvalidInput("must be a date, YYYY-MM-DD", field)
    try:
        return dt.date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise InvalidInput(f"not a date (YYYY-MM-DD): {value!r}", field) from exc


def check_choice(value: Any, field: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise InvalidInput(f"must be one of: {', '.join(choices)}", field)
    return value


def _depth(value: Any, level: int = 1) -> int:
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return max([level, *(_depth(child, level + 1) for child in children)])


def check_json_object(value: Any, field: str, max_bytes: int, max_depth: int) -> str:
    """A JSON object within the size and depth limits, as compact JSON text."""
    if not isinstance(value, dict):
        raise InvalidInput("must be a JSON object", field)
    try:
        text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except ValueError as exc:
        raise InvalidInput(f"not valid JSON: {exc}", field) from exc
    if len(text.encode("utf-8")) > max_bytes:
        raise InvalidInput(f"larger than {max_bytes} bytes", field)
    if _depth(value) > max_depth:
        raise InvalidInput(f"nested deeper than {max_depth} levels", field)
    return text
