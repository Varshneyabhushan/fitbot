"""WHOOP API v2: sign-in (OAuth 2.0, authorization code), token refresh, and requests.

The client ID and secret are in the integration's ``whoop.env``; tokens are in
``whoop_tokens.json``; both are mode 0600 and owned by the integration's OS user. Taken
from the first deployment's sync, which has run this way since it was built.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
API_BASE = "https://api.prod.whoop.com/developer"
SCOPES = "offline read:recovery read:cycles read:sleep read:workout read:profile read:body_measurement"
USER_AGENT = "fitbot-whoop/1"
STATE_MAX_AGE_SECONDS = 600  # a sign-in link works once, for ten minutes
PAGE_LIMIT = 25  # WHOOP's maximum


class NotFound(Exception):
    """WHOOP has no such record (it was deleted)."""


class WhoopError(Exception):
    pass


def load_env(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def save_json_atomic(path: Path, data: dict[str, Any], mode: int = 0o600) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.chmod(tmp, mode)
    tmp.replace(path)


def _post_form(url: str, form: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(
        url, data=urllib.parse.urlencode(form).encode(), method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise WhoopError(f"HTTP {exc.code} from {url}: "
                         f"{exc.read().decode(errors='replace')[:300]}") from exc


class Auth:
    """Sign-in and tokens, in the integration's directory."""

    def __init__(self, directory: Path):
        self.env_path = directory / "whoop.env"
        self.token_path = directory / "whoop_tokens.json"
        self.state_path = directory / "oauth_state.json"
        self.account_path = directory / "account.json"

    def env(self) -> dict[str, str]:
        return load_env(self.env_path)

    def sign_in_url(self) -> str:
        env = self.env()
        state = secrets.token_urlsafe(16)
        save_json_atomic(self.state_path, {"state": state, "created": time.time()})
        return AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": env["WHOOP_CLIENT_ID"], "redirect_uri": env["WHOOP_REDIRECT_URI"],
            "response_type": "code", "scope": SCOPES, "state": state})

    def finish(self, redirect_url: str, allow_new_account: bool = False) -> str:
        """Exchange the code in the redirect URL for tokens. Refuses a different WHOOP
        account than the one linked before, unless the admin allows it."""
        query = urllib.parse.parse_qs(urllib.parse.urlparse(redirect_url.strip()).query)
        if "error" in query:
            raise WhoopError(f"WHOOP refused the sign-in: {query.get('error')}")
        code, state = (query.get("code") or [""])[0], (query.get("state") or [""])[0]
        if not code:
            raise WhoopError("the URL has no ?code=; paste the whole address you were sent to")
        if not self.state_path.exists():
            raise WhoopError("no sign-in is in progress; start again")
        expected = json.loads(self.state_path.read_text())
        self.state_path.unlink()
        if state != expected.get("state") or time.time() - expected["created"] > STATE_MAX_AGE_SECONDS:
            raise WhoopError("this sign-in link is used or expired; start again")
        env = self.env()
        tokens = _post_form(TOKEN_URL, {
            "grant_type": "authorization_code", "code": code,
            "redirect_uri": env["WHOOP_REDIRECT_URI"], "client_id": env["WHOOP_CLIENT_ID"],
            "client_secret": env["WHOOP_CLIENT_SECRET"]})
        tokens["expires_at"] = int(time.time()) + int(tokens.get("expires_in", 3600))
        user_id = str(Api(lambda: tokens["access_token"]).get("/v2/user/profile/basic")["user_id"])
        if self.account_path.exists() and not allow_new_account:
            linked = json.loads(self.account_path.read_text())["user_id"]
            if linked != user_id:
                raise WhoopError("this is a different WHOOP account from the one linked; "
                                 "an admin must allow it on the machine")
        save_json_atomic(self.token_path, tokens)
        save_json_atomic(self.account_path, {"user_id": user_id})
        return user_id

    def access_token(self) -> str:
        if not self.token_path.exists():
            raise WhoopError("WHOOP is not connected yet: sign in first")
        tokens = json.loads(self.token_path.read_text())
        if time.time() < int(tokens.get("expires_at", 0)) - 300:
            return tokens["access_token"]
        refresh = tokens.get("refresh_token")
        if not refresh:
            raise WhoopError("the WHOOP token expired and there is no refresh token: sign in again")
        env = self.env()
        new = _post_form(TOKEN_URL, {
            "grant_type": "refresh_token", "refresh_token": refresh,
            "client_id": env["WHOOP_CLIENT_ID"], "client_secret": env["WHOOP_CLIENT_SECRET"],
            "scope": SCOPES})
        new.setdefault("refresh_token", refresh)
        new["expires_at"] = int(time.time()) + int(new.get("expires_in", 3600))
        save_json_atomic(self.token_path, new)
        return new["access_token"]


class Api:
    """GET requests to WHOOP, waiting out its rate limit (100 a minute, 10,000 a day)."""

    def __init__(self, token: Any):
        self.token = token  # a function returning a valid access token
        self.requests = 0

    def get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        url = API_BASE + path
        clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)
        for attempt in range(4):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self.token()}", "Accept": "application/json",
                "User-Agent": USER_AGENT})
            self.requests += 1
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode())
                    remaining, reset = (resp.headers.get("X-RateLimit-Remaining"),
                                        resp.headers.get("X-RateLimit-Reset"))
                    if remaining and remaining.isdigit() and int(remaining) <= 2:
                        time.sleep(min(int(reset) + 1, 65) if reset and reset.isdigit() else 10)
                    return data
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise NotFound(path) from exc
                if exc.code == 429 and attempt < 3:
                    reset = exc.headers.get("X-RateLimit-Reset")
                    time.sleep(min(int(reset) + 2, 65) if reset and reset.isdigit() else 5 * (attempt + 1))
                    continue
                raise WhoopError(f"WHOOP GET {path} failed ({exc.code}): "
                                 f"{exc.read().decode(errors='replace')[:300]}") from exc
        raise WhoopError(f"WHOOP GET {path}: still rate-limited after retries")

    def collection(self, path: str, start: dt.datetime | None) -> list[dict[str, Any]]:
        """Every record of a collection that started at or after ``start`` (all if None)."""
        records: list[dict[str, Any]] = []
        token = None
        while True:
            page = self.get(path, {"limit": str(PAGE_LIMIT), "nextToken": token,
                                   "start": None if start is None else
                                   start.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")})
            batch = page.get("records") or []
            records.extend(batch)
            token = page.get("next_token")
            if not token or not batch:
                return records
