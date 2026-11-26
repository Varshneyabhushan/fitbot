"""delete_originals: delete a source's original records of one kind, by the source's ids,
as when the source says a record was deleted."""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.sources import Caller
from fitbot.errors import InvalidInput
from fitbot.persistence import originals
from fitbot.use_cases.ingest.shared.audit import Outcome, audited
from fitbot.use_cases.ingest.shared.owned_source import owned_source
from fitbot.utils import values as V


class DeleteOriginals:
    op = "delete_originals"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            source = owned_source(self.conn, caller, request.get("source"))
            kind = V.check_text(request.get("kind"), "kind")
            ids = request.get("source_ids")
            if (not isinstance(ids, list) or not ids
                    or not all(isinstance(i, (str, int)) and not isinstance(i, bool) for i in ids)):
                raise InvalidInput("must be a non-empty list of ids", "source_ids")
            if len(ids) > self.limits.max_records_per_request:
                raise InvalidInput(f"at most {self.limits.max_records_per_request} ids "
                                   "per request", "source_ids")
            ids = [str(i) for i in ids]
            deleted = originals.delete(self.conn, source.name, kind, ids)
            return Outcome({"source": source.name, "deleted": deleted}, source=source.name,
                           count=deleted, detail={"kind": kind, "source_ids": ids})

        return audited(self.conn, caller, self.op, request, work)
