"""SQL for writing strength training: programs, workouts, exercises, sessions and sets.

Every column name comes from the domain's TABLES, so no request text reaches the SQL
except as a parameter.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.domain.strength_training import TABLES

Row = dict[str, Any]


def insert(conn: sqlite3.Connection, table: str, row: Row, written_by: str,
           written_at: str) -> int:
    columns = (*TABLES[table], "written_by", "written_at")
    values = [row.get(c) for c in TABLES[table]] + [written_by, written_at]
    cur = conn.execute(f"INSERT INTO {table} ({', '.join(columns)})"
                       f" VALUES ({', '.join('?' for _ in columns)})", values)
    return cur.lastrowid


def update(conn: sqlite3.Connection, table: str, row_id: int, row: Row, written_by: str,
           written_at: str) -> None:
    """Set the given columns of one row; the rest stay as they are."""
    columns = [c for c in TABLES[table] if c in row]
    assignments = [f"{c} = ?" for c in columns] + ["written_by = ?", "written_at = ?"]
    conn.execute(f"UPDATE {table} SET {', '.join(assignments)} WHERE id = ?",
                 [row[c] for c in columns] + [written_by, written_at, row_id])


def get(conn: sqlite3.Connection, table: str, row_id: int) -> Row | None:
    assert table in TABLES
    found = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    return None if found is None else dict(found)


def exists(conn: sqlite3.Connection, table: str, row_id: int) -> bool:
    """Whether a row exists; ``table`` may be a strength-training table or the device's
    ``exercise_session``."""
    assert table in TABLES or table == "exercise_session"
    return conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone() is not None


def delete(conn: sqlite3.Connection, table: str, row_id: int) -> int:
    """Delete one row. Sets go with their workout or session, and links to it are
    cleared (the migration's foreign keys)."""
    assert table in TABLES
    return conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,)).rowcount


def delete_children(conn: sqlite3.Connection, table: str, parent: str, parent_id: int) -> int:
    assert table in TABLES and parent in TABLES[table]
    return conn.execute(f"DELETE FROM {table} WHERE {parent} = ?", (parent_id,)).rowcount


def child_ids(conn: sqlite3.Connection, table: str, parent: str, parent_id: int) -> list[int]:
    assert table in TABLES and parent in TABLES[table]
    return [r[0] for r in conn.execute(f"SELECT id FROM {table} WHERE {parent} = ?"
                                       " ORDER BY position, id", (parent_id,))]


def next_position(conn: sqlite3.Connection, table: str, parent: str, parent_id: int) -> int:
    """One past the last position under a parent, so a new row goes at the end."""
    assert table in TABLES and parent in TABLES[table]
    last = conn.execute(f"SELECT MAX(position) FROM {table} WHERE {parent} = ?",
                        (parent_id,)).fetchone()[0]
    return 1 if last is None else last + 1


def copy_prescription(conn: sqlite3.Connection, workout_id: int, session_id: int,
                      written_by: str, written_at: str) -> int:
    """Copy a workout's prescribed sets to a session, as the session's own plan."""
    columns = [c for c in TABLES["prescribed_set"] if c not in ("workout_id",
                                                                "training_session_id")]
    return conn.execute(
        f"INSERT INTO prescribed_set (training_session_id, {', '.join(columns)},"
        " written_by, written_at)"
        f" SELECT ?, {', '.join(columns)}, ?, ? FROM prescribed_set WHERE workout_id = ?"
        " ORDER BY position, id", (session_id, written_by, written_at, workout_id)).rowcount


def exercise_named(conn: sqlite3.Connection, name: str) -> Row | None:
    """The exercise with this name, ignoring case."""
    found = conn.execute("SELECT * FROM exercise WHERE name = ? COLLATE NOCASE",
                         (name,)).fetchone()
    return None if found is None else dict(found)


def exercise_sets(conn: sqlite3.Connection, exercise_id: int) -> int:
    """How many prescribed and performed sets name this exercise."""
    return conn.execute("SELECT (SELECT COUNT(*) FROM prescribed_set WHERE exercise_id = ?)"
                        " + (SELECT COUNT(*) FROM performed_set WHERE exercise_id = ?)",
                        (exercise_id, exercise_id)).fetchone()[0]


def exercise_id(conn: sqlite3.Connection, name: str, written_by: str, written_at: str) -> int:
    """The id of the exercise with this name, created if it is new."""
    found = exercise_named(conn, name)
    if found is not None:
        return found["id"]
    return insert(conn, "exercise", {"name": name, "notes": None}, written_by, written_at)
