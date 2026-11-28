"""The MCP server's composition root: strength-training tools over stdio.

    python3 -m fitbot.apps.mcp        (installed as fitbot-mcp)

Writes go through the ingest socket as whoever started this process; reads open the
database read-only, once per call, so each sees the latest writes.
"""

from __future__ import annotations

from fitbot import config
from fitbot.adapters.mcp_server import READS, Server, serve
from fitbot.apps.reads import QUERIES, reader
from fitbot.integrations.ingest import IngestClient

assert set(QUERIES) == {t.name for t in READS}


def build_server(client: IngestClient | None = None) -> Server:
    client = client or IngestClient()
    return Server(lambda op, arguments: client.call(op, **arguments),
                  reader(config.paths().db))


def main() -> None:
    serve(build_server())


if __name__ == "__main__":
    main()
