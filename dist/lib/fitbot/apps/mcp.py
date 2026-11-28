"""The MCP server's composition root: strength-training tools over stdio.

    python3 -m fitbot.apps.mcp        (installed as fitbot-mcp)

Writes go through the ingest socket as whoever started this process; reads open the
database read-only, once per call, so each sees the latest writes. When the web app's
address is known (config.web_url), what names a session carries its link there.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fitbot import config
from fitbot.adapters.mcp_server import READS, Server, serve
from fitbot.apps.reads import QUERIES, reader
from fitbot.integrations.ingest import IngestClient

assert set(QUERIES) == {t.name for t in READS}


# What names a session gets its link in the web app, when one is installed: the session
# screen while it is open, its page in the history once it has ended.
LINKED = {"start_session", "get_session", "log_session"}


def with_links(call: Callable[[str, dict[str, Any]], dict[str, Any]], base: str | None):
    def linked(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        value = call(name, arguments)
        if base and name in LINKED and isinstance(value, dict) and value.get("id") is not None:
            is_open = name == "start_session" or (name == "get_session"
                                                   and value.get("end_time") is None)
            page = "session" if is_open else "history"
            value = {**value, "url": f"{base}/#/{page}/{value['id']}"}
        return value
    return linked


def build_server(client: IngestClient | None = None) -> Server:
    client = client or IngestClient()
    base = config.web_url()
    return Server(with_links(lambda op, arguments: client.call(op, **arguments), base),
                  with_links(reader(config.paths().db), base))


def main() -> None:
    serve(build_server())


if __name__ == "__main__":
    main()
