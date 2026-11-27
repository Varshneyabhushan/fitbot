"""The client every writer uses to reach the ingest service.

    client = IngestClient()
    client.call("register_source", source="chat")
    client.call("record_weight", source="chat", records=[...])

A record with a source_id can be resent safely; one without is added again. A ``busy``
reply means nothing was written, so the client retries it a few times before giving up.
"""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path
from typing import Any

from fitbot import config

TIMEOUT_SECONDS = 60
BUSY_RETRIES = 3
BUSY_WAIT_SECONDS = 2.0


class IngestError(Exception):
    """The service refused or failed a request. ``code`` is stable; see describe."""

    def __init__(self, error: dict[str, Any]):
        super().__init__(f"{error.get('code')}: {error.get('message')}")
        self.code = error.get("code")
        self.error = error


class IngestClient:
    def __init__(self, socket_path: Path | None = None):
        self.socket_path = socket_path or config.paths().ingest_socket

    def request(self, request: dict[str, Any]) -> dict[str, Any]:
        """Send one request; return the full reply, ok or not. Retries ``busy``."""
        for attempt in range(BUSY_RETRIES + 1):
            reply = self._send(request)
            busy = not reply.get("ok") and (reply.get("error") or {}).get("code") == "busy"
            if not busy or attempt == BUSY_RETRIES:
                return reply
            time.sleep(BUSY_WAIT_SECONDS * (attempt + 1))
        return reply

    def _send(self, request: dict[str, Any]) -> dict[str, Any]:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(TIMEOUT_SECONDS)
            sock.connect(str(self.socket_path))
            sock.sendall(json.dumps(request, separators=(",", ":")).encode() + b"\n")
            with sock.makefile("rb") as stream:
                line = stream.readline()
        if not line:
            raise ConnectionError("the ingest service closed the connection without replying")
        return json.loads(line)

    def call(self, op: str, **fields: Any) -> dict[str, Any]:
        """Send one operation; return its result or raise IngestError."""
        reply = self.request({"op": op, **fields})
        if not reply.get("ok"):
            raise IngestError(reply.get("error") or {"code": "unknown"})
        return reply["result"]
