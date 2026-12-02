"""fitbot-web end to end: the real ingest socket behind the REST API, and over HTTP."""

import json
import os
import pwd
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import support_db

from fitbot.adapters import http_api, mcp_server
from fitbot.adapters.socket_server import Dispatcher, serve
from fitbot.apps.web import announcing, build_api
from fitbot.integrations.ingest import IngestClient

JSON = {"Content-Type": "application/json"}


class WebTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        self.socket_path = self.db.dir / "ingest.sock"
        self.service = serve(Dispatcher(self.db.use_cases, 1 << 20), self.socket_path)
        threading.Thread(target=self.service.serve_forever, daemon=True).start()
        self.pages = Path(tempfile.mkdtemp(dir=self.db.dir))
        (self.pages / "index.html").write_text("<!doctype html><title>app</title>")
        (self.pages / "app.js").write_text("export {};")
        (self.pages / "notes.txt").write_text("not served")
        self.env = {"FITBOT_DB": str(self.db.path), "FITBOT_INGEST_SOCKET": str(self.socket_path),
                    "FITBOT_WEB_PAGES": str(self.pages)}
        self.saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.api = build_api(IngestClient(self.socket_path))

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.service.shutdown()
        self.service.server_close()
        self.db.close()

    def send(self, method, target, value=None, headers=JSON):
        body = b"" if value is None else json.dumps(value).encode()
        return self.api.call(method, target, body, headers)

    def ok(self, method, target, value=None):
        status, body = self.send(method, target, value)
        self.assertEqual(status, 200, body)
        return body

    def test_every_operation_and_read_has_a_route(self):
        ops = {t.name for t in mcp_server.WRITES}
        self.assertEqual({r.name for r in http_api.ROUTES if not r.read}, ops)
        self.assertEqual({r.name for r in http_api.ROUTES if r.read},
                         {t.name for t in mcp_server.READS})
        self.assertEqual(ops - set(self.db.use_cases), set())

    def test_a_program_and_a_session_through_the_api(self):
        program = self.ok("POST", "/api/programs", {"name": "PPL"})["id"]
        push = self.ok("POST", "/api/workouts", {"program_id": program, "name": "Push", "sets": [
            {"exercise": "Bench press", "repetitions_min": 5, "repetitions_max": 5,
             "load_min": 80, "load_max": 80, "rest_ms": 180000}]})["id"]
        self.ok("PATCH", f"/api/programs/{program}", {"goal": "strength"})
        self.assertEqual(self.ok("GET", f"/api/programs/{program}")["goal"], "strength")
        session = self.ok("POST", "/api/sessions", {"workout_id": push,
                                                    "start_offset": "+05:30"})["id"]
        set_id = self.ok("POST", f"/api/sessions/{session}/sets", {
            "exercise": "Bench press", "repetitions": 5, "load": 80,
            "time": "2026-11-28T06:00:00.123Z", "duration_ms": 31000})["id"]
        self.ok("PATCH", f"/api/sets/{set_id}", {"repetitions": 6})
        got = self.ok("GET", f"/api/sessions/{session}")
        self.assertEqual([(s["repetitions"], s["time"]) for s in got["performed_sets"]],
                         [(6, "2026-11-28T06:00:00.123Z")])
        self.assertEqual(got["prescribed_sets"][0]["rest_ms"], 180000)
        listed = self.ok("GET", "/api/sessions?limit=5")["sessions"]
        self.assertEqual([s["id"] for s in listed], [session])
        history = self.ok("GET", "/api/history?exercise=bench%20press&sessions=3")
        self.assertEqual(len(history["sessions"]), 1)
        self.ok("DELETE", f"/api/sets/{set_id}")
        self.ok("DELETE", f"/api/sessions/{session}")
        self.assertEqual(self.ok("GET", "/api/sessions")["sessions"], [])
        # Written as the OS user running the server, which the service checked itself.
        self.assertEqual(self.db.conn.execute(
            "SELECT user FROM ingest_log WHERE op = 'log_set'").fetchone()[0],
            pwd.getpwuid(os.getuid()).pw_name)

    def test_a_session_after_the_fact(self):
        self.ok("POST", "/api/sessions/logged", {
            "start_time": "2026-11-27T12:30:00Z",
            "sets": [{"exercise": "Squat", "repetitions": 5, "load": 100}]})
        exercises = self.ok("GET", "/api/exercises")["exercises"]
        self.assertEqual([(e["name"], e["performed_sets"]) for e in exercises], [("Squat", 1)])
        status, body = self.send("DELETE", f"/api/exercises/{exercises[0]['id']}")
        self.assertEqual((status, body["error"]["code"], body["error"]["sets"]),
                         (409, "in_use", 1))

    def test_errors_have_their_status(self):
        cases = [
            (("POST", "/api/programs", {"name": "PPL", "status": "active"}), 400, "invalid"),
            (("GET", "/api/programs/42"), 404, "not_found"),
            (("PATCH", "/api/sets/42", {"load": 1}), 404, "not_found"),
            (("GET", "/api/sessions?since=yesterday"), 400, "invalid"),
            (("GET", "/api/sessions?limit=lots"), 400, "invalid"),
            (("GET", "/api/sessions?order=asc"), 400, "invalid"),
            (("GET", "/api/history"), 400, "invalid"),
            (("PUT", "/api/programs/1", {}), 405, "method_not_allowed"),
            (("GET", "/api/nothing"), 404, "no_route"),
            (("GET", "/api/programs/0"), 404, "no_route"),
            (("POST", "/api/programs", [1, 2]), 400, "invalid"),
        ]
        for request, status, code in cases:
            with self.subTest(request=request):
                got_status, body = self.send(*request)
                self.assertEqual((got_status, body["error"]["code"]), (status, code))
        status, body = self.api.call("POST", "/api/programs", b"{nope", JSON)
        self.assertEqual((status, body["error"]["code"]), (400, "bad_json"))

    def test_a_write_from_another_site_is_refused(self):
        status, _ = self.send("POST", "/api/programs", {"name": "PPL"},
                              {"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        # A form with no fields sends no body, and still is not JSON.
        status, _ = self.send("POST", "/api/sessions", None, {})
        self.assertEqual(status, 415)
        for site in ("cross-site", "same-site"):
            status, _ = self.send("DELETE", "/api/programs/1", None, {"Sec-Fetch-Site": site})
            self.assertEqual(status, 403)
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM training_session")
                         .fetchone()[0], 0)
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM program").fetchone()[0], 0)

    def test_ending_an_open_session_announces_it_once(self):
        told = []
        client = IngestClient(self.socket_path)
        self.api.send_op = announcing(lambda op, a: client.call(op, **a),
                                      self.api.run_query, lambda *told_of: told.append(told_of))
        session = self.ok("POST", "/api/sessions", {"start_time": "2026-11-28T06:00:00Z"})["id"]
        self.ok("PATCH", f"/api/sessions/{session}", {"notes": "heavy"})
        end = {"end_time": "2026-11-28T07:00:00Z"}
        self.ok("PATCH", f"/api/sessions/{session}", end)
        self.ok("PATCH", f"/api/sessions/{session}", end)  # sent again, or edited later
        self.assertEqual(told, [(session, "2026-11-28T07:00:00Z")])
        self.ok("PATCH", f"/api/sessions/{session}", {"end_time": None})  # reopened
        self.ok("PATCH", f"/api/sessions/{session}", {"end_time": "2026-11-28T07:30:00Z"})
        self.assertEqual(told[-1], (session, "2026-11-28T07:30:00Z"))
        # A refused write announces nothing, and is refused as before.
        self.assertEqual(self.send("PATCH", "/api/sessions/42", end)[0], 404)
        other = self.ok("POST", "/api/sessions", {"start_time": "2026-11-29T06:00:00Z"})["id"]
        self.assertEqual(self.send("PATCH", f"/api/sessions/{other}", end)[0], 400)
        self.assertEqual(len(told), 2)

    def test_starting_from_a_workout_announces_it(self):
        started, finished = [], []
        client = IngestClient(self.socket_path)
        self.api.send_op = announcing(lambda op, a: client.call(op, **a), self.api.run_query,
                                      lambda *told: finished.append(told),
                                      lambda *told: started.append(told))
        workout = self.ok("POST", "/api/workouts", {"name": "Push", "sets": [
            {"exercise": "Bench press", "repetitions_min": 5, "load_min": 60}]})["id"]
        empty = self.ok("POST", "/api/sessions", {"start_time": "2026-11-28T06:00:00Z"})
        self.assertEqual(started, [])  # no workout: nothing to plan
        self.ok("DELETE", f"/api/sessions/{empty['id']}")
        session = self.ok("POST", "/api/sessions", {"workout_id": workout,
                                                    "start_time": "2026-11-28T07:00:00Z"})
        self.assertEqual(started, [(session["id"], session["start_time"])])
        self.assertTrue(session["start_time"].startswith("2026-11-28T07:00:00"))
        self.assertEqual(finished, [])
        # Refused, it announces nothing.
        self.assertEqual(self.send("POST", "/api/sessions", {"workout_id": 999})[0], 404)
        self.assertEqual(len(started), 1)

    def test_only_the_apps_files_are_served(self):
        self.assertEqual(self.api.page("/")[0].name, "index.html")
        self.assertEqual(self.api.page("/app.js")[1], http_api.CONTENT_TYPES[".js"])
        for path in ("/notes.txt", "/../" + self.db.path.name, "/missing.js", "/%2e%2e/x",
                     "/a\x00b"):
            with self.subTest(path=path):
                self.assertIsNone(self.api.page(path))

    def test_over_http(self):
        server = http_api.serve(self.api, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def fetch(method, path, value=None):
            data = None if value is None else json.dumps(value).encode()
            req = urllib.request.Request(base + path, data=data, method=method, headers=JSON)
            try:
                with urllib.request.urlopen(req, timeout=10) as reply:
                    return reply.status, reply.headers, reply.read()
            except urllib.error.HTTPError as exc:
                with exc:
                    return exc.code, exc.headers, exc.read()

        status, headers, body = fetch("GET", "/")
        self.assertEqual((status, headers["Content-Type"]), (200, http_api.CONTENT_TYPES[".html"]))
        status, _, body = fetch("POST", "/api/programs", {"name": "PPL"})
        self.assertEqual((status, json.loads(body)["id"]), (200, 1))
        status, _, body = fetch("DELETE", "/api/programs/1")
        self.assertEqual(json.loads(body)["deleted"], 1)
        status, _, body = fetch("GET", "/api/programs/1")
        self.assertEqual((status, json.loads(body)["error"]["code"]), (404, "not_found"))
        self.assertEqual(fetch("GET", "/notes.txt")[0], 404)


if __name__ == "__main__":
    unittest.main()
