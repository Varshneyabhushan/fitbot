"""Running a write operation in one transaction and recording it in ingest_log.

Success is logged inside the operation's transaction, so the log and the change commit
together. A failure is rolled back and then logged in a transaction of its own; if even
that fails, the original error still reaches the caller.
"""

from __future__ import annotations

import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fitbot.domain.sources import Caller
from fitbot.errors import FitbotError
from fitbot.persistence import log
from fitbot.persistence.connection import transaction


@dataclass
class Outcome:
    result: dict[str, Any]
    measure: str | None = None
    source: str | None = None
    count: int | None = None
    detail: Any = field(default=None)


def audited(conn: sqlite3.Connection, caller: Caller, op: str, request: dict[str, Any],
            work: Callable[[], Outcome]) -> dict[str, Any]:
    try:
        with transaction(conn):
            outcome = work()
            log.record(conn, caller.uid, caller.user, op, True, outcome.measure,
                       outcome.source, outcome.count, outcome.detail)
        return outcome.result
    except Exception as exc:
        error = exc.to_dict() if isinstance(exc, FitbotError) else {"code": "internal"}
        source = request.get("source") if isinstance(request.get("source"), str) else None
        try:
            with transaction(conn):
                log.record(conn, caller.uid, caller.user, op, False, None, source, None, error)
        except Exception as log_exc:  # observability never hides the real error
            print(f"could not log failed {op}: {log_exc!r}", file=sys.stderr, flush=True)
        raise
