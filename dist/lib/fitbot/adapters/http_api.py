"""fitbot-web's HTTP side: the strength-training REST API under /api, and the app's pages.

Each route names one data-service operation or one shared read, as fitbot-mcp's tools
do: writes go through the ingest socket (so the service checks the caller from the OS
and logs the write), reads run the shared read-only queries. The composition root
(apps/web.py) gives this adapter both, as functions.

    success   200, the operation's or read's result as JSON
    error     its status, {"error": {"code": ..., "message": ..., "field": ...}}

There are no accounts: the server listens on localhost and the host puts it behind
HTTPS on a private network. What it does guard against is another site open in the same
browser: a POST or PATCH must be JSON (which a form cannot send, and which another
site's script cannot send without the browser asking first, and this server never says
yes), and no write may come from another site, same-site ones included.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fitbot.errors import FitbotError
from fitbot.integrations.ingest import IngestError

MAX_BODY = 1 << 20

SendOp = Callable[[str, dict[str, Any]], dict[str, Any]]
RunQuery = Callable[[str, dict[str, Any]], dict[str, Any]]

# Each error code a caller may get, as an HTTP status; anything else is the server's fault.
STATUS = {"invalid": 400, "bad_json": 400, "forbidden": 403, "not_owner": 403,
          "not_found": 404, "unknown_source": 404, "in_use": 409, "source_taken": 409,
          "too_large": 413, "busy": 503, "unavailable": 503}


@dataclass(frozen=True)
class Route:
    method: str
    path: str           # e.g. /api/sessions/{id}/sets
    name: str           # the operation or read it runs
    read: bool = False
    path_arg: str = "id"  # the argument the {id} in the path fills
    query: dict[str, type] = field(default_factory=dict)  # a read's query parameters

    @property
    def pattern(self) -> re.Pattern[str]:
        return re.compile("^" + self.path.replace("{id}", r"([1-9][0-9]{0,17})") + "$")


def _read(method_path: str, name: str, **query: type) -> Route:
    method, path = method_path.split(" ")
    return Route(method, path, name, read=True, query=query)


def _write(method_path: str, name: str, path_arg: str = "id") -> Route:
    method, path = method_path.split(" ")
    return Route(method, path, name, path_arg=path_arg)


ROUTES = (
    _read("GET /api/programs", "list_programs"),
    _write("POST /api/programs", "create_program"),
    _read("GET /api/programs/{id}", "get_program"),
    _write("PATCH /api/programs/{id}", "update_program"),
    _write("DELETE /api/programs/{id}", "delete_program"),
    _write("POST /api/workouts", "create_workout"),
    _read("GET /api/workouts/{id}", "get_workout"),
    _write("PATCH /api/workouts/{id}", "update_workout"),
    _write("DELETE /api/workouts/{id}", "delete_workout"),
    _read("GET /api/exercises", "list_exercises"),
    _write("POST /api/exercises", "create_exercise"),
    _write("PATCH /api/exercises/{id}", "update_exercise"),
    _write("DELETE /api/exercises/{id}", "delete_exercise"),
    _read("GET /api/history", "exercise_history", exercise=str, sessions=int),
    _read("GET /api/sessions", "list_sessions", since=str, until=str, limit=int),
    _write("POST /api/sessions", "start_session"),
    _write("POST /api/sessions/logged", "log_session"),
    _read("GET /api/sessions/{id}", "get_session"),
    _write("PATCH /api/sessions/{id}", "update_session"),
    _write("DELETE /api/sessions/{id}", "delete_session"),
    _write("POST /api/sessions/{id}/sets", "log_set", path_arg="session_id"),
    _write("PATCH /api/sets/{id}", "update_set"),
    _write("DELETE /api/sets/{id}", "delete_set"),
)

# The app's files, by extension; anything else is not served.
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml",
                 ".png": "image/png", ".webmanifest": "application/manifest+json"}


class HttpError(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.status = status
        self.body: dict[str, Any] = {"code": code, "message": message}
        if field is not None:
            self.body["field"] = field


class Api:
    """What to answer to one request; separate from HTTP so it can be tested."""

    def __init__(self, send_op: SendOp, run_query: RunQuery, pages: Path):
        self.send_op = send_op
        self.run_query = run_query
        self.pages = pages.resolve()

    def route(self, method: str, path: str) -> tuple[Route, int | None]:
        allowed = []
        for r in ROUTES:
            found = r.pattern.match(path)
            if found:
                if r.method == method:
                    return r, int(found.group(1)) if found.groups() else None
                allowed.append(r.method)
        if allowed:
            raise HttpError(405, "method_not_allowed", f"{path} takes {', '.join(allowed)}")
        raise HttpError(404, "no_route", f"no route {path}")

    def call(self, method: str, target: str, body: bytes = b"",
             headers: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
        """The status and JSON body for an /api request."""
        headers = {k.lower(): v for k, v in (headers or {}).items()}
        url = urlsplit(target)
        try:
            route, rid = self.route(method, url.path)
            if route.read:
                arguments = self._query(route, url.query)
            else:
                arguments = self._body(method, headers, body)
            if rid is not None:
                arguments[route.path_arg] = rid
            return 200, self._run(route, arguments)
        except HttpError as exc:
            return exc.status, {"error": exc.body}

    def _query(self, route: Route, query: str) -> dict[str, Any]:
        arguments: dict[str, Any] = {}
        for key, values in parse_qs(query, keep_blank_values=True).items():
            kind = route.query.get(key)
            if kind is None:
                raise HttpError(400, "invalid", f"unknown parameter {key!r}", key)
            if len(values) != 1:
                raise HttpError(400, "invalid", f"{key} given more than once", key)
            try:
                arguments[key] = kind(values[0])
            except ValueError:
                raise HttpError(400, "invalid", f"{key} must be a whole number", key) from None
        return arguments

    def _body(self, method: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            raise HttpError(403, "forbidden", "a write cannot come from another site")
        if method != "DELETE" and \
                headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise HttpError(415, "invalid", "a write's body must be application/json")
        if not body:
            return {}
        try:
            value = json.loads(body)
        except ValueError:
            raise HttpError(400, "bad_json", "the body is not JSON") from None
        if not isinstance(value, dict):
            raise HttpError(400, "invalid", "the body must be a JSON object")
        return value

    def _run(self, route: Route, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            if route.read:
                return self.run_query(route.name, arguments)
            return self.send_op(route.name, arguments)
        except IngestError as exc:
            raise _refused(exc.error) from None
        except FitbotError as exc:  # a read that found nothing, among others
            raise _refused(exc.to_dict()) from None
        except OSError as exc:
            raise HttpError(503, "unavailable",
                            f"the data service could not be reached: {exc}") from None
        except (TypeError, ValueError) as exc:  # a read given an argument it cannot take
            raise HttpError(400, "invalid", f"{type(exc).__name__}: {exc}") from None

    def page(self, path: str) -> tuple[Path, str] | None:
        """The app's file at this path, with its content type, if there is one."""
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        try:
            file = (self.pages / name).resolve()
            if not file.is_relative_to(self.pages) or not file.is_file():
                return None
        except (OSError, ValueError):  # e.g. a NUL in the path
            return None
        kind = CONTENT_TYPES.get(file.suffix)
        return None if kind is None else (file, kind)


def _refused(error: dict[str, Any]) -> HttpError:
    code = str(error.get("code") or "error")
    out = HttpError(STATUS.get(code, 500), code, str(error.get("message") or code),
                    error.get("field"))
    out.body.update({k: v for k, v in error.items() if k not in out.body})
    return out


def serve(api: Api, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "fitbot-web"
        sys_version = ""

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/api" or path.startswith("/api/"):
                return self._api(b"")
            found = api.page(path)
            if found is None:
                return self._json(404, {"error": {"code": "no_route",
                                                  "message": f"no page {path}"}})
            file, kind = found
            data = file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            # Always checked with the server, so an upgrade reaches the phone; the
            # service worker keeps a copy for when there is no signal.
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if file.name == "sw.js":
                self.send_header("Service-Worker-Allowed", "/")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            self._write()

        def do_PATCH(self) -> None:
            self._write()

        def do_DELETE(self) -> None:
            self._write()

        def _write(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                return self._json(413, {"error": {"code": "too_large",
                                                  "message": "the body is too large"}})
            self._api(self.rfile.read(length) if length else b"")

        def _api(self, body: bytes) -> None:
            try:
                status, value = api.call(self.command, self.path, body, dict(self.headers))
            except Exception as exc:  # one bad request must not take the server down
                print(f"fitbot-web: {self.command} {self.path}: {exc!r}", file=sys.stderr)
                status, value = 500, {"error": {"code": "internal",
                                                "message": "the server failed"}}
            self._json(status, value)

        def _json(self, status: int, value: dict[str, Any]) -> None:
            data = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args) -> None:  # keep request lines out of the journal
            pass

    return ThreadingHTTPServer((host, port), Handler)
