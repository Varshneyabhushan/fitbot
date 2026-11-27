"""What the strength-training operations share: ids in requests, patches, references,
and sets with their exercises."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.sources import Caller
from fitbot.domain.strength_training import EXERCISE, NotFound, check_prescribed_set
from fitbot.errors import InvalidInput
from fitbot.persistence import strength_training as db
from fitbot.use_cases.ingest.shared.audit import Outcome, audited

Row = dict[str, Any]


def run(conn: sqlite3.Connection, caller: Caller, op: str, table: str,
        request: dict[str, Any], work: Callable[[Row], Row]) -> Row:
    """One audited write. ``work`` gets a dict to put what it replaced or deleted in, under
    ``before``, and returns the result. The log keeps both, so a person's own record,
    which no source can send again, can always be put back."""
    def outcome() -> Outcome:
        kept: Row = {}
        result = work(kept)
        return Outcome(result, measure=table, detail={**result, **kept})

    return audited(conn, caller, op, request, outcome)


def row_id(request: dict[str, Any], name: str = "id") -> int:
    value = request.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidInput("must be the row's id, a whole number", name)
    return value


def fields_of(request: dict[str, Any], drop: Iterable[str] = ("op", "id")) -> Row:
    """The request without the operation and the row's id: the fields it gives."""
    return {k: v for k, v in request.items() if k not in set(drop)}


def found(conn: sqlite3.Connection, table: str, rid: int) -> Row:
    row = db.get(conn, table, rid)
    if row is None:
        raise NotFound(f"no {table} with id {rid}", "id")
    return row


def patched(stored: Row, given: Row, names: Iterable[str]) -> Row:
    """A stored row's fields with the given ones over them: a field given as null is
    cleared, a field not given keeps its value."""
    merged = {n: stored[n] for n in names if stored.get(n) is not None}
    merged.update(given)
    for time, offset in (("end_time", "end_offset"), ("start_time", "start_offset")):
        if time in given and given[time] is None and offset not in given:
            merged.pop(offset, None)  # clearing a time clears its offset
    return merged


def references(conn: sqlite3.Connection, row: Row, refs: dict[str, str]) -> None:
    """Every id a row refers to exists: ``refs`` maps a field to its table."""
    for name, table in refs.items():
        if row.get(name) is not None and not db.exists(conn, table, row[name]):
            raise NotFound(f"no {table} with id {row[name]}", name)


def set_list(request: dict[str, Any], limits: IngestLimits, required: bool,
             key: str = "sets") -> list[Any]:
    sets = request.get(key)
    if sets is None and not required:
        return []
    if not isinstance(sets, list):
        raise InvalidInput("must be a list of sets", key)
    if len(sets) > limits.max_records_per_request:
        raise InvalidInput(f"at most {limits.max_records_per_request} sets per request", key)
    return sets


def write_prescription(conn: sqlite3.Connection, sets: list[Any], parent: str,
                       parent_id: int, caller: Caller, at: str, key: str = "sets") -> list[int]:
    """Prescribed sets under a workout or a session; a set's position is its place in the
    list unless given."""
    ids = []
    for index, item in enumerate(sets):
        checked = check_prescribed_set(item, f"{key}[{index}].")
        if checked["position"] is None:
            checked["position"] = index + 1
        row = stored_set(conn, checked, parent, parent_id, caller, at)
        ids.append(db.insert(conn, "prescribed_set", row, caller.user, at))
    return ids


def stored_set(conn: sqlite3.Connection, checked: Row, parent: str, parent_id: int,
               caller: Caller, at: str) -> Row:
    """A checked set as it is stored: under its parent, with its exercise by id (created
    if it is new)."""
    row = {k: v for k, v in checked.items() if k != EXERCISE.name}
    row[parent] = parent_id
    row["exercise_id"] = db.exercise_id(conn, checked[EXERCISE.name], caller.user, at)
    return row


def sets_of(conn: sqlite3.Connection, table: str, parent: str, parent_id: int) -> list[Row]:
    """A parent's stored sets, to keep in the log before they are replaced or deleted."""
    return [r for r in (db.get(conn, table, i) for i in db.child_ids(conn, table, parent,
                                                                      parent_id)) if r]


def exercise_name(conn: sqlite3.Connection, stored: Row) -> Row:
    """A stored set with its exercise's name in place of its id, as a request gives it."""
    exercise = db.get(conn, "exercise", stored["exercise_id"])
    return {**stored, EXERCISE.name: exercise["name"]}
