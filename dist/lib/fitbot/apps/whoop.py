"""fitbot-whoop: the WHOOP integration's processes, run as its own OS user.

    fitbot-whoop sign-in            print a sign-in link (works once, for ten minutes)
    fitbot-whoop finish URL         finish signing in with the address WHOOP sent you to
    fitbot-whoop sync               one run: webhook queue, new records, the daily check
    fitbot-whoop webhook            serve WHOOP's webhook
    fitbot-whoop import OLD.db      bring across a pre-fitbot database's WHOOP history

Writes go through the ingest service as the source ``whoop``; reads of what is already
held use the health database, read-only.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import sqlite3
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fitbot import config
from fitbot.adapters import whoop_webhook
from fitbot.integrations.ingest import IngestClient
from fitbot.integrations.whoop.api import Api, Auth
from fitbot.integrations.whoop.sync import (Held, Sync, Writer, drain, newest_offset,
                                            oldest_waiting, take_queue)


@contextlib.contextmanager
def one_at_a_time(directory: Path) -> Iterator[None]:
    """Every command that may refresh WHOOP's tokens holds this lock. WHOOP rotates the
    refresh token on each refresh, so two processes refreshing at once break each other."""
    with open(directory / "whoop.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _settings() -> config.WhoopSettings:
    return config.whoop_settings(config.read_settings(config.paths().whoop_settings))


def _report(client: IngestClient, status: str, details: Any) -> None:
    try:
        client.call("report_sync", source="whoop", status=status, details=details)
    except Exception as exc:  # reporting never hides what happened
        print(f"could not report the sync: {exc}", file=sys.stderr)


def run_sync(now: dt.datetime | None = None) -> dict[str, Any]:
    paths, settings = config.paths(), _settings()
    now = now or dt.datetime.now(dt.timezone.utc)
    client, held = IngestClient(), Held(paths.db)
    api = Api(Auth(paths.whoop_dir).access_token)
    writer = Writer(client.call, held)
    sync = Sync(api, writer, held, dt.timedelta(hours=settings.window_hours))
    state_path = paths.whoop_dir / "sync_state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    queue, waiting = paths.whoop_dir / "queue", paths.whoop_dir / "waiting"
    take_queue(queue, waiting)
    try:
        events, errors = drain(waiting, sync.event)
        sync.poll_new()
        last = state.get("last_check")
        due = (not settings.webhook or last is None
               or now - dt.datetime.fromisoformat(last) >= dt.timedelta(hours=settings.check_every_hours))
        if due:
            sync.check_window(now)
            sync.body(now, newest_offset(held))
            state["last_check"] = now.isoformat()
            state_path.write_text(json.dumps(state))
        details = {"written": writer.written, "unchanged": writer.unchanged,
                   "events": events, "checked_window": due, "requests": api.requests,
                   "left_out": writer.left_out[:20], "events_waiting": errors[:20]}
    except Exception as exc:
        _report(client, "error", {"error": str(exc)[:500], "written": writer.written})
        raise
    oldest = oldest_waiting(waiting)
    if oldest is not None and time.time() - oldest > settings.window_hours * 3600:
        # The daily check no longer covers these events: say so, so it is seen.
        details["error"] = "webhook events have been failing for longer than the window"
        _report(client, "error", details)
    else:
        _report(client, "ok", details)
    return details


def run_import(old_db: Path) -> dict[str, Any]:
    """Every WHOOP record a pre-fitbot database kept verbatim (its ``raw_json``), through
    the same writer as the sync. The old database is opened read-only."""
    paths = config.paths()
    client, held = IngestClient(), Held(paths.db)
    writer = Writer(client.call, held)
    client.call("register_source", source="whoop")
    old = sqlite3.connect(f"file:{old_db}?mode=ro", uri=True)
    try:
        def raw(table: str) -> list[dict[str, Any]]:
            return [json.loads(r[0]) for r in old.execute(f"SELECT raw_json FROM {table} ORDER BY rowid")]
        sleeps = {str(s["id"]): s for s in raw("whoop_sleeps")}
        missing_sleep = 0
        for record in sorted(sleeps.values(), key=lambda r: r["start"]):
            writer.put("sleep", record)
        for kind, table in (("cycle", "whoop_cycles"), ("workout", "whoop_workouts")):
            for record in raw(table):
                writer.put(kind, record)
        for record in raw("whoop_recoveries"):
            its_sleep = sleeps.get(str(record.get("sleep_id")))
            if its_sleep is None:
                missing_sleep += 1
                continue
            writer.put("recovery", record, its_sleep)
        body = old.execute("SELECT raw_json, synced_at FROM whoop_body_measurement LIMIT 1").fetchone()
        if body is not None:
            writer.body(json.loads(body[0]), body[1], newest_offset(held))
    finally:
        old.close()
    details = {"imported": writer.written, "unchanged": writer.unchanged,
               "recoveries without their sleep": missing_sleep,
               "left_out": writer.left_out[:50], "left_out_count": len(writer.left_out)}
    _report(client, "ok", {"import": details})
    return details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fitbot-whoop", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sign-in")
    finish = sub.add_parser("finish")
    finish.add_argument("url")
    finish.add_argument("--allow-new-account", action="store_true",
                        help="link a different WHOOP account (admin only)")
    sub.add_parser("sync")
    sub.add_parser("webhook")
    imp = sub.add_parser("import")
    imp.add_argument("old_db", type=Path)
    args = parser.parse_args(argv)
    paths = config.paths()
    if args.cmd in ("sign-in", "finish", "sync", "import"):
        with one_at_a_time(paths.whoop_dir):
            if args.cmd == "sign-in":
                print(Auth(paths.whoop_dir).sign_in_url())
            elif args.cmd == "finish":
                user = Auth(paths.whoop_dir).finish(args.url, args.allow_new_account)
                print(f"WHOOP connected (account {user}).")
            elif args.cmd == "sync":
                print(json.dumps(run_sync()))
            else:
                print(json.dumps(run_import(args.old_db), indent=2))
    elif args.cmd == "webhook":
        settings = _settings()
        receiver = whoop_webhook.Receiver(whoop_webhook.secret_from(paths.whoop_dir / "whoop.env"),
                                          paths.whoop_dir / "queue", paths.whoop_dir / "seen")
        server = whoop_webhook.serve(receiver, settings.listen_host, settings.listen_port,
                                     settings.webhook_path)
        print(f"WHOOP webhook listening on {settings.listen_host}:{settings.listen_port}"
              f"{settings.webhook_path}", flush=True)
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
