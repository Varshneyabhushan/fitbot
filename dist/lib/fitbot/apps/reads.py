"""The strength-training reads every adapter offers, by name: each is a shared read-only
query with its arguments, and its result is always an object. A read that finds nothing
by the id or name it was given raises NotFound, like an operation does.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from fitbot.domain.strength_training import NotFound
from fitbot.persistence import strength_training_queries as q
from fitbot.persistence.connection import connect_read_only


def _found(value: Any, what: str) -> Any:
    if value is None:
        raise NotFound(f"no {what}")
    return value


QUERIES: dict[str, Callable[..., dict[str, Any]]] = {
    "list_programs": lambda c: {"programs": q.list_programs(c)},
    "get_program": lambda c, id: _found(q.get_program(c, id), f"program with id {id}"),
    "get_workout": lambda c, id: _found(q.get_workout(c, id), f"workout with id {id}"),
    "list_exercises": lambda c: {"exercises": q.list_exercises(c)},
    "list_sessions": lambda c, since=None, until=None, limit=50: {
        "sessions": q.list_sessions(c, since, until, limit)},
    "get_session": lambda c, id: _found(q.get_session(c, id), f"session with id {id}"),
    "exercise_history": lambda c, exercise, sessions=20: _found(
        q.exercise_history(c, exercise, sessions), f"exercise named {exercise!r}"),
}


def reader(db: Path) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    """Runs a named read on its own read-only connection, so each sees the latest writes."""
    def run_query(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        with closing(connect_read_only(db)) as conn:
            return QUERIES[name](conn, **arguments)

    return run_query
