"""Tells the agent a training session was started or finished in the web app, through a
Hermes webhook route for each: a POST signed with the route's secret in Hermes's generic
scheme (HMAC-SHA256 of "<timestamp>.<body>"). The delivery id lets Hermes drop a repeat.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence

TIMEOUT_SECONDS = 10
# The waits between attempts: long enough for the agent's gateway to restart.
RETRY_WAITS = (5.0, 30.0, 120.0)
# The webhook is on this machine, so no proxy named in the environment applies.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def session_started(url: str, secret: str, session_id: int, start_time: str,
                    waits: Sequence[float] = RETRY_WAITS,
                    sleep: Callable[[float], None] = time.sleep) -> bool:
    """A session following a workout was started: the agent plans its day."""
    return _tell(url, secret, "session_started", session_id, "start_time", start_time,
                 "started", waits, sleep)


def session_finished(url: str, secret: str, session_id: int, end_time: str,
                     waits: Sequence[float] = RETRY_WAITS,
                     sleep: Callable[[float], None] = time.sleep) -> bool:
    """A session was ended: the agent debriefs it."""
    return _tell(url, secret, "session_finished", session_id, "end_time", end_time,
                 "finished", waits, sleep)


def _tell(url: str, secret: str, event: str, session_id: int, time_name: str, at: str,
          what: str, waits: Sequence[float], sleep: Callable[[float], None]) -> bool:
    """Whether the agent's gateway accepted it. Retries while it cannot be reached or
    says to try again; a refusal (a wrong secret or route) is not retried. Failures are
    printed, never raised: the session is saved either way."""
    body = json.dumps({"event_type": event, "session_id": session_id,
                       time_name: at}).encode()
    problem = ""
    for wait in (0.0, *waits):
        if wait:
            sleep(wait)
        stamp = str(int(time.time()))
        signature = hmac.new(secret.encode(), stamp.encode() + b"." + body,
                             hashlib.sha256).hexdigest()
        request = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json", "X-Webhook-Timestamp": stamp,
            "X-Webhook-Signature-V2": signature,
            "X-Request-ID": f"fitbot-session-{session_id}-{what}-{at}"})
        try:
            with _OPENER.open(request, timeout=TIMEOUT_SECONDS):
                return True
        except urllib.error.HTTPError as exc:
            with exc:
                problem = f"HTTP {exc.code}"
            if exc.code < 500 and exc.code != 429:
                break
        except (OSError, ValueError) as exc:
            problem = str(exc)
    print(f"fitbot-web: the agent was not told that session {session_id} {what}: "
          f"{problem}", file=sys.stderr, flush=True)
    return False
