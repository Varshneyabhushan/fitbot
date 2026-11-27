"""Read-only queries over strength training, shared by every reader that wants the same
answer: the MCP tools and a UI. Each takes a read-only connection
(``connection.connect_read_only``) and returns plain JSON-ready values.

Sets come in their position order, each with its exercise's name. Nothing is computed
from them: totals and comparisons are the reader's.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.utils import values as V

Row = dict[str, Any]

_SET_COLUMNS = {
    "prescribed_set": "s.id, s.position, e.name AS exercise, s.exercise_id, e.unilateral,"
                      " s.set_type,"
                      " s.amrap, s.repetitions_min, s.repetitions_max, s.load_min,"
                      " s.load_max, s.intensity_pct_1rm, s.rpe_min, s.rpe_max, s.rir_min,"
                      " s.rir_max, s.duration_ms, s.distance, s.rest_ms, s.superset, s.notes",
    "performed_set": "s.id, s.position, e.name AS exercise, s.exercise_id, e.unilateral,"
                     " s.set_type,"
                     " s.repetitions, s.load, s.rpe, s.rir, s.to_failure, s.side,"
                     " s.duration_ms, s.distance, s.superset, s.time, s.notes",
}



def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[Row]:
    return [dict(r) for r in conn.execute(sql, args)]


def _one(conn: sqlite3.Connection, sql: str, args: tuple) -> Row | None:
    found = conn.execute(sql, args).fetchone()
    return None if found is None else dict(found)


def _sets(conn: sqlite3.Connection, table: str, parent: str, parent_id: int) -> list[Row]:
    assert parent in ("workout_id", "training_session_id")
    return _rows(conn, f"SELECT {_SET_COLUMNS[table]} FROM {table} s"
                       " JOIN exercise e ON e.id = s.exercise_id"
                       f" WHERE s.{parent} = ? ORDER BY s.position, s.id", (parent_id,))


def list_programs(conn: sqlite3.Connection) -> list[Row]:
    """Every program, the latest start first, with its workouts in rotation order; then,
    as a program with no id, the workouts that stand alone."""
    programs = _rows(conn, "SELECT id, name, goal, starts_on, ends_on, notes FROM program"
                           " ORDER BY starts_on IS NULL, starts_on DESC, id DESC")
    for p in programs:
        p["workouts"] = _rows(conn, "SELECT id, position, name FROM workout"
                                    " WHERE program_id = ? ORDER BY position, id", (p["id"],))
    alone = _rows(conn, "SELECT id, position, name FROM workout WHERE program_id IS NULL"
                        " ORDER BY name, id")
    if alone:
        programs.append({"id": None, "name": None, "workouts": alone})
    return programs


def get_workout(conn: sqlite3.Connection, workout_id: int) -> Row | None:
    """A workout with its prescribed sets."""
    workout = _one(conn, "SELECT id, program_id, position, name, notes FROM workout"
                         " WHERE id = ?", (workout_id,))
    if workout is not None:
        workout["sets"] = _sets(conn, "prescribed_set", "workout_id", workout_id)
    return workout


def get_program(conn: sqlite3.Connection, program_id: int) -> Row | None:
    """A program with each of its workouts and their prescribed sets."""
    program = _one(conn, "SELECT id, name, goal, starts_on, ends_on, notes FROM program"
                         " WHERE id = ?", (program_id,))
    if program is not None:
        ids = [r["id"] for r in _rows(conn, "SELECT id FROM workout WHERE program_id = ?"
                                            " ORDER BY position, id", (program_id,))]
        program["workouts"] = [get_workout(conn, i) for i in ids]
    return program


def list_exercises(conn: sqlite3.Connection) -> list[Row]:
    """Every exercise, with how many sets of it were performed and when it was last."""
    return _rows(conn, "SELECT e.id, e.name, e.unilateral, e.notes,"
                       " COUNT(s.id) AS performed_sets,"
                       " MAX(t.start_time) AS last_session_start FROM exercise e"
                       " LEFT JOIN performed_set s ON s.exercise_id = e.id"
                       " LEFT JOIN training_session t ON t.id = s.training_session_id"
                       " GROUP BY e.id ORDER BY e.name")


def list_sessions(conn: sqlite3.Connection, since: str | None = None,
                  until: str | None = None, limit: int = 50) -> list[Row]:
    """Sessions newest first, started at or after ``since`` and before ``until`` (UTC),
    each with its workout's name and how many sets it has. A bound may carry any offset."""
    since = None if since is None else V.format_time(V.parse_time(since, "since"))
    until = None if until is None else V.format_time(V.parse_time(until, "until"))
    return _rows(conn, "SELECT t.id, t.start_time, t.start_local, t.end_time, t.end_local,"
                       " t.workout_id, w.name AS workout, t.exercise_session_id, t.rpe,"
                       " t.notes, (SELECT COUNT(*) FROM performed_set s"
                       "  WHERE s.training_session_id = t.id) AS sets"
                       " FROM training_session t LEFT JOIN workout w ON w.id = t.workout_id"
                       " WHERE (? IS NULL OR t.start_time >= ?)"
                       " AND (? IS NULL OR t.start_time < ?)"
                       " ORDER BY t.start_time DESC, t.id DESC LIMIT ?",
                 (since, since, until, until, limit))


def get_session(conn: sqlite3.Connection, session_id: int) -> Row | None:
    """A session with its own plan (its prescribed sets: the workout's as they were when it
    started, changed for the day if they were) next to its performed sets."""
    session = _one(conn, "SELECT t.id, t.start_time, t.start_offset, t.start_local,"
                         " t.end_time, t.end_offset, t.end_local, t.workout_id,"
                         " w.name AS workout, t.exercise_session_id, t.rpe, t.notes"
                         " FROM training_session t LEFT JOIN workout w ON w.id = t.workout_id"
                         " WHERE t.id = ?", (session_id,))
    if session is not None:
        session["prescribed_sets"] = _sets(conn, "prescribed_set", "training_session_id",
                                           session_id)
        session["performed_sets"] = _sets(conn, "performed_set", "training_session_id",
                                          session_id)
    return session


def exercise_history(conn: sqlite3.Connection, exercise: str,
                     sessions: int = 20) -> Row | None:
    """One exercise's performed sets in its latest sessions, newest first. ``exercise``
    is its name, ignoring case."""
    if not isinstance(exercise, str):
        raise TypeError("exercise must be a name")
    found = _one(conn, "SELECT id, name, unilateral, notes FROM exercise"
                       " WHERE name = ? COLLATE NOCASE",
                 (exercise.strip(),))
    if found is None:
        return None
    recent = _rows(conn, "SELECT DISTINCT t.id, t.start_time, t.start_local"
                         " FROM training_session t"
                         " JOIN performed_set s ON s.training_session_id = t.id"
                         " WHERE s.exercise_id = ? ORDER BY t.start_time DESC, t.id DESC"
                         " LIMIT ?", (found["id"], sessions))
    for session in recent:
        session["sets"] = [s for s in _sets(conn, "performed_set", "training_session_id",
                                            session["id"])
                           if s["exercise_id"] == found["id"]]
    found["sessions"] = recent
    return found
