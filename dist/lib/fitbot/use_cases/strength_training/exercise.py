"""update_exercise: rename an exercise or change its notes.

Exercises are created by name when a set first names them, so there is no
create_exercise. A rename to a name another exercise has is refused: merging two
exercises would rewrite their history, and is not offered.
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


class UpdateExercise:
    op = "update_exercise"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            stored = kept["before"] = shared.found(self.conn, TABLE, rid)
            row = st.check_exercise(shared.patched(stored, shared.fields_of(request), NAMES))
            other = db.exercise_named(self.conn, row["name"])
            if other is not None and other["id"] != rid:
                raise InvalidInput(f"another exercise is named {other['name']!r} "
                                   f"(id {other['id']})", "name")
            db.update(self.conn, TABLE, rid, row, caller.user, now())
            return {"id": rid, "name": row["name"]}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
