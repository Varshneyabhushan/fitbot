"""The MCP server's composition root: strength-training tools over stdio.

    python3 -m fitbot.apps.mcp        (installed as fitbot-mcp)

Writes go through the ingest socket as whoever started this process; reads open the
database read-only, once per call, so each sees the latest writes.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from fitbot import config
from fitbot.adapters.mcp_server import READS, SESSION_PAGE, NotFoundError, Page, Server, serve
from fitbot.integrations.ingest import IngestClient
from fitbot.persistence import strength_training_queries as q
from fitbot.persistence.connection import connect_read_only


def _found(value: Any, what: str) -> Any:
    if value is None:
        raise NotFoundError(f"no {what}")
    return value


# Each read tool's query, with the tool's arguments; a result is always an object.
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
assert set(QUERIES) == {t.name for t in READS}

# The pages an MCP Apps host shows, shipped beside the code (dist/mcp).
PAGES_DIR = Path(__file__).resolve().parents[3] / "mcp"


def pages() -> list[Page]:
    return [Page(SESSION_PAGE, "Training session",
                 "The session's sets, to log as they are done, with set and rest timers",
                 (PAGES_DIR / "session.html").read_text(encoding="utf-8"))]


def build_server(client: IngestClient | None = None) -> Server:
    paths = config.paths()
    client = client or IngestClient()

    def run_query(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        with closing(connect_read_only(paths.db)) as conn:
            return QUERIES[name](conn, **arguments)

    return Server(lambda op, arguments: client.call(op, **arguments), run_query, pages())


def main() -> None:
    serve(build_server())


if __name__ == "__main__":
    main()
