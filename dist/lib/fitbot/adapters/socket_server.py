"""The ingest socket: newline-delimited JSON over a Unix socket.

    request:  {"op": "record_weight", "source": "chat", "records": [...]}
    reply:    {"ok": true, "result": {...}}
              {"ok": false, "error": {"code": "...", "message": "...", "field": "..."}}

The caller is whoever the OS says is on the other end of the socket, never what the
request claims. One use case runs at a time: they share one connection, and SQLite
allows one writer anyway.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import os
import pwd
import socket
import socketserver
import struct
import sys
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from fitbot.domain.sources import Caller
from fitbot.errors import FitbotError

_SD_LISTEN_FDS_START = 3  # fixed by systemd's socket-activation protocol


class IngestUseCase(Protocol):
    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]: ...


def peer_uid(sock: socket.socket) -> int:
    """The uid of the process at the other end of a Unix socket."""
    if hasattr(socket, "SO_PEERCRED"):  # Linux
        raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", raw)
        return uid
    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)  # macOS, BSD
    uid, gid = ctypes.c_uint32(), ctypes.c_uint32()
    if libc.getpeereid(sock.fileno(), ctypes.byref(uid), ctypes.byref(gid)) != 0:
        raise OSError(ctypes.get_errno(), "getpeereid failed")
    return uid.value


def user_name(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return f"uid{uid}"


class Dispatcher:
    """Maps one request line to one use case and its reply."""

    def __init__(self, use_cases: Mapping[str, IngestUseCase], max_request_bytes: int):
        self.use_cases = dict(use_cases)
        self.max_request_bytes = max_request_bytes
        self.lock = threading.Lock()

    def reply(self, caller: Caller, line: bytes) -> dict[str, Any]:
        try:
            request = json.loads(line)
        except ValueError:
            return _error("bad_json", "each line must be one JSON object")
        if not isinstance(request, dict):
            return _error("bad_json", "a request must be a JSON object")
        op = request.get("op")
        use_case = self.use_cases.get(op) if isinstance(op, str) else None
        if use_case is None:
            return _error("unknown_op", f"unknown op {op!r}", ops=sorted(self.use_cases))
        try:
            with self.lock:
                return {"ok": True, "result": use_case.execute(caller, request)}
        except FitbotError as exc:
            return {"ok": False, "error": exc.to_dict()}
        except Exception as exc:  # one bad request must not take the service down
            print(f"internal error in {op}: {exc!r}", file=sys.stderr, flush=True)
            return _error("internal", "internal error; see the service log")


def _error(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, **details}}


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, address: Any, dispatcher: Dispatcher,
                 identify: Callable[[socket.socket], int], bind_and_activate: bool = True):
        self.dispatcher = dispatcher
        self.identify = identify
        super().__init__(address, _Handler, bind_and_activate=bind_and_activate)


class _Handler(socketserver.StreamRequestHandler):
    server: _Server

    def handle(self) -> None:
        uid = self.server.identify(self.request)
        caller = Caller(uid=uid, user=user_name(uid))
        limit = self.server.dispatcher.max_request_bytes
        while True:
            line = self.rfile.readline(limit + 1)
            if not line:
                return
            if len(line) > limit:
                self._send(_error("too_large", f"a request is at most {limit} bytes"))
                return
            if line.strip():
                self._send(self.server.dispatcher.reply(caller, line))

    def _send(self, reply: dict[str, Any]) -> None:
        self.wfile.write(json.dumps(reply, separators=(",", ":")).encode() + b"\n")
        self.wfile.flush()


def serve(dispatcher: Dispatcher, socket_path: Path | None,
          identify: Callable[[socket.socket], int] = peer_uid) -> socketserver.BaseServer:
    """A server on the socket systemd passed in, or else on ``socket_path``."""
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and os.environ.get("LISTEN_FDS") == "1":
        server = _Server(None, dispatcher, identify, bind_and_activate=False)
        server.socket = socket.socket(fileno=_SD_LISTEN_FDS_START)
        return server
    if socket_path is None:
        raise ValueError("no socket was passed in and no socket path was given")
    if socket_path.exists():
        socket_path.unlink()
    server = _Server(str(socket_path), dispatcher, identify)
    os.chmod(socket_path, 0o660)
    return server
