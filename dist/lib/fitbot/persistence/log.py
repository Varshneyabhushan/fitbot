"""SQL for ingest_log: one row per operation, successful or not."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fitbot.utils.values import now


def record(conn: sqlite3.Connection, uid: int, user: str, op: str, ok: bool,
           measure: str | None = None, source: str | None = None, count: int | None = None,
           detail: Any = None) -> None:
    conn.execute(
        "INSERT INTO ingest_log (at, uid, user, op, measure, source, count, ok, detail)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now(), uid, user, op, measure, source, count, 1 if ok else 0,
         json.dumps(detail) if detail is not None else None),
    )
