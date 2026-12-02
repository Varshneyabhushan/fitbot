"""The only module that reads the environment and the settings file.

Every path has a default for a standard install; tests and other layouts override them
with environment variables. The settings are the data service's limits, typed.
"""

from __future__ import annotations

import dataclasses
import os
import re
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
    whoop_dir: Path  # the WHOOP integration's keys, tokens and queue
    whoop_settings: Path
    web_pages: Path  # the web app's pages, shipped in the build


def paths() -> Paths:
    env = os.environ
    return Paths(
        db=Path(env.get("FITBOT_DB", "/srv/fitbot/data/health.db")),
        migrations=Path(env.get("FITBOT_MIGRATIONS", str(_DIST / "data" / "migrations"))),
        ingest_socket=Path(env.get("FITBOT_INGEST_SOCKET", "/run/fitbot/ingest.sock")),
        settings=Path(env.get("FITBOT_SETTINGS", str(_DIST / "config" / "fitbot.toml"))),
        whoop_dir=Path(env.get("FITBOT_WHOOP_DIR", "/srv/fitbot/whoop")),
        whoop_settings=Path(env.get("FITBOT_WHOOP_SETTINGS",
                                    str(_DIST / "config" / "whoop.toml"))),
        web_pages=Path(env.get("FITBOT_WEB_PAGES", str(_DIST / "web"))),
    )


def web_listen() -> tuple[str, int]:
    """Where fitbot-web listens: $FITBOT_WEB_LISTEN, host:port, on localhost unless told."""
    raw = os.environ.get("FITBOT_WEB_LISTEN", "127.0.0.1:8793")
    host, _, port = raw.rpartition(":")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise InvalidInput(f"FITBOT_WEB_LISTEN must be host:port, not {raw!r}",
                           "FITBOT_WEB_LISTEN")
    return host.strip("[]"), int(port)


WEB_URL = re.compile(r"^https?://[^/\s]+(/[^\s]*)?$")


def web_url() -> str | None:
    """Where the person opens the web app, as they reach it (https://host[:port][/path]),
    without a trailing slash; None when not given. $FITBOT_WEB_URL, else the
    FITBOT_WEB_URL line of the web app's settings ($FITBOT_WEB_CONF,
    /etc/fitbot/web.conf), which install.sh --web-url writes. One not shaped like a URL
    is left out, so a bad setting loses the link rather than the tools."""
    raw = os.environ.get("FITBOT_WEB_URL")
    if raw is None:
        try:
            text = Path(os.environ.get("FITBOT_WEB_CONF", "/etc/fitbot/web.conf")).read_text()
        except OSError:
            return None
        found = re.search(r"^FITBOT_WEB_URL=(.*)$", text, re.M)
        raw = found.group(1) if found else None
    raw = (raw or "").strip().rstrip("/")
    return raw if WEB_URL.match(raw) else None


def session_webhook() -> tuple[str, str] | None:
    """The agent's webhook for a finished session, as (URL, secret): $FITBOT_SESSION_
    WEBHOOK_URL and _SECRET, which install.sh --session-webhook gives fitbot-web. None
    without both, and then nothing is sent."""
    return _webhook("FITBOT_SESSION_WEBHOOK")


def session_start_webhook() -> tuple[str, str] | None:
    """The agent's webhook for a session started from a workout, as (URL, secret):
    $FITBOT_SESSION_START_WEBHOOK_URL and _SECRET, set up with the other one. None
    without both, and then nothing is sent."""
    return _webhook("FITBOT_SESSION_START_WEBHOOK")


def _webhook(prefix: str) -> tuple[str, str] | None:
    url = os.environ.get(prefix + "_URL", "").strip()
    secret = os.environ.get(prefix + "_SECRET", "").strip()
    return (url, secret) if secret and WEB_URL.match(url) else None


def _limit(low: int, high: int) -> Any:
    return field(metadata={"low": low, "high": high})


@dataclass(frozen=True)
class IngestLimits:
    """What each limit means is in config/fitbot.toml; the bounds only refuse nonsense."""

    max_records_per_request: int = _limit(1, 1_000_000)
    max_request_bytes: int = _limit(65_536, 1 << 31)
    max_json_bytes: int = _limit(256, 1 << 28)
    max_json_depth: int = _limit(1, 256)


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


@dataclass(frozen=True)
class WhoopSettings:
    window_hours: int
    check_every_hours: int
    webhook: bool
    listen_host: str
    listen_port: int
    webhook_path: str


def whoop_settings(raw: dict[str, Any]) -> WhoopSettings:
    """The WHOOP integration's settings, checked."""
    sync, hook = raw.get("sync") or {}, raw.get("webhook") or {}

    def whole(section: dict[str, Any], key: str, low: int, high: int) -> int:
        value = section.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise InvalidInput(f"{key} must be a whole number from {low} to {high}", key)
        return value

    if not isinstance(sync.get("webhook"), bool):
        raise InvalidInput("sync.webhook must be true or false", "sync.webhook")
    return WhoopSettings(
        window_hours=whole(sync, "window_hours", 1, 24 * 30),
        check_every_hours=whole(sync, "check_every_hours", 1, 24 * 7),
        webhook=sync["webhook"],
        listen_host=str(hook.get("listen_host", "127.0.0.1")),
        listen_port=whole(hook, "listen_port", 1, 65535),
        webhook_path=str(hook.get("path", "/whoop/webhook")),
    )
