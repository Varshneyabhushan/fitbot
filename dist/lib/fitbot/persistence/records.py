"""SQL for the measure tables. Table and column names come only from the domain's
definitions, never from a request."""

from __future__ import annotations

import sqlite3
from typing import Any

from collections.abc import Iterator

from fitbot.domain.record import POINT, CheckedRecord, Measure, Part, Parts, Row


def _time_columns(shape: str, with_offsets: bool) -> list[str]:
    if shape == POINT:
        return ["time", "time_offset", "time_local"] if with_offsets else ["time"]
    if with_offsets:
        return ["start_time", "start_offset", "start_local", "end_time", "end_offset", "end_local"]
    return ["start_time", "end_time"]


def record_columns(measure: Measure) -> list[str]:
    return (["source", "source_id"] + _time_columns(measure.shape, True)
            + [f.name for f in measure.stored_fields] + ["extra", "written_by", "written_at"])


def part_columns(part: Part) -> list[str]:
    return ["record_id"] + _time_columns(part.shape, False) + [f.name for f in part.fields]


def upsert(conn: sqlite3.Connection, measure: Measure, source: str, record: CheckedRecord,
           written_by: str, written_at: str) -> tuple[int, bool]:
    """Insert, or replace the record with the same (source, source_id) and its parts; a
    record without a source_id is always inserted. Returns its id and whether it was new."""
    row = {**record.row, "source": source, "written_by": written_by, "written_at": written_at}
    columns = record_columns(measure)
    existing = None if row["source_id"] is None else conn.execute(
        f"SELECT id FROM {measure.name} WHERE source = ? AND source_id = ?",
        (source, row["source_id"])).fetchone()
    if existing is None:
        cur = conn.execute(
            f"INSERT INTO {measure.name} ({', '.join(columns)})"
            f" VALUES ({', '.join('?' for _ in columns)})", [_stored(row[c]) for c in columns])
        record_id = cur.lastrowid
    else:
        record_id = existing[0]
        conn.execute(f"UPDATE {measure.name} SET {', '.join(f'{c} = ?' for c in columns)}"
                     " WHERE id = ?", [_stored(row[c]) for c in columns] + [record_id])
    for part in measure.parts:
        table = f"{measure.name}_{part.name}"
        conn.execute(f"DELETE FROM {table} WHERE record_id = ?", (record_id,))
        cols = part_columns(part)
        for item in record.parts.get(part.name, []):
            values = [record_id] + [_stored(item[c]) for c in cols[1:]]
            conn.execute(f"INSERT INTO {table} ({', '.join(cols)})"
                         f" VALUES ({', '.join('?' for _ in cols)})", values)
    return record_id, existing is None


def _stored(value: Any) -> Any:
    return int(value) if isinstance(value, bool) else value


def delete(conn: sqlite3.Connection, measure: Measure, source: str, key: str,
           values: list[Any]) -> int:
    """Delete a source's records by ``source_id`` or by ``id``, and their parts with them."""
    assert key in ("source_id", "id")
    sql = f"DELETE FROM {measure.name} WHERE source = ? AND {key} = ?"
    return sum(conn.execute(sql, (source, v)).rowcount for v in values)


def stored(conn: sqlite3.Connection, measure: Measure) -> Iterator[tuple[int, Row, Parts]]:
    """Every stored record of a measure, with its parts."""
    for r in conn.execute(f"SELECT * FROM {measure.name}").fetchall():
        parts = {p.name: [dict(x) for x in conn.execute(
            f"SELECT * FROM {measure.name}_{p.name} WHERE record_id = ? ORDER BY id", (r["id"],))]
            for p in measure.parts}
        yield r["id"], dict(r), parts


def set_columns(conn: sqlite3.Connection, measure: Measure, record_id: int, values: Row) -> None:
    """Set some of a record's columns; the names come from the measure's definition."""
    conn.execute(f"UPDATE {measure.name} SET {', '.join(f'{c} = ?' for c in values)}"
                 " WHERE id = ?", [_stored(v) for v in values.values()] + [record_id])


def count(conn: sqlite3.Connection, measure: Measure) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {measure.name}").fetchone()[0]


def text_values(conn: sqlite3.Connection, measure: Measure, column: str) -> list[dict[str, Any]]:
    """The values in use for a text column, per source, most used first: so a writer can
    reuse an existing name instead of a new spelling."""
    return [dict(r) for r in conn.execute(
        f"SELECT source, {column} AS value, COUNT(*) AS records FROM {measure.name}"
        f" WHERE {column} IS NOT NULL GROUP BY source, {column}"
        f" ORDER BY records DESC")]


def extra_keys(conn: sqlite3.Connection, measure: Measure) -> list[dict[str, Any]]:
    """The top-level keys of extra in use, per source."""
    return [dict(r) for r in conn.execute(
        f"SELECT t.source, j.key, COUNT(*) AS records FROM {measure.name} t,"
        f" json_each(t.extra) j GROUP BY t.source, j.key ORDER BY t.source, j.key")]
