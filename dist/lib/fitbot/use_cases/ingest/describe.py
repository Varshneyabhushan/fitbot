"""describe: what the database holds, read from the database itself.

The agent learns the data from here and from the skills, never from fitbot's code: every
measure with its fields, units, valid ranges, parts, rules and facts; the sources; the
kinds of original records kept; and, for each text field, the values already in use, so
a writer reuses an existing name instead of a new spelling.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.record import IDENTIFIER_FIELDS, Measure
from fitbot.domain.sources import Caller
from fitbot.persistence import originals, records, sources


class Describe:
    op = "describe"

    def __init__(self, conn: sqlite3.Connection, measures: Iterable[Measure],
                 ops: Iterable[str], limits: IngestLimits):
        self.conn = conn
        self.measures = list(measures)
        self.ops = sorted(ops)
        self.limits = limits

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        out = []
        for m in self.measures:
            text_fields = [f.name for f in m.stored_fields
                           if f.kind == "text" and f.name not in IDENTIFIER_FIELDS]
            out.append({**m.describe(), "records": records.count(self.conn, m),
                        "text_values": {name: records.text_values(self.conn, m, name)
                                        for name in text_fields},
                        "extra_keys": records.extra_keys(self.conn, m)})
        return {
            "ops": self.ops,
            "measures": out,
            "originals": originals.kinds(self.conn),
            "sources": sources.list_all(self.conn),
            "limits": {"records_per_request": self.limits.max_records_per_request,
                       "request_bytes": self.limits.max_request_bytes,
                       "json_bytes": self.limits.max_json_bytes,
                       "json_depth": self.limits.max_json_depth},
            "you": {"uid": caller.uid, "user": caller.user},
        }
