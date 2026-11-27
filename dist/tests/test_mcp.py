"""fitbot-mcp end to end: the real ingest socket behind it, and the command over stdio."""

import json
import os
import subprocess
import sys
import threading
import unittest

import support_db
from support import DIST

from fitbot.adapters import mcp_server
from fitbot.adapters.socket_server import Dispatcher, serve
from fitbot.apps.mcp import build_server
from fitbot.domain import strength_training as st
from fitbot.integrations.ingest import IngestClient


class McpTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        self.socket_path = self.db.dir / "ingest.sock"
        self.service = serve(Dispatcher(self.db.use_cases, 1 << 20), self.socket_path)
        threading.Thread(target=self.service.serve_forever, daemon=True).start()
        self.env = {"FITBOT_DB": str(self.db.path),
                    "FITBOT_INGEST_SOCKET": str(self.socket_path)}
        self.saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.server = build_server(IngestClient(self.socket_path))
        self.next_id = 0

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.service.shutdown()
        self.service.server_close()
        self.db.close()

    def rpc(self, method, **params):
        self.next_id += 1
        return self.server.handle({"jsonrpc": "2.0", "id": self.next_id, "method": method,
                                   "params": params})

    def tool(self, tool_name, /, **arguments):
        result = self.rpc("tools/call", name=tool_name, arguments=arguments)["result"]
        return result["isError"], json.loads(result["content"][0]["text"])

    def ok(self, tool_name, /, **arguments):
        error, value = self.tool(tool_name, **arguments)
        self.assertFalse(error, value)
        return value

    def test_it_says_what_it_offers(self):
        init = self.rpc("initialize", protocolVersion="2025-06-18", capabilities={},
                        clientInfo={"name": "test", "version": "0"})["result"]
        self.assertEqual(init["protocolVersion"], "2025-06-18")
        self.assertIn("tools", init["capabilities"])
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0",
                                              "method": "notifications/initialized"}))
        tools = {t["name"]: t for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(set(tools), set(mcp_server.TOOLS))
        self.assertTrue(tools["get_session"]["annotations"]["readOnlyHint"])
        self.assertTrue(tools["delete_set"]["annotations"]["destructiveHint"])

    def test_a_host_that_draws_apps_gets_the_session_page(self):
        init = self.rpc("initialize", protocolVersion="2025-06-18", capabilities={"extensions": {
            mcp_server.UI_EXTENSION: {"mimeTypes": [mcp_server.UI_MIME]}}})
        self.assertIn("resources", init["result"]["capabilities"])
        tools = {t["name"]: t for t in self.rpc("tools/list")["result"]["tools"]}
        for name in ("start_session", "get_session"):
            self.assertEqual(tools[name]["_meta"]["ui"]["resourceUri"], mcp_server.SESSION_PAGE)
        self.assertNotIn("_meta", tools["log_set"])
        listed = self.rpc("resources/list")["result"]["resources"]
        self.assertEqual([(r["uri"], r["mimeType"]) for r in listed],
                         [(mcp_server.SESSION_PAGE, mcp_server.UI_MIME)])
        page = self.rpc("resources/read", uri=mcp_server.SESSION_PAGE)["result"]["contents"][0]
        self.assertEqual(page["mimeType"], mcp_server.UI_MIME)
        self.assertTrue(page["text"].startswith("<!doctype html>"))
        self.assertIn("ui/initialize", page["text"])
        self.assertEqual(self.rpc("resources/read", uri="ui://fitbot/other")["error"]["code"],
                         mcp_server.INVALID_PARAMS)

    def test_other_hosts_get_the_tools_without_the_page(self):
        self.rpc("initialize", protocolVersion="2025-06-18", capabilities={})
        tools = self.rpc("tools/list")["result"]["tools"]
        self.assertFalse(any("_meta" in t for t in tools))

    def test_every_write_tool_is_an_operation_of_the_data_service(self):
        ops = set(self.db.use_cases)
        self.assertEqual({t.name for t in mcp_server.WRITES} - ops, set())

    def test_schemas_come_from_the_domain(self):
        log_set = mcp_server.TOOLS["log_set"].input_schema
        load = log_set["properties"]["load"]
        self.assertEqual((load["minimum"], load["maximum"]), (st.LOAD.low, st.LOAD.high))
        self.assertIn("kg", load["description"])
        self.assertEqual(log_set["properties"]["set_type"]["enum"], list(st.SET_TYPES))
        update = mcp_server.TOOLS["update_set"].input_schema["properties"]
        self.assertEqual(update["load"]["type"], ["number", "null"])
        self.assertEqual(update["exercise"]["type"], "string")

    def test_a_session_through_the_tools(self):
        self.rpc("initialize", protocolVersion="2025-06-18")
        program = self.ok("create_program", name="PPL")["id"]
        push = self.ok("create_workout", program_id=program, name="Push", sets=[
            {"exercise": "Bench press", "repetitions_min": 5, "repetitions_max": 5,
             "load_min": 80, "load_max": 80}])["id"]
        session = self.ok("start_session", workout_id=push, start_offset="+05:30")["id"]
        for load in (60, 80, 80):
            self.ok("log_set", session_id=session, exercise="Bench press", repetitions=5,
                    load=load)
        self.ok("update_session", id=session, end_time="2099-01-01T00:00:00Z")
        got = self.ok("get_session", id=session)
        self.assertEqual([s["load"] for s in got["performed_sets"]], [60, 80, 80])
        self.assertEqual(got["prescribed_sets"][0]["load_max"], 80)
        history = self.ok("exercise_history", exercise="bench press")
        self.assertEqual(len(history["sessions"][0]["sets"]), 3)
        self.assertEqual(self.db.conn.execute(
            "SELECT COUNT(*) FROM ingest_log WHERE op = 'log_set' AND ok = 1").fetchone()[0], 3)

    def test_errors_are_tool_errors(self):
        error, value = self.tool("log_set", session_id=1, exercise="Squat")
        self.assertTrue(error)
        self.assertEqual(value["code"], "not_found")
        error, value = self.tool("create_program", name="PPL", status="active")
        self.assertEqual((error, value["code"]), (True, "invalid"))
        error, value = self.tool("get_program", id=42)
        self.assertEqual((error, value["code"]), (True, "not_found"))
        error, value = self.tool("exercise_history", exercise=5)
        self.assertEqual((error, value["code"]), (True, "invalid"))
        error, value = self.tool("list_sessions", since="yesterday")
        self.assertEqual((error, value["code"]), (True, "invalid"))
        self.assertEqual(self.rpc("tools/call", name="drop_tables")["error"]["code"],
                         mcp_server.INVALID_PARAMS)
        self.assertEqual(self.rpc("prompts/list")["error"]["code"],
                         mcp_server.METHOD_NOT_FOUND)

    def test_the_command_over_stdio(self):
        lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-06-18"}},
                 {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                  "params": {"name": "log_session", "arguments": {
                      "start_time": "2026-11-27T12:30:00Z",
                      "sets": [{"exercise": "Squat", "repetitions": 5, "load": 100}]}}},
                 {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                  "params": {"name": "list_sessions", "arguments": {}}}]
        done = subprocess.run(
            [sys.executable, str(DIST / "bin" / "fitbot-mcp")],
            input="".join(json.dumps(m) + "\n" for m in lines) + "not json\n",
            capture_output=True, text=True, env={**os.environ, **self.env}, timeout=30)
        replies = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual([r.get("id") for r in replies], [1, 2, 3, None])
        self.assertFalse(replies[1]["result"]["isError"], replies[1])
        self.assertEqual(replies[2]["result"]["structuredContent"]["sessions"][0]["sets"], 1)
        self.assertEqual(replies[3]["error"]["code"], mcp_server.PARSE_ERROR)


if __name__ == "__main__":
    unittest.main()
