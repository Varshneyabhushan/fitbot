"""Bringing WHOOP's records into the health database, as docs/plan.md ("Syncing WHOOP")
sets out.

- ``Held`` reads what is already held from the health database, read-only: the
  originals are the only state, so there is no second copy to drift.
- ``Writer`` turns a fetched WHOOP record into ingest requests, and writes only what
  WHOOP changed. It writes the measures first and the original last: the original held
  is what marks a record as done, so a write that fails part-way is retried next run.
- ``Sync`` runs the webhook events, the hourly poll and the daily check.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fitbot.integrations.whoop import mapping
from fitbot.integrations.whoop.api import Api, NotFound

SOURCE = mapping.SOURCE
COLLECTIONS = {"sleep": "/v2/activity/sleep", "workout": "/v2/activity/workout",
               "cycle": "/v2/cycle", "recovery": "/v2/recovery"}


def utc(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


class Held:
    """What the health database already holds from WHOOP. Read-only."""

    def __init__(self, db: Path):
        self.db = db

    def _query(self, sql: str, *args: Any) -> list[tuple]:
        conn = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    def original(self, kind: str, source_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT body FROM source_records WHERE source = ? AND kind = ?"
                           " AND source_id = ?", SOURCE, kind, source_id)
        return json.loads(rows[0][0]) if rows else None

    def latest(self, kind: str, order_by: str) -> dict[str, Any] | None:
        rows = self._query(f"SELECT body FROM source_records WHERE source = ? AND kind = ?"
                           f" ORDER BY json_extract(body, '$.{order_by}') DESC LIMIT 1",
                           SOURCE, kind)
        return json.loads(rows[0][0]) if rows else None

    def latest_recovery_sleep_start(self) -> dt.datetime | None:
        """The start of the newest sleep that has its recovery held."""
        rows = self._query(
            "SELECT max(json_extract(s.body, '$.start')) FROM source_records r"
            " JOIN source_records s ON s.source = r.source AND s.kind = 'sleep'"
            " AND s.source_id = r.source_id WHERE r.source = ? AND r.kind = 'recovery'", SOURCE)
        return utc(rows[0][0]) if rows and rows[0][0] else None

    def open_cycles(self) -> list[str]:
        return [r[0] for r in self._query(
            "SELECT source_id FROM source_records WHERE source = ? AND kind = 'cycle'"
            " AND json_extract(body, '$.end') IS NULL", SOURCE)]

    def started_since(self, kind: str, since: dt.datetime) -> dict[str, dict[str, Any]]:
        """Held originals that started at or after ``since``, by id. A recovery starts
        with its sleep; one whose sleep is not held is included, to be checked."""
        if kind == "recovery":
            rows = self._query(
                "SELECT r.source_id, r.body, s.body FROM source_records r"
                " LEFT JOIN source_records s ON s.source = r.source AND s.kind = 'sleep'"
                " AND s.source_id = r.source_id WHERE r.source = ? AND r.kind = 'recovery'",
                SOURCE)
            return {sid: json.loads(body) for sid, body, sleep in rows
                    if sleep is None or utc(json.loads(sleep)["start"]) >= since}
        rows = self._query("SELECT source_id, body FROM source_records WHERE source = ?"
                           " AND kind = ?", SOURCE, kind)
        return {sid: json.loads(body) for sid, body in rows
                if utc(json.loads(body)["start"]) >= since}


class Writer:
    """Ingest requests for WHOOP records; nothing is written unless WHOOP changed it."""

    def __init__(self, call: Callable[..., dict[str, Any]], held: Held):
        self.call = call  # call(op, **fields): the ingest client's call
        self.held = held
        self.written: dict[str, int] = {}
        self.unchanged = 0
        self.left_out: list[str] = []

    def changed(self, kind: str, record: dict[str, Any]) -> bool:
        """WHOOP changed it if it differs from the original held (its ``updated_at``
        moves with every change, so this finds what comparing that would, and more)."""
        return self.held.original(kind, mapping.original_id(kind, record)) != record

    def measures(self, mapped: mapping.Mapped) -> None:
        for measure, records in mapped.records.items():
            if records:
                self.call(f"record_{measure}", source=SOURCE, records=records)
            else:
                self.call(f"delete_{measure}", source=SOURCE, source_ids=[mapped.source_id])
        self.left_out.extend(f"{mapped.kind} {mapped.source_id} {why}" for why in mapped.left_out)

    def write(self, kind: str, record: dict[str, Any], mapped: mapping.Mapped) -> None:
        self.measures(mapped)
        self.call("record_originals", source=SOURCE, originals=[
            {"kind": kind, "source_id": mapped.source_id, "body": record}])
        self.written[kind] = self.written.get(kind, 0) + 1

    def put(self, kind: str, record: dict[str, Any],
            its_sleep: dict[str, Any] | None = None) -> bool:
        """Write one WHOOP record if WHOOP changed it. Returns whether it was written."""
        if not self.changed(kind, record):
            self.unchanged += 1
            return False
        if kind == "sleep":
            mapped = mapping.sleep(record)
        elif kind == "recovery":
            mapped = mapping.recovery(record, its_sleep)
        elif kind == "cycle":
            mapped = mapping.cycle(record)
        else:
            mapped = mapping.workout(record)
        self.write(kind, record, mapped)
        if kind == "sleep":
            # A recovery's readings are timed at its sleep's end, so they move with it.
            held = self.held.original("recovery", mapped.source_id)
            if held is not None:
                self.measures(mapping.recovery(held, record))
        return True

    def remove(self, kind: str, source_id: str) -> None:
        """WHOOP deleted an original: delete it and what was made from it. A sleep's
        recovery (same id) goes with it, as WHOOP deletes it with the sleep."""
        for measure in mapping.PRODUCES[kind]:
            self.call(f"delete_{measure}", source=SOURCE, source_ids=[source_id])
        self.call("delete_originals", source=SOURCE, kind=kind, source_ids=[source_id])
        self.written[f"{kind} deleted"] = self.written.get(f"{kind} deleted", 0) + 1
        if kind == "sleep" and self.held.original("recovery", source_id) is not None:
            self.remove("recovery", source_id)

    def body(self, record: dict[str, Any], fetched_at: str, offset: str | None) -> bool:
        """The body measurement. Weight and height are each written only when their own
        value changed, so polling never invents a weigh-in; the original is kept
        whenever anything in it changed."""
        latest = self.held.latest("body_measurement", "fetched_at") or {}
        if latest and all(latest.get(k) == v for k, v in record.items()):
            self.unchanged += 1
            return False
        stamped = {**record, "fetched_at": fetched_at}
        mapped = mapping.body_measurement(stamped, offset)
        for measure, key in (("weight", "weight_kilogram"), ("height", "height_meter")):
            if latest and latest.get(key) == record.get(key):
                del mapped.records[measure]  # unchanged: neither written nor deleted
        self.write("body_measurement", stamped, mapped)
        return True


class Sync:
    """One run of the sync: webhook events, the hourly poll and, when due, the daily
    check over the last ``window``."""

    def __init__(self, api: Api, writer: Writer, held: Held, window: dt.timedelta):
        self.api, self.writer, self.held, self.window = api, writer, held, window

    # -- by id -------------------------------------------------------------------------
    def sleep_by_id(self, sleep_id: str) -> None:
        """A sleep, then its cycle and the cycle's recovery."""
        try:
            sleep = self.api.get(f"/v2/activity/sleep/{sleep_id}")
        except NotFound:
            return self.writer.remove("sleep", sleep_id)
        self.writer.put("sleep", sleep)
        self.cycle_by_id(str(sleep["cycle_id"]), sleep)

    def cycle_by_id(self, cycle_id: str, its_sleep: dict[str, Any] | None = None) -> None:
        try:
            self.writer.put("cycle", self.api.get(f"/v2/cycle/{cycle_id}"))
        except NotFound:
            return self.writer.remove("cycle", cycle_id)
        try:
            recovery = self.api.get(f"/v2/cycle/{cycle_id}/recovery")
        except NotFound:
            return
        self.put_recovery(recovery, its_sleep)

    def put_recovery(self, recovery: dict[str, Any], its_sleep: dict[str, Any] | None) -> None:
        sleep_id = str(recovery["sleep_id"])
        if its_sleep is None or str(its_sleep.get("id")) != sleep_id:
            its_sleep = self.held.original("sleep", sleep_id)
        if its_sleep is None:
            its_sleep = self.api.get(f"/v2/activity/sleep/{sleep_id}")
            self.writer.put("sleep", its_sleep)
        self.writer.put("recovery", recovery, its_sleep)

    def event(self, event: dict[str, Any]) -> None:
        """One webhook event: fetch only what changed, or delete what WHOOP deleted."""
        kind, _, action = str(event.get("type", "")).partition(".")
        rid = str(event.get("id"))
        if kind not in ("sleep", "workout", "recovery"):
            return
        if action == "deleted":
            return self.writer.remove(kind, rid)
        if kind in ("sleep", "recovery"):  # a recovery's id is its sleep's
            return self.sleep_by_id(rid)
        try:
            self.writer.put("workout", self.api.get(f"/v2/activity/workout/{rid}"))
        except NotFound:
            self.writer.remove("workout", rid)

    # -- polling -----------------------------------------------------------------------
    def poll_new(self) -> None:
        """Records from the newest one held on (that one included, so a run cut short is
        picked up again), and the open cycles. Recoveries come from their own list, from
        the newest held recovery's sleep on, 25 to a request."""
        sleeps: dict[str, dict[str, Any]] = {}
        for kind in ("sleep", "workout", "cycle"):
            newest = self.held.latest(kind, "start")
            start = None if newest is None else utc(newest["start"])
            for record in sorted(self.api.collection(COLLECTIONS[kind], start),
                                 key=lambda r: r["start"]):
                self.writer.put(kind, record)
                if kind == "sleep":
                    sleeps[str(record["id"])] = record
        for recovery in self.api.collection(COLLECTIONS["recovery"],
                                            self.held.latest_recovery_sleep_start()):
            self.put_recovery(recovery, sleeps.get(str(recovery["sleep_id"])))
        for cycle_id in self.held.open_cycles():
            self.cycle_by_id(cycle_id)

    def check_window(self, now: dt.datetime) -> None:
        """The last ``window`` again: changes whose webhook was missed, and deletions."""
        since = now - self.window
        fetched: dict[str, dict[str, dict[str, Any]]] = {}
        for kind in ("sleep", "workout", "cycle", "recovery"):
            records = self.api.collection(COLLECTIONS[kind], since)
            fetched[kind] = {mapping.original_id(kind, r): r for r in records}
        for kind in ("sleep", "workout", "cycle"):
            for record in sorted(fetched[kind].values(), key=lambda r: r["start"]):
                self.writer.put(kind, record)
        for recovery in fetched["recovery"].values():
            self.put_recovery(recovery, fetched["sleep"].get(str(recovery["sleep_id"])))
        for kind in ("recovery", "sleep", "workout", "cycle"):
            # Only records that started inside the window can be missing, and one is
            # deleted only once WHOOP answers that it has no such record.
            for gone, body in self.held.started_since(kind, since).items():
                if gone not in fetched[kind] and self.deleted_at_whoop(kind, gone, body):
                    self.writer.remove(kind, gone)

    def deleted_at_whoop(self, kind: str, source_id: str, body: dict[str, Any]) -> bool:
        path = {"sleep": f"/v2/activity/sleep/{source_id}",
                "workout": f"/v2/activity/workout/{source_id}",
                "cycle": f"/v2/cycle/{source_id}",
                "recovery": f"/v2/cycle/{body.get('cycle_id')}/recovery"}[kind]
        try:
            found = self.api.get(path)
        except NotFound:
            return True
        # A cycle's recovery that now belongs to another sleep means this one is gone.
        return kind == "recovery" and str(found.get("sleep_id")) != source_id

    def body(self, now: dt.datetime, offset: str | None) -> None:
        record = self.api.get("/v2/user/measurement/body")
        self.writer.body(record, now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                         offset)


def take_queue(queue: Path, waiting: Path) -> None:
    """Move every queued webhook event aside before anything else, so the queue (whose
    being non-empty starts the sync) is empty even if this run then fails."""
    waiting.mkdir(exist_ok=True)
    for path in queue.glob("*.json"):
        path.replace(waiting / path.name)


def drain(waiting: Path, handle: Callable[[dict[str, Any]], None]) -> tuple[int, list[str]]:
    """Handle each waiting event, oldest first. A handled event is removed; one that
    fails stays for the next run (the daily check covers it in any case)."""
    done, errors = 0, []
    for path in sorted(waiting.glob("*.json")):
        try:
            handle(json.loads(path.read_text()))
        except Exception as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        path.unlink()
        done += 1
    return done, errors


def oldest_waiting(waiting: Path) -> float | None:
    """When the oldest event still waiting was queued (seconds since the epoch)."""
    times = [p.stat().st_mtime for p in waiting.glob("*.json")]
    return min(times) if times else None


def newest_offset(held: Held) -> str | None:
    latest = held.latest("sleep", "start")
    return None if latest is None else latest.get("timezone_offset")
