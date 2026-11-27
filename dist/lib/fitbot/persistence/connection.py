"""Opening the database and bringing its schema up to date."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fitbot.errors import Busy
from fitbot.utils.values import now

_MIGRATION_RE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


def connect(db_path: Path) -> sqlite3.Connection:
    """The writer's connection. Only the ingest service opens one."""
    # Each socket client has its own thread, but the dispatcher's lock lets one request
    # at a time use this connection, so sharing it across threads is safe.
    conn = sqlite3.connect(str(db_path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # Rollback journal, not WAL: readers open the file read-only and could not create
    # the -shm file WAL needs.
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def connect_read_only(db_path: Path) -> sqlite3.Connection:
    """A reader's connection: what the agent and the query tools use."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """One transaction: committed if the block succeeds, rolled back otherwise. If the
    database stays locked (a long read holds it), nothing is written and Busy is raised,
    so the caller can retry; the connection is never left inside a transaction."""
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as exc:
        raise _busy(exc) from exc
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException as exc:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if isinstance(exc, sqlite3.OperationalError):
            raise _busy(exc) from exc
        raise


def _busy(exc: sqlite3.OperationalError) -> Exception:
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return Busy("the database is busy; nothing was written, retry the request")
    return exc


def migrate(conn: sqlite3.Connection, migrations_dir: Path) -> list[str]:
    """Apply every migration not yet applied, in order, each in its own transaction."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    done = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    found = sorted(
        (int(m.group(1)), path)
        for path in migrations_dir.iterdir()
        if (m := _MIGRATION_RE.match(path.name))
    )
    versions = [version for version, _ in found]
    if len(set(versions)) != len(versions):
        raise RuntimeError(f"two migrations share a version in {migrations_dir}")
    applied = []
    for version, path in found:
        if version in done:
            continue
        with transaction(conn):
            for statement in _statements(path.read_text(encoding="utf-8")):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (version, path.name, now()),
            )
        applied.append(path.name)
    return applied


def _statements(sql: str) -> list[str]:
    """Split a migration into statements. Migrations keep ';' out of literals."""
    lines = [line for line in sql.splitlines() if not line.lstrip().startswith("--")]
    return [part.strip() for part in "\n".join(lines).split(";") if part.strip()]
