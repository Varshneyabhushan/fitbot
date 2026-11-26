"""record_<measure>: write records of one measure for a source the caller owns.

One class serves every measure, since the rules are the same for each; the composition
root makes one instance per measure, so each has its own operation (record_steps,
record_sleep_session, ...).

A record with a ``source_id`` replaces the one with the same id, with its parts, so a
source can resend or re-sync safely. A record without one is inserted; a retry would add
it again. Each record's fitbot ``id`` is returned in order, so the caller can delete it
later. One invalid record rejects the whole request, so a batch is never half written.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.record import Measure, check_record
from fitbot.domain.sources import Caller
from fitbot.errors import InvalidInput
from fitbot.persistence import records
from fitbot.use_cases.ingest.shared.audit import Outcome, audited
from fitbot.use_cases.ingest.shared.owned_source import owned_source
from fitbot.utils.values import now


class RecordMeasure:
    def __init__(self, conn: sqlite3.Connection, measure: Measure, limits: IngestLimits):
        self.conn = conn
        self.measure = measure
        self.limits = limits
        self.op = f"record_{measure.name}"

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            source = owned_source(self.conn, caller, request.get("source"))
            incoming = request.get("records")
            if not isinstance(incoming, list) or not incoming:
                raise InvalidInput("must be a non-empty list", "records")
            if len(incoming) > self.limits.max_records_per_request:
                raise InvalidInput(f"at most {self.limits.max_records_per_request} records "
                                   "per request", "records")
            checked = []
            for index, record in enumerate(incoming):
                try:
                    one = check_record(self.measure, record, self.limits.max_json_bytes,
                                       self.limits.max_json_depth)
                except InvalidInput as exc:
                    raise InvalidInput(f"record {index}: {exc.message}", exc.field,
                                       record=index) from exc
                checked.append(one)
            written_at = now()
            written = [records.upsert(self.conn, self.measure, source.name, one, caller.user,
                                      written_at) for one in checked]
            new = sum(1 for _, is_new in written if is_new)
            result = {"source": source.name, "inserted": new, "updated": len(checked) - new,
                      "ids": [record_id for record_id, _ in written]}
            return Outcome(result, measure=self.measure.name, source=source.name,
                           count=len(checked), detail={"inserted": new})

        return audited(self.conn, caller, self.op, request, work)
