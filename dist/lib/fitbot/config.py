"""The only module that reads the environment and the settings file.

Every path has a default for a standard install; tests and other layouts override them
with environment variables. The settings are the data service's limits, typed.
"""

from __future__ import annotations

import dataclasses
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fitbot.errors import InvalidInput

_DIST = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Paths:
    db: Path
    migrations: Path
    ingest_socket: Path
    settings: Path  # the build's settings file; root-owned in an install


def paths() -> Paths:
    env = os.environ
    return Paths(
        db=Path(env.get("FITBOT_DB", "/srv/fitbot/data/health.db")),
        migrations=Path(env.get("FITBOT_MIGRATIONS", str(_DIST / "data" / "migrations"))),
        ingest_socket=Path(env.get("FITBOT_INGEST_SOCKET", "/run/fitbot/ingest.sock")),
        settings=Path(env.get("FITBOT_SETTINGS", str(_DIST / "config" / "fitbot.toml"))),
    )


def _limit(meaning: str, low: int, high: int) -> Any:
    return field(metadata={"meaning": meaning, "low": low, "high": high})


@dataclass(frozen=True)
class IngestLimits:
    max_records_per_request: int = _limit("records one request may carry", 1, 1_000_000)
    max_request_bytes: int = _limit("largest single request, bytes", 65_536, 1 << 31)
    max_json_bytes: int = _limit("largest JSON object, bytes", 256, 1 << 28)
    max_json_depth: int = _limit("deepest nesting of a JSON object", 1, 256)


def ingest_limits(raw: dict[str, Any]) -> IngestLimits:
    """The [ingest] section, checked: every limit present, a whole number, in range."""
    unknown = sorted(set(raw) - {"ingest"})
    if unknown:
        raise InvalidInput(f"unknown section [{unknown[0]}] in the settings", unknown[0])
    section = raw.get("ingest")
    if not isinstance(section, dict):
        raise InvalidInput("the settings need an [ingest] section", "ingest")
    fields = {f.name: f for f in dataclasses.fields(IngestLimits)}
    extra = sorted(set(section) - set(fields))
    if extra:
        raise InvalidInput(f"unknown setting ingest.{extra[0]}", f"ingest.{extra[0]}")
    values = {}
    for name, f in fields.items():
        key, value = f"ingest.{name}", section.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidInput(f"{key} must be a whole number", key)
        if not f.metadata["low"] <= value <= f.metadata["high"]:
            raise InvalidInput(f"{key} must be between {f.metadata['low']} and "
                               f"{f.metadata['high']}", key)
        values[name] = value
    return IngestLimits(**values)


def read_settings(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InvalidInput(f"settings file {path} is missing") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise InvalidInput(f"{path} is not valid TOML: {exc}") from exc
