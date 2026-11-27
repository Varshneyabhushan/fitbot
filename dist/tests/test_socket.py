"""The ingest service end to end: a real Unix socket, the real peer identity, the client
and the health-ingest command."""

import json
import os
import socket
import subprocess
import sys
import threading
import unittest

import support_db
from support import DIST

from fitbot.adapters.socket_server import Dispatcher, serve, user_name
from fitbot.integrations.ingest import IngestClient, IngestError

WEIGHING = {"source_id": "w1", "time": "2026-11-26T01:00:00Z", "weight": 72.4}


class SocketTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        self.socket_path = self.db.dir / "ingest.sock"
        dispatcher = Dispatcher(self.db.use_cases, 1 << 20)
        self.server = serve(dispatcher, self.socket_path)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = IngestClient(self.socket_path)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.db.close()

    def test_round_trip_as_the_real_caller(self):
        self.assertTrue(self.client.call("register_source", source="chat")["registered"])
        self.client.call("record_weight", source="chat", records=[WEIGHING])
        you = self.client.call("describe")["you"]
        self.assertEqual((you["uid"], you["user"]), (os.getuid(), user_name(os.getuid())))
        row = self.db.conn.execute("SELECT written_by FROM weight").fetchone()
        self.assertEqual(row[0], user_name(os.getuid()))

    def test_errors_arrive_with_their_code(self):
        with self.assertRaises(IngestError) as ctx:
            self.client.call("record_weight", source="nobody", records=[WEIGHING])
        self.assertEqual(ctx.exception.code, "unknown_source")

    def test_bad_json_and_unknown_ops_do_not_close_the_service(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(str(self.socket_path))
            sock.sendall(b"not json\n")
            self.assertIn(b"bad_json", sock.makefile("rb").readline())
        self.assertEqual(self.client.request({"op": "drop_tables"})["error"]["code"], "unknown_op")
        self.assertIn("ops", self.client.call("describe"))

    def test_a_request_over_the_limit_is_refused(self):
        big = {"op": "record_weight", "source": "chat", "records": [WEIGHING], "pad": "x" * (1 << 20)}
        self.assertEqual(self.client.request(big)["error"]["code"], "too_large")

    def test_socket_is_owner_and_group_only(self):
        self.assertEqual(os.stat(self.socket_path).st_mode & 0o777, 0o660)

    def test_health_ingest_command(self):
        env = {**os.environ, "FITBOT_INGEST_SOCKET": str(self.socket_path)}
        tool = str(DIST / "bin" / "health-ingest")
        lines = "\n".join(json.dumps(r) for r in (
            {"op": "register_source", "source": "chat"},
            {"op": "record_weight", "source": "chat", "records": [WEIGHING]},
            {"op": "record_weight", "source": "chat", "records": [{**WEIGHING, "weight": 5000}]}))
        run = subprocess.run([sys.executable, tool], input=lines, env=env,
                             capture_output=True, text=True, timeout=30)
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([r["ok"] for r in replies], [True, True, False])
        self.assertEqual(replies[2]["error"]["field"], "weight")
        self.assertEqual(run.returncode, 1)
        described = subprocess.run([sys.executable, tool, "describe"], env=env,
                                   capture_output=True, text=True, timeout=30)
        self.assertEqual(described.returncode, 0)
        self.assertTrue(json.loads(described.stdout)["ok"])
        down = subprocess.run([sys.executable, tool, "describe"], capture_output=True, text=True,
                              env={**env, "FITBOT_INGEST_SOCKET": str(self.db.dir / "none.sock")},
                              timeout=30)
        self.assertEqual(down.returncode, 2)


if __name__ == "__main__":
    unittest.main()
