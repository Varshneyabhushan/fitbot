"""fitbot-web's composition root: the strength-training web app and its REST API.

    python3 -m fitbot.apps.web        (installed as fitbot-web)

Writes go through the ingest socket as whoever runs this process (fitbot_web in an
install); reads open the database read-only, once per request. When the agent's webhooks
are set, starting a session from a workout tells the agent, so it plans the day, and a
write that ends an open session tells it too, so it debriefs; both in the background.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from typing import Any

from fitbot import config
from fitbot.adapters.http_api import ROUTES, Api, serve
from fitbot.apps.reads import QUERIES, reader
from fitbot.integrations.ingest import IngestClient
from fitbot.integrations.session_webhook import session_finished, session_started

assert {r.name for r in ROUTES if r.read} == set(QUERIES)


Run = Callable[[str, dict[str, Any]], dict[str, Any]]
Announce = Callable[[int, str], None]


def announcing(write: Run, read: Run, announce: Announce | None,
               started: Announce | None = None) -> Run:
    """``write``, and after one that ends a session which was open, ``announce`` with
    the session's id and end. Saving a session already ended announces nothing. After
    one that starts a session following a workout, ``started`` with its id and start; a
    session with no workout has no plan to make."""
    def send(op: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if op == "start_session":
            result = write(op, arguments)
            if started and arguments.get("workout_id") is not None:
                started(result["id"], result["start_time"])
            return result
        ends = op == "update_session" and arguments.get("end_time") is not None
        was_open = False
        if ends:
            try:
                was_open = read("get_session", {"id": arguments.get("id")})["end_time"] is None
            except Exception as exc:  # the write decides what is wrong, and must still run
                print(f"fitbot-web: could not read the session before ending it: {exc}",
                      file=sys.stderr, flush=True)
        result = write(op, arguments)
        if was_open and announce:
            announce(result["id"], arguments["end_time"])
        return result

    return send


def build_api(client: IngestClient | None = None) -> Api:
    client = client or IngestClient()
    paths = config.paths()
    read = reader(paths.db)

    def write(op: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return client.call(op, **arguments)

    def in_background(tell: Callable[..., bool], hook: tuple[str, str] | None) -> Announce | None:
        if not hook:
            return None
        return lambda session_id, at: threading.Thread(
            target=tell, args=(*hook, session_id, at), daemon=True).start()

    finished = in_background(session_finished, config.session_webhook())
    started = in_background(session_started, config.session_start_webhook())
    if finished or started:
        write = announcing(write, read, finished, started)
    return Api(write, read, paths.web_pages)


def main() -> None:
    host, port = config.web_listen()
    server = serve(build_api(), host, port)
    print(f"fitbot-web listening on {host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
