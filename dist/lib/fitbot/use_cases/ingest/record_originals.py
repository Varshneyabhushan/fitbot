"""record_originals: keep a source's original records verbatim.

Each original has the source's own ``kind`` (e.g. a WHOOP "recovery") and id, and its
body as the source sent it. Sending one again replaces it. Measures made from an original
name it with ``original_kind`` and ``original_id``.
"""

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
from fitbot.utils.values import now


class RecordOriginals:
    op = "record_originals"

    def __init__(self, conn: sqlite3.Connection, limits: IngestLimits):
        self.conn = conn
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            source = owned_source(self.conn, caller, request.get("source"))
            incoming = request.get("originals")
            if not isinstance(incoming, list) or not incoming:
                raise InvalidInput("must be a non-empty list", "originals")
            if len(incoming) > self.limits.max_records_per_request:
                raise InvalidInput(f"at most {self.limits.max_records_per_request} originals "
                                   "per request", "originals")
            rows = []
            for index, item in enumerate(incoming):
                where = f"originals[{index}]."
                if not isinstance(item, dict) or set(item) != {"kind", "source_id", "body"}:
                    raise InvalidInput("must be an object with kind, source_id and body",
                                       f"originals[{index}]")
                kind = V.check_text(item["kind"], f"{where}kind")
                sid = item["source_id"]
                if isinstance(sid, bool) or not isinstance(sid, (str, int)) or str(sid).strip() == "":
                    raise InvalidInput("must be the source's id for it", f"{where}source_id")
                body = V.check_json_object(item["body"], f"{where}body",
                                           self.limits.max_json_bytes, self.limits.max_json_depth)
                rows.append((kind, str(sid), body))
            written_at = now()
            new = sum(originals.upsert(self.conn, source.name, kind, sid, body, caller.user,
                                       written_at) for kind, sid, body in rows)
            return Outcome({"source": source.name, "inserted": new, "updated": len(rows) - new},
                           source=source.name, count=len(rows), detail={"inserted": new})

        return audited(self.conn, caller, self.op, request, work)
