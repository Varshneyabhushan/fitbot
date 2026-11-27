"""fitbot-watch: facts for the agent's check-ins, from the health database, read-only.

    fitbot-watch morning            which night is newest, once its morning readings are in
    fitbot-watch workout            which exercise session is newest
    fitbot-watch nap                which nap is newest
    fitbot-watch sources HOURS      sources whose last sync failed or is older than HOURS

Each prints one JSON object with sorted keys, or nothing when there is nothing to say,
and the same output for the same facts: a Hermes cron monitor wakes the agent only when
the output changes, and hands it the new output. The output is facts only; what they
mean for the person is the agent's to judge, with the skills.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import sys
from typing import Any

from fitbot import config

READINGS = ("resting_heart_rate", "heart_rate_variability_rmssd", "oxygen_saturation",
            "respiratory_rate")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{config.paths().db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _identity(row: sqlite3.Row | None, what: str) -> dict[str, Any] | None:
    """Only which record it is: details change as a source rescores a record, and each
    change would wake the agent again. The agent reads the details itself."""
    if row is None:
        return None
    return {what: {"source": row["source"], "source_id": row["source_id"]}}


def morning(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The newest main sleep, once its morning readings are in: readings at its end
    from another record than the sleep itself (a WHOOP recovery, which comes after the
    sleep; a breathing rate that comes with the sleep does not count)."""
    night = conn.execute("SELECT source, source_id, end_time, original_kind FROM sleep_session"
                         " WHERE is_main_sleep = 1 ORDER BY end_time DESC LIMIT 1").fetchone()
    if night is None:
        return None
    for table in READINGS:
        hit = conn.execute(
            f"SELECT 1 FROM {table} WHERE source = ? AND time = ? AND original_kind IS NOT ?",
            (night["source"], night["end_time"], night["original_kind"])).fetchone()
        if hit is not None:
            return _identity(night, "night")
    return None


def nap(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return _identity(conn.execute("SELECT source, source_id FROM sleep_session"
                                  " WHERE is_main_sleep = 0 ORDER BY end_time DESC LIMIT 1")
                     .fetchone(), "nap")


def workout(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return _identity(conn.execute("SELECT source, source_id FROM exercise_session"
                                  " ORDER BY end_time DESC LIMIT 1").fetchone(), "workout")


def sources(conn: sqlite3.Connection, stale_hours: float,
            now: dt.datetime | None = None) -> dict[str, Any] | None:
    """Sources in trouble. The output names each one and its last good sync, so it
    changes when a source starts or stops being in trouble, not every hour."""
    now = now or dt.datetime.now(dt.timezone.utc)
    trouble = []
    for row in conn.execute("SELECT name, status, last_sync_at, details FROM sources ORDER BY name"):
        if row["status"] is None and row["last_sync_at"] is None:
            continue  # it has never reported a sync (the agent's own entries), so it cannot be stale
        last = row["last_sync_at"]
        age = None if last is None else (now - dt.datetime.fromisoformat(
            last.replace("Z", "+00:00"))).total_seconds() / 3600
        if row["status"] == "error":
            # Not the error's details: their text changes from run to run, and each
            # change would alert the person again. They are in the sources table.
            trouble.append({"source": row["name"], "problem": "last sync failed",
                            "last_good_sync": last})
        elif age is None or age > stale_hours:
            trouble.append({"source": row["name"], "problem": f"no sync for over {stale_hours:g} hours",
                            "last_good_sync": last})
    return {"sources_in_trouble": trouble} if trouble else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fitbot-watch", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("morning", "workout", "nap", "sources"))
    parser.add_argument("stale_hours", nargs="?", type=float, default=None)
    args = parser.parse_args(argv)
    conn = _connect()
    try:
        if args.what == "sources":
            if args.stale_hours is None:
                parser.error("sources needs HOURS")
            out = sources(conn, args.stale_hours)
        else:
            out = {"morning": morning, "workout": workout, "nap": nap}[args.what](conn)
    finally:
        conn.close()
    if out is not None:
        print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
