"""adopt_source: hand a source to another OS identity. Root only.

Used when an integration the agent built is promoted into the build: the shipped
integration's own user takes over the source, so its data continues under the same name.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from fitbot.persistence import sources
from fitbot.errors import InvalidInput
from fitbot.domain.sources import Caller, Forbidden
from fitbot.use_cases.ingest.shared.audit import Outcome, audited
from fitbot.use_cases.ingest.shared.owned_source import owned_source


class AdoptSource:
    op = "adopt_source"

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute(self, caller: Caller, request: dict[str, Any]) -> dict[str, Any]:
        def work() -> Outcome:
            if not caller.is_root:
                raise Forbidden("only root can hand a source to another identity")
            source = owned_source(self.conn, caller, request.get("source"))
            uid, user = request.get("to_uid"), request.get("to_user")
            if isinstance(uid, bool) or not isinstance(uid, int) or uid < 0:
                raise InvalidInput("must be the new owner's uid", "to_uid")
            if not isinstance(user, str) or not user:
                raise InvalidInput("must be the new owner's user name", "to_user")
            sources.set_owner(self.conn, source.name, uid, user)
            return Outcome({"source": source.name, "owner": user}, source=source.name,
                           detail={"from": source.owner_name, "to": user})

        return audited(self.conn, caller, self.op, request, work)
