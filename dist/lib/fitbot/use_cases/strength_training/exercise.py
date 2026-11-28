"""create_exercise, update_exercise, delete_exercise: an exercise and its details.

Exercises are also created by name when a set first names them; create_exercise makes
one before that. A name another exercise has is refused: merging two exercises would
rewrite their history, and is not offered. For the same reason an exercise that a set
names cannot be deleted.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.domain import strength_training as st
from fitbot.domain.sources import Caller
from fitbot.errors import InvalidInput
from fitbot.persistence import strength_training as db
from fitbot.use_cases.strength_training import shared
from fitbot.utils.values import now

TABLE = "exercise"
NAMES = [f.name for f in st.EXERCISE_FIELDS]


def _unique(conn: sqlite3.Connection, name: str, rid: int | None = None) -> None:
    other = db.exercise_named(conn, name)
    if other is not None and other["id"] != rid:
        raise InvalidInput(f"another exercise is named {other['name']!r} "
                           f"(id {other['id']})", "name")


class CreateExercise:
    op = "create_exercise"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            row = st.check_exercise(shared.fields_of(request, ("op",)))
            _unique(self.conn, row["name"])
            return {"id": db.insert(self.conn, TABLE, row, caller.user, now()),
                    "name": row["name"]}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class UpdateExercise:
    op = "update_exercise"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            stored = kept["before"] = shared.found(self.conn, TABLE, rid)
            row = st.check_exercise(shared.patched(stored, shared.fields_of(request), NAMES))
            _unique(self.conn, row["name"], rid)
            db.update(self.conn, TABLE, rid, row, caller.user, now())
            return {"id": rid, "name": row["name"]}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class DeleteExercise:
    op = "delete_exercise"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            used = db.exercise_sets(self.conn, rid)
            if used:
                raise st.InUse(f"{used} sets name this exercise; delete or change them "
                               "first", "id", sets=used)
            db.delete(self.conn, TABLE, rid)
            return {"id": rid, "deleted": 1}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
