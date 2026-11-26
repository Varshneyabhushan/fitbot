"""The data service's composition root: its use cases over one writer connection.

The process that serves them (the ingest socket) is wired in main(), in the next part.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.config import IngestLimits
from fitbot.domain.measures import MEASURES
from fitbot.use_cases.ingest.adopt_source import AdoptSource
from fitbot.use_cases.ingest.delete_originals import DeleteOriginals
from fitbot.use_cases.ingest.delete_records import DeleteRecords
from fitbot.use_cases.ingest.describe import Describe
from fitbot.use_cases.ingest.record_measure import RecordMeasure
from fitbot.use_cases.ingest.record_originals import RecordOriginals
from fitbot.use_cases.ingest.refresh_facts import RefreshFacts
from fitbot.use_cases.ingest.register_source import RegisterSource
from fitbot.use_cases.ingest.report_sync import ReportSync


def build_refresh_facts(conn: sqlite3.Connection) -> RefreshFacts:
    """Run once at start, as the service itself; not an operation callers invoke."""
    return RefreshFacts(conn, MEASURES.values())


def build_use_cases(conn: sqlite3.Connection, limits: IngestLimits) -> dict[str, Any]:
    """Every operation callers can invoke, by name."""
    use_cases: dict[str, Any] = {}
    for use_case in (RegisterSource(conn), RecordOriginals(conn, limits),
                     DeleteOriginals(conn, limits), ReportSync(conn, limits),
                     AdoptSource(conn)):
        use_cases[use_case.op] = use_case
    for measure in MEASURES.values():
        for use_case in (RecordMeasure(conn, measure, limits),
                         DeleteRecords(conn, measure, limits)):
            use_cases[use_case.op] = use_case
    describe = Describe(conn, MEASURES.values(), [*use_cases, "describe"], limits)
    use_cases[describe.op] = describe
    return use_cases
