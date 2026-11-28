"""fitbot-web's composition root: the strength-training web app and its REST API.

    python3 -m fitbot.apps.web        (installed as fitbot-web)

Writes go through the ingest socket as whoever runs this process (fitbot_web in an
install); reads open the database read-only, once per request.
"""

from __future__ import annotations

from fitbot import config
from fitbot.adapters.http_api import ROUTES, Api, serve
from fitbot.apps.reads import QUERIES, reader
from fitbot.integrations.ingest import IngestClient

assert {r.name for r in ROUTES if r.read} == set(QUERIES)


def build_api(client: IngestClient | None = None) -> Api:
    client = client or IngestClient()
    paths = config.paths()
    return Api(lambda op, arguments: client.call(op, **arguments), reader(paths.db),
               paths.web_pages)


def main() -> None:
    host, port = config.web_listen()
    server = serve(build_api(), host, port)
    print(f"fitbot-web listening on {host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
