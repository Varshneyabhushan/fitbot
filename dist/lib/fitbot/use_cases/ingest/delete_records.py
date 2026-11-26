"""delete_<measure>: delete records of one measure from a source the caller owns, by their
``source_ids`` or by their fitbot ``ids``. Their parts go with them."""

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
            given = [k for k in ("source_ids", "ids") if k in request]
            if len(given) != 1:
                raise InvalidInput("give either source_ids or ids", "source_ids")
            name = given[0]
            values = request[name]
            allowed = (int,) if name == "ids" else (str, int)
            if (not isinstance(values, list) or not values
                    or not all(isinstance(v, allowed) and not isinstance(v, bool) for v in values)):
                raise InvalidInput("must be a non-empty list of ids", name)
            if len(values) > self.limits.max_records_per_request:
                raise InvalidInput(f"at most {self.limits.max_records_per_request} ids "
                                   "per request", name)
            if name == "source_ids":
                values = [str(v) for v in values]
            key = "source_id" if name == "source_ids" else "id"
            deleted = records.delete(self.conn, self.measure, source.name, key, values)
            # A deleted row leaves no trace of its own, so the log keeps which ones went.
            return Outcome({"source": source.name, "deleted": deleted},
                           measure=self.measure.name, source=source.name, count=deleted,
                           detail={name: values})

        return audited(self.conn, caller, self.op, request, work)
