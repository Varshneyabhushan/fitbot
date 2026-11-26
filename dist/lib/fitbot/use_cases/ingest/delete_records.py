"""delete_<measure>: delete records of one measure, by source_id, from a source the caller
owns. Their parts go with them."""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.record import Measure
from fitbot.domain.sources import Caller
from fitbot.errors import InvalidInput
from fitbot.persistence import records
from fitbot.use_cases.ingest.shared.audit import Outcome, audited
from fitbot.use_cases.ingest.shared.owned_source import owned_source


class DeleteRecords:
    def __init__(self, conn: sqlite3.Connection, measure: Measure, limits: IngestLimits):
        self.conn = conn
        self.measure = measure
        self.limits = limits
        self.op = f"delete_{measure.name}"

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            source = owned_source(self.conn, caller, request.get("source"))
            ids = request.get("source_ids")
            if (not isinstance(ids, list) or not ids
                    or not all(isinstance(i, (str, int)) and not isinstance(i, bool) for i in ids)):
                raise InvalidInput("must be a non-empty list of ids", "source_ids")
            if len(ids) > self.limits.max_records_per_request:
                raise InvalidInput(f"at most {self.limits.max_records_per_request} ids "
                                   "per request", "source_ids")
            ids = [str(i) for i in ids]
            deleted = records.delete(self.conn, self.measure, source.name, ids)
            return Outcome({"source": source.name, "deleted": deleted},
                           measure=self.measure.name, source=source.name, count=deleted,
                           detail={"source_ids": ids})

        return audited(self.conn, caller, self.op, request, work)
