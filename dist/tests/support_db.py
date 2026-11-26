"""Database test setup: a fresh, migrated database per test, the data service's use cases
over it, and callers to act as."""

from __future__ import annotations

import shutil
import tempfile
import tomllib
from pathlib import Path

from support import DIST

from fitbot.apps.data_service import build_use_cases
from fitbot.config import ingest_limits
from fitbot.domain.sources import Caller
from fitbot.persistence.connection import connect, migrate

MIGRATIONS = DIST / "data" / "migrations"
BUILD_SETTINGS = tomllib.loads((DIST / "config" / "fitbot.toml").read_text())
ROOT = Caller(0, "root")
AGENT = Caller(1001, "fitbot")
WHOOP = Caller(1002, "fitbot_whoop")


class TempDatabase:
    def __init__(self, settings: dict | None = None) -> None:
        # A short directory: Unix socket paths are limited to about 100 characters.
        self.dir = Path(tempfile.mkdtemp(prefix="fb"))
        self.path = self.dir / "health.db"
        self.conn = connect(self.path)
        migrate(self.conn, MIGRATIONS)
        self.use_cases = build_use_cases(self.conn, ingest_limits(settings or BUILD_SETTINGS))

    def call(self, caller: Caller, op: str, **fields) -> dict:
        return self.use_cases[op].execute(caller, {"op": op, **fields})

    def close(self) -> None:
        self.conn.close()
        shutil.rmtree(self.dir, ignore_errors=True)
