"""WHOOP's webhook receiver: checks each event, queues it, replies at once.

WHOOP wants a 2xx within about a second, so the receiver only checks the signature
(base64 HMAC-SHA256 of the timestamp header and the raw body, keyed by the client
secret), drops repeats by ``trace_id`` and writes the event to the queue directory. A
systemd path unit starts the sync when the queue is not empty. Repeats are remembered on
disk for two hours (WHOOP retries for about one), so a restart does not forget them.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 64 * 1024
REPEAT_SECONDS = 2 * 3600


def signature(secret: bytes, timestamp: str, body: bytes) -> str:
    return base64.b64encode(hmac.new(secret, timestamp.encode() + body, hashlib.sha256)
                            .digest()).decode()


class Receiver:
    """What to do with one delivery; separate from HTTP so it can be tested."""

    def __init__(self, secret: bytes, queue: Path, seen: Path):
        self.secret, self.queue, self.seen = secret, queue, seen
        # Events are written here first and moved into the queue whole, so the sync
        # (started when the queue is not empty) never reads half an event.
        self.incoming = queue.parent / "incoming"
        for d in (queue, seen, self.incoming):
            d.mkdir(parents=True, exist_ok=True)

    def receive(self, timestamp: str, sig: str, body: bytes) -> int:
        """The HTTP status to reply with."""
        if not timestamp or not hmac.compare_digest(signature(self.secret, timestamp, body), sig):
            return 401
        try:
            event = json.loads(body)
        except ValueError:
            return 400
        if not isinstance(event, dict):
            return 400
        now = time.time()
        for old in self.seen.iterdir():
            if now - old.stat().st_mtime > REPEAT_SECONDS:
                old.unlink(missing_ok=True)
        # A repeat is the same trace_id; an event without one is keyed by its content.
        key = event.get("trace_id") or body.decode(errors="replace")
        trace = hashlib.sha256(str(key).encode()).hexdigest()[:32]
        marker = self.seen / trace
        if marker.exists():
            return 204
        name = f"{time.time_ns()}-{trace}.json"
        tmp = self.incoming / name
        tmp.write_text(json.dumps({"type": event.get("type"), "id": event.get("id"),
                                   "trace_id": event.get("trace_id")}))
        tmp.replace(self.queue / name)  # appears whole, or not at all
        marker.touch()
        return 204


def serve(receiver: Receiver, host: str, port: int, path: str) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            if self.path != path:
                return self._reply(404)
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                return self._reply(400)
            body = self.rfile.read(length)
            self._reply(receiver.receive(self.headers.get("X-WHOOP-Signature-Timestamp", ""),
                                         self.headers.get("X-WHOOP-Signature", ""), body))

        def do_GET(self) -> None:
            self._reply(404)

        def _reply(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args) -> None:  # keep request lines out of the journal
            pass

    return ThreadingHTTPServer((host, port), Handler)


def secret_from(env_path: Path) -> bytes:
    for line in env_path.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "WHOOP_CLIENT_SECRET":
            return value.strip().encode()
    raise SystemExit(f"WHOOP_CLIENT_SECRET is not in {env_path}")


