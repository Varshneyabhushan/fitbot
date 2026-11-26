"""SQL for the sources table."""

from __future__ import annotations

import sqlite3

from fitbot.domain.sources import Source
from fitbot.utils.values import now


def get(conn: sqlite3.Connection, name: str) -> Source | None:
    row = conn.execute(
        "SELECT name, owner_uid, owner_name FROM sources WHERE name = ?", (name,)
    ).fetchone()
    return Source(row["name"], row["owner_uid"], row["owner_name"]) if row else None


def insert(conn: sqlite3.Connection, name: str, owner_uid: int, owner_name: str) -> None:
    conn.execute(
        "INSERT INTO sources (name, owner_uid, owner_name, registered_at) VALUES (?, ?, ?, ?)",
        (name, owner_uid, owner_name, now()),
    )


def set_status(conn: sqlite3.Connection, name: str, status: str, details: str | None,
               last_sync_at: str | None) -> None:
    conn.execute(
        "UPDATE sources SET status = ?, details = ?, last_sync_at = COALESCE(?, last_sync_at)"
        " WHERE name = ?",
        (status, details, last_sync_at, name),
    )


def set_owner(conn: sqlite3.Connection, name: str, owner_uid: int, owner_name: str) -> None:
    conn.execute(
        "UPDATE sources SET owner_uid = ?, owner_name = ? WHERE name = ?",
        (owner_uid, owner_name, name),
    )


def list_all(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT name, owner_name, registered_at, last_sync_at, status, details"
            " FROM sources ORDER BY name"
        )
    ]
