"""log_set, update_set, delete_set: one performed set of a session, as it happens.

Without a position, a set goes after the session's last. An exercise is named in the
person's words and created when it is first named.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.domain import strength_training as st
from fitbot.domain.sources import Caller
from fitbot.persistence import strength_training as db
from fitbot.use_cases.strength_training import shared
from fitbot.utils.values import now

TABLE = "performed_set"
PARENT = "training_session_id"
NAMES = [f.name for f in st.PERFORMED_SET_FIELDS] + [st.SET_TIME]


class LogSet:
    op = "log_set"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            session_id = shared.row_id(request, "session_id")
            shared.found(self.conn, "training_session", session_id)
            checked = st.check_performed_set(shared.fields_of(request, ("op", "session_id")))
            if checked["position"] is None:
                checked["position"] = db.next_position(self.conn, TABLE, PARENT, session_id)
            at = now()
            row = shared.stored_set(self.conn, checked, PARENT, session_id, caller, at)
            return {"id": db.insert(self.conn, TABLE, row, caller.user, at),
                    "position": row["position"], "exercise_id": row["exercise_id"]}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class UpdateSet:
    """Changes only the fields given; a field given as null is cleared."""

    op = "update_set"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            stored = shared.exercise_name(self.conn, kept["before"])
            checked = st.check_performed_set(
                shared.patched(stored, shared.fields_of(request), NAMES))
            at = now()
            row = shared.stored_set(self.conn, checked, PARENT, stored[PARENT], caller, at)
            db.update(self.conn, TABLE, rid, row, caller.user, at)
            return {"id": rid, "exercise_id": row["exercise_id"]}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class DeleteSet:
    op = "delete_set"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            db.delete(self.conn, TABLE, rid)
            return {"id": rid, "deleted": 1}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
