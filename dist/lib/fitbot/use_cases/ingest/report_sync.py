"""report_sync: an integration reports how its last sync went, so a failing or stale
source can be noticed."""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.sources import Caller, check_status
from fitbot.errors import InvalidInput
from fitbot.persistence import sources
from fitbot.use_cases.ingest.shared.audit import Outcome, audited
from fitbot.use_cases.ingest.shared.owned_source import owned_source
from fitbot.utils import values as V


class ReportSync:
    op = "report_sync"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            source = owned_source(self.conn, caller, request.get("source"))
            status = check_status(request.get("status"))
            raw = request.get("details")
            if raw is None:
                details = None
            elif isinstance(raw, dict):
                details = V.check_json_object(raw, "details", self.limits.max_json_bytes,
                                              self.limits.max_json_depth)
            elif isinstance(raw, str):
                details = V.check_text(raw, "details")
            else:
                raise InvalidInput("must be text or a JSON object", "details")
            last_sync = request.get("last_sync_at")
            if last_sync is not None:
                last_sync = V.format_time(V.parse_time(last_sync, "last_sync_at"))
            elif status == "ok":
                last_sync = V.now()
            sources.set_status(self.conn, source.name, status, details, last_sync)
            return Outcome({"source": source.name, "status": status}, source=source.name,
                           detail={"status": status})

        return audited(self.conn, caller, self.op, request, work)
