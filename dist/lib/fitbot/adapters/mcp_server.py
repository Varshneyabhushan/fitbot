"""fitbot-mcp: strength training as MCP tools, over stdio (newline-delimited JSON-RPC).

Write tools are the data service's strength-training operations, sent through the
ingest socket, so the service checks the caller from the OS and logs the write. Read
tools run the shared read-only queries. The composition root (apps/mcp.py) gives this
adapter both: a function that sends an operation, and one that runs a named query.

Each tool's input schema is made from the domain's field definitions, so it says what
the data service accepts, with units and ranges, and cannot drift from it.

For a host that draws MCP Apps (the ``io.modelcontextprotocol/ui`` extension, spec
2026-01-26), ``start_session`` and ``get_session`` name a page, ``ui://fitbot/session``,
that the host shows beside the chat: the session's sets, to log as they are done. The
page calls the same tools through the host. Other hosts get the same tools without it.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, TextIO

from fitbot.domain import strength_training as st
from fitbot.errors import FitbotError
from fitbot.integrations.ingest import IngestError
from fitbot.utils.schema import Field

SERVER_NAME = "fitbot"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
STRUCTURED_SINCE = "2025-06-18"  # the first version with structuredContent

# MCP Apps (SEP-1865): the extension a host names in initialize, and the page's MIME type.
UI_EXTENSION = "io.modelcontextprotocol/ui"
UI_MIME = "text/html;profile=mcp-app"
SESSION_PAGE = "ui://fitbot/session"
# The tools whose result the session page shows.
UI_TOOLS = {"start_session": SESSION_PAGE, "get_session": SESSION_PAGE}

# JSON-RPC error codes, fixed by JSON-RPC 2.0.
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602

SendOp = Callable[[str, dict[str, Any]], dict[str, Any]]
RunQuery = Callable[[str, dict[str, Any]], Any]

_JSON_TYPE = {"number": "number", "integer": "integer", "boolean": "boolean",
              "text": "string", "choice": "string", "date": "string"}


def field_schema(f: Field, nullable: bool = False) -> dict[str, Any]:
    """A field as JSON Schema; ``nullable`` when null clears it (an update)."""
    kind = _JSON_TYPE[f.kind]
    out: dict[str, Any] = {"type": [kind, "null"] if nullable else kind}
    doc = f.doc + (f", in {f.unit}" if f.unit else "")
    out["description"] = doc
    if f.low is not None:
        out["minimum"] = f.low
    if f.high is not None:
        out["maximum"] = f.high
    if f.choices:
        out["enum"] = list(f.choices) + ([None] if nullable else [])
    if f.kind == "date":
        out["format"] = "date"
    return out


def _object(properties: dict[str, Any], required: Iterable[str] = ()) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": properties,
                           "additionalProperties": False}
    if required:
        out["required"] = list(required)
    return out


def _fields(fields: Iterable[Field], update: bool = False) -> dict[str, Any]:
    return {f.name: field_schema(f, nullable=update and not f.required) for f in fields}


def _required(fields: Iterable[Field]) -> list[str]:
    return [f.name for f in fields if f.required]


_ID = {"type": "integer", "minimum": 1, "description": "its id"}
_TIME = {"type": "string", "description": "ISO 8601 with a UTC offset or Z"}
_OFFSET = {"type": "string", "description": "the UTC offset where it happened, e.g. "
           "+05:30 or Z; the local time is stored from it"}


def _session_properties(update: bool) -> dict[str, Any]:
    nullable = (lambda s: {**s, "type": [s["type"], "null"]}) if update else (lambda s: s)
    times = {"start_time": _TIME, "start_offset": nullable(_OFFSET),
             "end_time": nullable({**_TIME, "description": _TIME["description"]
                                   + "; none while the session is in progress"}),
             "end_offset": nullable(_OFFSET)}
    return {**times, **_fields(st.SESSION_FIELDS, update)}


def _sets(fields: tuple[Field, ...], doc: str) -> dict[str, Any]:
    item = _object({**_fields(fields)}, _required(fields))
    if fields is st.PERFORMED_SET_FIELDS:
        item["properties"][st.SET_TIME] = {**_TIME, "description": "when the set was done, "
                                           "if known; " + _TIME["description"]}
    return {"type": "array", "items": item, "description": doc}


_PRESCRIPTION = _sets(st.PRESCRIBED_SET_FIELDS, "the workout's prescribed sets, in order; "
                      "a set's position is its place in the list unless given")
_SESSION_PLAN = _sets(st.PRESCRIBED_SET_FIELDS, "the session's own plan, in order; when "
                      "left out, a copy of its workout's prescribed sets")
_PERFORMED = _sets(st.PERFORMED_SET_FIELDS, "the sets done, in order")
_PERFORMED_SET = _sets(st.PERFORMED_SET_FIELDS, "")["items"]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool


# The data service's strength-training operations, as tools.
WRITES = (
    Tool("create_program", "Create a training program, a rotation of workouts over a "
         "period. Add its workouts with create_workout.",
         _object(_fields(st.PROGRAM_FIELDS), _required(st.PROGRAM_FIELDS)), False),
    Tool("update_program", "Change a program's details. Only the fields given change; "
         "null clears one.",
         _object({"id": _ID, **_fields(st.PROGRAM_FIELDS, update=True)}, ["id"]), False),
    Tool("delete_program", "Delete a program. Its workouts stay, standing alone.",
         _object({"id": _ID}, ["id"]), False),
    Tool("create_workout", "Create a workout (a planned day, e.g. 'Push') with its "
         "prescription. In a program, it goes at the end of the rotation unless a "
         "position is given. Exercises are named in the person's words and created when "
         "new.",
         _object({**_fields(st.WORKOUT_FIELDS), "sets": _PRESCRIPTION},
                 _required(st.WORKOUT_FIELDS)), False),
    Tool("update_workout", "Change a workout. Only the fields given change; null clears "
         "one. 'sets', when given, replaces the whole prescription.",
         _object({"id": _ID, **_fields(st.WORKOUT_FIELDS, update=True),
                  "sets": _PRESCRIPTION}, ["id"]), False),
    Tool("delete_workout", "Delete a workout and its prescription. Sessions that followed "
         "it keep their sets.", _object({"id": _ID}, ["id"]), False),
    Tool("create_exercise", "Create an exercise before any set names it (sets also create "
         "theirs by name). A name another exercise has is refused.",
         _object(_fields(st.EXERCISE_FIELDS), _required(st.EXERCISE_FIELDS)), False),
    Tool("update_exercise", "Rename an exercise, say whether it is done one side at a "
         "time (unilateral), or change its notes. A name another exercise has is refused.",
         _object({"id": _ID, **_fields(st.EXERCISE_FIELDS, update=True)}, ["id"]), False),
    Tool("delete_exercise", "Delete an exercise that no set names; one with sets is "
         "refused (in_use), since deleting it would delete history.",
         _object({"id": _ID}, ["id"]), False),
    Tool("start_session", "Start a training session, now unless start_time is given, "
         "optionally following a workout: the session gets its own copy of the workout's "
         "prescribed sets, its plan for the day. Log its sets with log_set as they are "
         "done, and end it with update_session.",
         _object({**_session_properties(update=False), "prescribed_sets": _SESSION_PLAN}),
         False),
    Tool("update_session", "Change a session: give end_time to end it, or prescribed_sets "
         "to change its plan for the day (the workout stays as it is). Only the fields "
         "given change; null clears one.",
         _object({"id": _ID, **_session_properties(update=True),
                  "prescribed_sets": {**_SESSION_PLAN, "description": "replaces the "
                                      "session's plan"}}, ["id"]), False),
    Tool("log_session", "Record a whole session done earlier, with its sets.",
         _object({**_session_properties(update=False), "sets": _PERFORMED,
                  "prescribed_sets": _SESSION_PLAN}, ["start_time", "sets"]), False),
    Tool("delete_session", "Delete a session and its sets.",
         _object({"id": _ID}, ["id"]), False),
    Tool("log_set", "Record one set just done in a session. It goes after the session's "
         "last set unless a position is given.",
         _object({"session_id": {**_ID, "description": "the session's id"},
                  **_PERFORMED_SET["properties"]}, ["session_id", "exercise"]), False),
    Tool("update_set", "Change a performed set. Only the fields given change; null clears "
         "one.",
         _object({"id": _ID, **_fields(st.PERFORMED_SET_FIELDS, update=True),
                  st.SET_TIME: {**_PERFORMED_SET["properties"][st.SET_TIME],
                                "type": ["string", "null"]}}, ["id"]), False),
    Tool("delete_set", "Delete a performed set.", _object({"id": _ID}, ["id"]), False),
)

# The shared read-only queries, as tools.
READS = (
    Tool("list_programs", "Every program with its workouts in rotation order, then the "
         "workouts that stand alone.", _object({}), True),
    Tool("get_program", "A program with each workout's prescribed sets.",
         _object({"id": _ID}, ["id"]), True),
    Tool("get_workout", "A workout with its prescribed sets.",
         _object({"id": _ID}, ["id"]), True),
    Tool("list_exercises", "Every exercise, with how many sets of it were done and when "
         "last.", _object({}), True),
    Tool("list_sessions", "Training sessions, newest first, each with its workout and "
         "number of sets.",
         _object({"since": {**_TIME, "description": "sessions started at or after this"},
                  "until": {**_TIME, "description": "sessions started before this"},
                  "limit": {"type": "integer", "minimum": 1, "maximum": 1000,
                            "description": "at most this many, 50 unless given"}}), True),
    Tool("get_session", "A session's own plan (its prescribed sets) beside its performed "
         "sets.",
         _object({"id": _ID}, ["id"]), True),
    Tool("exercise_history", "One exercise's performed sets in its latest sessions, newest "
         "first: the numbers to progress from.",
         _object({"exercise": {"type": "string", "description": "its name, ignoring case"},
                  "sessions": {"type": "integer", "minimum": 1, "maximum": 1000,
                               "description": "how many sessions back, 20 unless given"}},
                 ["exercise"]), True),
)

TOOLS = {t.name: t for t in WRITES + READS}


class NotFoundError(Exception):
    """A read found nothing by the id or name it was given."""


@dataclass(frozen=True)
class Page:
    """A page an MCP Apps host shows: its ``ui://`` address and its HTML."""

    uri: str
    name: str
    description: str
    html: str


class Server:
    """Answers one JSON-RPC message at a time; notifications get no answer."""

    def __init__(self, send_op: SendOp, run_query: RunQuery, pages: Iterable[Page] = ()):
        self.send_op = send_op
        self.run_query = run_query
        self.pages = {p.uri: p for p in pages}
        self.version = PROTOCOL_VERSIONS[1]
        self.host_draws_apps = False

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" \
                or not isinstance(message.get("method"), str):
            return _error(message.get("id") if isinstance(message, dict) else None,
                          INVALID_REQUEST, "not a JSON-RPC 2.0 request")
        if "id" not in message:
            return None  # a notification, e.g. notifications/initialized
        mid, method = message["id"], message["method"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(mid, INVALID_PARAMS, "params must be an object")
        if method == "initialize":
            return _result(mid, self._initialize(params))
        if method == "ping":
            return _result(mid, {})
        if method == "tools/list":
            return _result(mid, {"tools": [self._describe(t) for t in TOOLS.values()]})
        if method == "resources/list":
            return _result(mid, {"resources": [
                {"uri": p.uri, "name": p.name, "description": p.description,
                 "mimeType": UI_MIME} for p in self.pages.values()]})
        if method == "resources/read":
            page = self.pages.get(params.get("uri"))
            if page is None:
                return _error(mid, INVALID_PARAMS, f"no resource {params.get('uri')!r}")
            return _result(mid, {"contents": [{"uri": page.uri, "mimeType": UI_MIME,
                                               "text": page.html,
                                               "_meta": {"ui": {"prefersBorder": False}}}]})
        if method == "tools/call":
            tool = TOOLS.get(params.get("name"))
            if tool is None:
                return _error(mid, INVALID_PARAMS, f"unknown tool {params.get('name')!r}")
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return _error(mid, INVALID_PARAMS, "arguments must be an object")
            return _result(mid, self._call(tool, arguments))
        return _error(mid, METHOD_NOT_FOUND, f"no method {method}")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        asked = params.get("protocolVersion")
        self.version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[1]
        extensions = (params.get("capabilities") or {}).get("extensions") or {}
        ui = extensions.get(UI_EXTENSION) if isinstance(extensions, dict) else None
        self.host_draws_apps = isinstance(ui, dict) and UI_MIME in (ui.get("mimeTypes") or [])
        capabilities: dict[str, Any] = {"tools": {"listChanged": False}}
        if self.pages:
            capabilities["resources"] = {"listChanged": False}
        return {"protocolVersion": self.version,
                "capabilities": capabilities,
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": "Strength training: programs of workouts, each a list of "
                                "prescribed sets, and training sessions of performed sets. "
                                "Loads in kg, durations in ms."}

    def _describe(self, tool: Tool) -> dict[str, Any]:
        out = {"name": tool.name, "description": tool.description,
               "inputSchema": tool.input_schema,
               "annotations": {"readOnlyHint": tool.read_only,
                               "destructiveHint": tool.name.startswith("delete_")}}
        page = UI_TOOLS.get(tool.name)
        if self.host_draws_apps and page in self.pages:
            out["_meta"] = {"ui": {"resourceUri": page}}
        return out

    def _call(self, tool: Tool, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            if tool.read_only:
                value = self.run_query(tool.name, arguments)
            else:
                value = self.send_op(tool.name, arguments)
        except IngestError as exc:
            return self._content(exc.error, error=True)
        except NotFoundError as exc:
            return self._content({"code": "not_found", "message": str(exc)}, error=True)
        except FitbotError as exc:
            return self._content(exc.to_dict(), error=True)
        except OSError as exc:
            return self._content({"code": "unavailable", "message": "the data service "
                                  f"could not be reached: {exc}"}, error=True)
        except Exception as exc:  # a bad argument to a read; the server keeps serving
            return self._content({"code": "invalid", "message": f"{type(exc).__name__}: "
                                  f"{exc}"}, error=True)
        return self._content(value)

    def _content(self, value: dict[str, Any], error: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"content": [{"type": "text", "text": json.dumps(
            value, ensure_ascii=False)}], "isError": error}
        if self.version >= STRUCTURED_SINCE:
            out["structuredContent"] = value
        return out


def _result(mid: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(server: Server, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    """Read one JSON-RPC message per line until stdin closes; answer each on stdout."""
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply: dict[str, Any] | None = _error(None, PARSE_ERROR, "not JSON")
        else:
            reply = server.handle(message)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
