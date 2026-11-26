"""register_source: claim a source name for the calling OS identity.

Registering a name the caller already owns is a no-op, so integrations can call it on
every start.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.persistence import sources
from fitbot.domain.sources import Caller, SourceTaken, check_source_name
from fitbot.use_cases.ingest.shared.audit import Outcome, audited


class RegisterSource:
    op = "register_source"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            name = check_source_name(request.get("source"))
            existing = sources.get(self.conn, name)
            if existing is not None:
                if existing.owner_uid != caller.uid:
                    raise SourceTaken(f"source {name!r} belongs to {existing.owner_name}",
                                      "source")
                return Outcome({"source": name, "registered": False}, source=name,
                               detail="already owned")
            sources.insert(self.conn, name, caller.uid, caller.user)
            return Outcome({"source": name, "registered": True}, source=name)

        return audited(self.conn, caller, self.op, request, work)
