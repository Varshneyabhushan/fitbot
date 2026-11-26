"""Looking up a source the caller is allowed to write."""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.persistence import sources
from fitbot.domain.sources import Caller, Source, UnknownSource, assert_can_write, check_source_name


def owned_source(conn: sqlite3.Connection, caller: Caller, name: Any) -> Source:
    source = sources.get(conn, check_source_name(name))
    if source is None:
        raise UnknownSource(f"source {name!r} is not registered: call register_source first",
                            "source")
    assert_can_write(source, caller)
    return source
