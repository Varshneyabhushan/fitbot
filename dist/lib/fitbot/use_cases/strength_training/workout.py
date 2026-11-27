"""create_workout, update_workout, delete_workout: a planned day and its prescription.

A workout's prescription is its list of prescribed sets, given whole: on update, a list
of sets replaces the old one, and leaving ``sets`` out keeps it; sessions started from it
keep their own copies. Without a position, a workout goes at the end of its program's
rotation. Deleting a workout deletes its prescribed sets; sessions that followed it keep
their own plan and their performed sets.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain import strength_training as st
from fitbot.domain.sources import Caller
from fitbot.persistence import strength_training as db
from fitbot.use_cases.strength_training import shared
from fitbot.utils.values import now

TABLE = "workout"
SETS = "prescribed_set"
NAMES = [f.name for f in st.WORKOUT_FIELDS]
REFS = {"program_id": "program"}


def _place(conn: sqlite3.Connection, row: dict[str, Any], moved: bool) -> None:
    """A workout in a program, given no position, goes at the end of the rotation; a
    workout leaving its program leaves its place too."""
    if row["program_id"] is None and moved:
        row["position"] = None
    if row["program_id"] is not None and row["position"] is None and moved:
        row["position"] = db.next_position(conn, TABLE, "program_id", row["program_id"])


class CreateWorkout:
    op = "create_workout"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            sets = shared.set_list(request, self.limits, required=False)
            row = st.check_workout(shared.fields_of(request, ("op", "sets")))
            shared.references(self.conn, row, REFS)
            _place(self.conn, row, moved=True)
            at = now()
            rid = db.insert(self.conn, TABLE, row, caller.user, at)
            return {"id": rid, "position": row["position"],
                    "set_ids": shared.write_prescription(self.conn, sets, "workout_id", rid,
                                                         caller, at)}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class UpdateWorkout:
    """Changes only the fields given; ``sets``, when given, replaces the prescription."""

    op = "update_workout"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            stored = kept["before"] = shared.found(self.conn, TABLE, rid)
            given = shared.fields_of(request, ("op", "id", "sets"))
            row = st.check_workout(shared.patched(stored, given, NAMES))
            shared.references(self.conn, row, REFS)
            _place(self.conn, row, moved=row["program_id"] != stored["program_id"])
            at = now()
            db.update(self.conn, TABLE, rid, row, caller.user, at)
            result: dict[str, Any] = {"id": rid, "position": row["position"]}
            if "sets" in request:
                sets = shared.set_list(request, self.limits, required=True)
                kept["before_sets"] = shared.sets_of(self.conn, SETS, "workout_id", rid)
                db.delete_children(self.conn, SETS, "workout_id", rid)
                result["set_ids"] = shared.write_prescription(self.conn, sets, "workout_id",
                                                              rid, caller, at)
            return result

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class DeleteWorkout:
    op = "delete_workout"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            kept["before_sets"] = shared.sets_of(self.conn, SETS, "workout_id", rid)
            db.delete(self.conn, TABLE, rid)
            return {"id": rid, "deleted": 1}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
