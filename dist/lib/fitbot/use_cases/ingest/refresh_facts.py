"""refresh_facts: bring every stored fact in line with its current definition.

The facts that follow from a record (an interval's duration, a sleep's total sleep time)
are stored with it so every reader gets the same value from plain SQL. The data service
runs this when it starts, so a release that changes a definition updates old records
too, and no trend mixes two definitions. Only records whose facts changed are written.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from typing import Any

from fitbot.domain.record import Measure, facts_of
from fitbot.domain.sources import Caller
from fitbot.persistence import records
from fitbot.use_cases.ingest.shared.audit import Outcome, audited


class RefreshFacts:
    op = "refresh_facts"

    def __init__(self, conn: sqlite3.Connection, measures: Iterable[Measure]):
        self.conn = conn
        self.measures = list(measures)

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            changed: dict[str, int] = {}
            for m in self.measures:
                for record_id, row, parts in records.stored(self.conn, m):
                    facts = facts_of(m, row, parts)
                    if any(row[name] != value for name, value in facts.items()):
                        records.set_columns(self.conn, m, record_id, facts)
                        changed[m.name] = changed.get(m.name, 0) + 1
            return Outcome({"changed": changed}, count=sum(changed.values()),
                           detail=changed or None)

        return audited(self.conn, caller, self.op, request, work)
