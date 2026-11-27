"""health-ingest: write to fitbot's health database from the command line.

    health-ingest describe
    echo '{"op": "record_weight", "source": "chat", "records": [...]}' | health-ingest
    health-ingest < requests.jsonl        # one request per line

Prints one JSON reply per request. Exits 1 if any request failed, 2 if the service could
not be reached. It runs in the caller's process, so it reaches the use cases through the
ingest client; the service knows the caller from the OS.
"""

from __future__ import annotations

import argparse
import json
import sys

from fitbot.integrations.ingest import IngestClient

EPILOG = """\
Operations (`health-ingest describe` lists them all, with every measure's fields, units,
valid ranges and facts, the sources, the names in use and the limits):
  register_source    claim a source name:  {"op":"register_source","source":"chat"}
  record_<measure>   write records:        {"op":"record_weight","source":"chat","records":[...]}
  delete_<measure>   delete records by source_ids or by ids
  record_originals   keep a source's original records verbatim
  delete_originals   delete original records of one kind by the source's ids
  report_sync        say how the last sync went: {"op":"report_sync","source":"...","status":"ok"}
  describe           what the database holds

A record with a source_id is replaced when sent again; one without is added again.
Reads do not go through this tool: query the database with sqlite3 -readonly.
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="health-ingest", description="Write to fitbot's health database.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("op", nargs="?", help="an operation that takes no fields, e.g. "
                        "describe; otherwise requests are read as JSON lines on stdin")
    args = parser.parse_args(argv)
    client = IngestClient()
    if args.op:
        requests = [{"op": args.op}]
    else:
        lines = [line for line in sys.stdin.read().splitlines() if line.strip()]
        try:
            requests = [json.loads(line) for line in lines]
        except ValueError as exc:
            print(f"health-ingest: stdin is not JSON lines: {exc}", file=sys.stderr)
            return 1
        if not requests:
            parser.print_help(sys.stderr)
            return 1
    failed = False
    for request in requests:
        try:
            reply = client.request(request)
        except OSError as exc:
            print(f"health-ingest: cannot reach the ingest service at {client.socket_path}: "
                  f"{exc}", file=sys.stderr)
            return 2
        failed = failed or not reply.get("ok")
        print(json.dumps(reply, indent=2 if args.op else None))
    return 1 if failed else 0
