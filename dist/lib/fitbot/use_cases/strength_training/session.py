"""start_session, update_session, log_session, delete_session: a session actually trained.

A session is started when training starts (now, unless a start is given), its sets are
logged as they happen (``log_set``), and it is ended with ``update_session``. A session
done earlier is logged whole with ``log_session``. Deleting a session deletes its sets.

A session following a workout gets its own copy of the workout's prescribed sets when it
starts, or when it is first linked to a workout, unless the request gives the session's
plan itself (``prescribed_sets``). The copy is the session's: ``update_session`` with
``prescribed_sets`` replaces it, for that day only.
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

TABLE = "training_session"
SETS = "performed_set"
REFS = {"workout_id": "workout", "exercise_session_id": "exercise_session"}
PLAN = "prescribed_sets"
PARENT = "training_session_id"
# The fields a request gives: each time and its offset, and the session's own fields.
NAMES = [n for names in st.SESSION_TIMES for n in names[:2]] + [f.name for f in st.SESSION_FIELDS]


def _write_sets(conn: sqlite3.Connection, sets: list[Any], session_id: int, caller: Caller,
                at: str) -> list[int]:
    ids = []
    for index, item in enumerate(sets):
        checked = st.check_performed_set(item, f"sets[{index}].")
        if checked["position"] is None:
            checked["position"] = index + 1
        row = shared.stored_set(conn, checked, "training_session_id", session_id, caller, at)
        ids.append(db.insert(conn, SETS, row, caller.user, at))
    return ids


def _plan(conn: sqlite3.Connection, request: dict[str, Any], limits: IngestLimits,
          workout_id: int | None, session_id: int, caller: Caller, at: str) -> int:
    """The session's own plan: the request's, else a copy of its workout's. Returns how
    many prescribed sets it has."""
    if PLAN in request:
        sets = shared.set_list(request, limits, required=True, key=PLAN)
        return len(shared.write_prescription(conn, sets, PARENT, session_id, caller, at, PLAN))
    if workout_id is None:
        return 0
    return db.copy_prescription(conn, workout_id, session_id, caller.user, at)


class StartSession:
    op = "start_session"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            at = now()
            given = shared.fields_of(request, ("op", PLAN))
            given.setdefault("start_time", at)
            row = st.check_session(given)
            shared.references(self.conn, row, REFS)
            rid = db.insert(self.conn, TABLE, row, caller.user, at)
            planned = _plan(self.conn, request, self.limits, row["workout_id"], rid, caller, at)
            return {"id": rid, "start_time": row["start_time"], "prescribed_sets": planned}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class UpdateSession:
    """Changes only the fields given; a field given as null is cleared. Ending a session
    is giving its ``end_time``."""

    op = "update_session"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            stored = kept["before"] = shared.found(self.conn, TABLE, rid)
            given = shared.fields_of(request, ("op", "id", PLAN))
            row = st.check_session(shared.patched(stored, given, NAMES))
            shared.references(self.conn, row, REFS)
            at = now()
            db.update(self.conn, TABLE, rid, row, caller.user, at)
            result: dict[str, Any] = {"id": rid}
            had = shared.sets_of(self.conn, "prescribed_set", PARENT, rid)
            if PLAN in request:
                kept["before_prescribed_sets"] = had
                db.delete_children(self.conn, "prescribed_set", PARENT, rid)
                result[PLAN] = _plan(self.conn, request, self.limits, None, rid, caller, at)
            elif not had and row["workout_id"] not in (None, stored["workout_id"]):
                result[PLAN] = _plan(self.conn, request, self.limits, row["workout_id"], rid,
                                     caller, at)
            return result

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class LogSession:
    """A whole session at once, after the fact: its start is required."""

    op = "log_session"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            sets = shared.set_list(request, self.limits, required=True)
            row = st.check_session(shared.fields_of(request, ("op", "sets", PLAN)))
            shared.references(self.conn, row, REFS)
            at = now()
            rid = db.insert(self.conn, TABLE, row, caller.user, at)
            planned = _plan(self.conn, request, self.limits, row["workout_id"], rid, caller, at)
            return {"id": rid, "set_ids": _write_sets(self.conn, sets, rid, caller, at),
                    "prescribed_sets": planned}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)


class DeleteSession:
    op = "delete_session"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work(kept: dict[str, Any]) -> dict[str, Any]:
            rid = shared.row_id(request)
            kept["before"] = shared.found(self.conn, TABLE, rid)
            kept["before_sets"] = shared.sets_of(self.conn, SETS, PARENT, rid)
            kept["before_prescribed_sets"] = shared.sets_of(self.conn, "prescribed_set",
                                                            PARENT, rid)
            db.delete(self.conn, TABLE, rid)
            return {"id": rid, "deleted": 1}

        return shared.run(self.conn, caller, self.op, TABLE, request, work)
