"""SQL for source_records: each source's original records, kept verbatim."""

from __future__ import annotations

import sqlite3


def upsert(conn: sqlite3.Connection, source: str, kind: str, source_id: str, body: str,
           written_by: str, written_at: str) -> bool:
    """Keep an original record, replacing the one with the same (source, kind, source_id).
    Returns True if it was new."""
    existing = conn.execute(
        "SELECT id FROM source_records WHERE source = ? AND kind = ? AND source_id = ?",
        (source, kind, source_id)).fetchone()
    if existing is None:
        conn.execute("INSERT INTO source_records (source, kind, source_id, body, written_by,"
                     " written_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (source, kind, source_id, body, written_by, written_at))
        return True
    conn.execute("UPDATE source_records SET body = ?, written_by = ?, written_at = ?"
                 " WHERE id = ?", (body, written_by, written_at, existing[0]))
    return False


def delete(conn: sqlite3.Connection, source: str, kind: str, source_ids: list[str]) -> int:
    sql = "DELETE FROM source_records WHERE source = ? AND kind = ? AND source_id = ?"
    return sum(conn.execute(sql, (source, kind, sid)).rowcount for sid in source_ids)


def kinds(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT source, kind, COUNT(*) AS records FROM source_records"
        " GROUP BY source, kind ORDER BY source, kind")]
