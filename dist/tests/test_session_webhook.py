"""The signed POST that tells the agent a session finished, over HTTP."""

import hashlib
import hmac
import io
import json
import threading
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import support  # noqa: F401  (puts the package on the path)

from fitbot import config
from fitbot.integrations.session_webhook import session_finished, session_started

SECRET = "s3cret-of-the-route"


class SessionWebhookTest(unittest.TestCase):
    def setUp(self):
        self.received, self.statuses = [], []
        test = self

        class Gateway(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                test.received.append((dict(self.headers), body))
                self.send_response(test.statuses.pop(0) if test.statuses else 202)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}/webhooks/fitbot-session"

    def send(self):
        waited, said = [], io.StringIO()
        with redirect_stderr(said):
            sent = session_finished(self.url, SECRET, 7, "2026-11-28T07:00:00Z",
                                    waits=(1, 2), sleep=waited.append)
        return sent, waited, said.getvalue()

    def test_signed_as_hermes_checks_it(self):
        self.assertEqual(self.send(), (True, [], ""))
        headers, body = self.received[0]
        headers = {k.lower(): v for k, v in headers.items()}
        signed = headers["x-webhook-timestamp"].encode() + b"." + body
        self.assertEqual(headers["x-webhook-signature-v2"],
                         hmac.new(SECRET.encode(), signed, hashlib.sha256).hexdigest())
        self.assertEqual(headers["x-request-id"], "fitbot-session-7-finished-2026-11-28T07:00:00Z")
        self.assertEqual(json.loads(body), {"event_type": "session_finished", "session_id": 7,
                                            "end_time": "2026-11-28T07:00:00Z"})

    def test_a_start_is_its_own_event(self):
        self.assertTrue(session_started(self.url, SECRET, 7, "2026-11-28T06:00:00Z",
                                        waits=(), sleep=lambda _: None))
        headers, body = self.received[0]
        headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(json.loads(body), {"event_type": "session_started", "session_id": 7,
                                            "start_time": "2026-11-28T06:00:00Z"})
        self.assertEqual(headers["x-request-id"], "fitbot-session-7-started-2026-11-28T06:00:00Z")

    def test_retried_while_the_gateway_is_not_ready(self):
        self.statuses = [503, 429]
        self.assertEqual(self.send(), (True, [1, 2], ""))
        self.assertEqual(len(self.received), 3)

    def test_given_up_with_a_message(self):
        for statuses, attempts in (([404], 1), ([500, 500, 500], 3)):
            with self.subTest(statuses=statuses):
                self.received.clear()
                self.statuses = list(statuses)
                sent, _, said = self.send()
                self.assertEqual((sent, len(self.received)), (False, attempts))
                self.assertIn("session 7", said)
                self.assertNotIn(SECRET, said)

    def test_set_up_only_with_a_url_and_a_secret(self):
        for prefix, read in (("FITBOT_SESSION_WEBHOOK", config.session_webhook),
                             ("FITBOT_SESSION_START_WEBHOOK", config.session_start_webhook)):
            url, secret = prefix + "_URL", prefix + "_SECRET"
            for env, expected in (({}, None), ({url: self.url}, None), ({secret: SECRET}, None),
                                  ({url: "nonsense", secret: SECRET}, None),
                                  ({url: self.url, secret: SECRET}, (self.url, SECRET))):
                with self.subTest(env=env), mock.patch.dict("os.environ", env, clear=True):
                    self.assertEqual(read(), expected)


if __name__ == "__main__":
    unittest.main()
