"""The data service: owns the health database and serves the ingest socket.

    python3 -m fitbot.apps.data_service

Run as the data user, under systemd socket activation in an install, or on
$FITBOT_INGEST_SOCKET otherwise. At start it applies migrations and refreshes the stored
facts. It reads only the build's settings, which the agent cannot change.
"""

from __future__ import annotations

import os
import sqlite3
from typing import Any

from fitbot import config
from fitbot.adapters.socket_server import Dispatcher, serve, user_name
from fitbot.config import IngestLimits, ingest_limits, read_settings
from fitbot.domain.measures import MEASURES
from fitbot.domain.sources import Caller
from fitbot.persistence.connection import connect, migrate
from fitbot.use_cases.ingest.adopt_source import AdoptSource
from fitbot.use_cases.ingest.delete_originals import DeleteOriginals
from fitbot.use_cases.ingest.delete_records import DeleteRecords
from fitbot.use_cases.ingest.describe import Describe
from fitbot.use_cases.ingest.record_measure import RecordMeasure
from fitbot.use_cases.ingest.record_originals import RecordOriginals
from fitbot.use_cases.ingest.refresh_facts import RefreshFacts
from fitbot.use_cases.ingest.register_source import RegisterSource
from fitbot.use_cases.ingest.report_sync import ReportSync
from fitbot.use_cases.strength_training.exercise import (CreateExercise, DeleteExercise,
                                                         UpdateExercise)
from fitbot.use_cases.strength_training.performed_set import DeleteSet, LogSet, UpdateSet
from fitbot.use_cases.strength_training.program import (CreateProgram, DeleteProgram,
                                                        UpdateProgram)
from fitbot.use_cases.strength_training.session import (DeleteSession, LogSession,
                                                        StartSession, UpdateSession)
from fitbot.use_cases.strength_training.workout import (CreateWorkout, DeleteWorkout,
                                                        UpdateWorkout)


def build_refresh_facts(conn: sqlite3.Connection) -> RefreshFacts:
    """Run once at start, as the service itself; not an operation callers invoke."""
    return RefreshFacts(conn, MEASURES.values())


def build_use_cases(conn: sqlite3.Connection, limits: IngestLimits) -> dict[str, Any]:
    """Every operation callers can invoke, by name."""
    use_cases: dict[str, Any] = {}
    for use_case in (RegisterSource(conn), RecordOriginals(conn, limits),
                     DeleteOriginals(conn, limits), ReportSync(conn, limits),
                     AdoptSource(conn)):
        use_cases[use_case.op] = use_case
    for measure in MEASURES.values():
        for use_case in (RecordMeasure(conn, measure, limits),
                         DeleteRecords(conn, measure, limits)):
            use_cases[use_case.op] = use_case
    for use_case in (CreateProgram(conn), UpdateProgram(conn), DeleteProgram(conn),
                     CreateWorkout(conn, limits), UpdateWorkout(conn, limits),
                     DeleteWorkout(conn), CreateExercise(conn), UpdateExercise(conn),
                     DeleteExercise(conn),
                     StartSession(conn, limits), UpdateSession(conn, limits), LogSession(conn, limits),
                     DeleteSession(conn), LogSet(conn), UpdateSet(conn), DeleteSet(conn)):
        use_cases[use_case.op] = use_case
    describe = Describe(conn, MEASURES.values(), [*use_cases, "describe"], limits)
    use_cases[describe.op] = describe
    return use_cases


def main() -> None:
    paths = config.paths()
    limits = ingest_limits(read_settings(paths.settings))
    conn = connect(paths.db)
    for name in migrate(conn, paths.migrations):
        print(f"applied migration {name}", flush=True)
    me = Caller(os.getuid(), user_name(os.getuid()))
    changed = build_refresh_facts(conn).execute(me, {})["changed"]
    if changed:
        print(f"refreshed stored facts: {changed}", flush=True)
    dispatcher = Dispatcher(build_use_cases(conn, limits), limits.max_request_bytes)
    server = serve(dispatcher, paths.ingest_socket)
    print(f"ingest service ready: {paths.db}", flush=True)
    try:
        server.serve_forever()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
