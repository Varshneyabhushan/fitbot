"""create_program, update_program, delete_program: a training program and its details.

Deleting a program leaves its workouts standing alone, so no session loses the workout
it followed.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.domain import strength_training as st
from fitbot.domain.sources import Caller
from fitbot.persistence import strength_training as db
from fitbot.use_cases.strength_training import shared
from fitbot.utils.values import now

TABLE = "program"
NAMES = [f.name for f in st.PROGRAM_FIELDS]


class CreateProgram:
    op = "create_program"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            row = st.check_program(shared.fields_of(request, ("op",)))
            return {"id": db.insert(self.conn, TABLE, row, caller.user, now())}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class UpdateProgram:
    """Changes only the fields given; a field given as null is cleared."""

    op = "update_program"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            stored = kept["before"] = shared.found(self.conn, TABLE, rid)
            row = st.check_program(shared.patched(stored, shared.fields_of(request), NAMES))
            db.update(self.conn, TABLE, rid, row, caller.user, now())
            return {"id": rid}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class DeleteProgram:
    op = "delete_program"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            db.delete(self.conn, TABLE, rid)
            return {"id": rid, "deleted": 1}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
