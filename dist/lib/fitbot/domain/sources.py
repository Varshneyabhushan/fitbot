"""Who may write which data: callers, sources, and the rule that ties them. A source's
rows are written only by the OS identity that registered it, or by root."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from fitbot.errors import FitbotError, InvalidInput

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
STATUSES = ("ok", "error")


class UnknownSource(FitbotError):
    code = "unknown_source"


class SourceTaken(FitbotError):
    code = "source_taken"


class NotOwner(FitbotError):
    """The caller tried to write rows of a source another identity owns."""

    code = "not_owner"


class Forbidden(FitbotError):
    code = "forbidden"


@dataclass(frozen=True)
class Caller:
    """Who is calling, as the OS reports it. Never taken from the request."""

    uid: int
    user: str

    @property
    def is_root(self) -> bool:
        return self.uid == 0


@dataclass(frozen=True)
class Source:
    name: str
    owner_uid: int
    owner_name: str


def check_source_name(value: Any) -> str:
    if not isinstance(value, str) or not _NAME_RE.match(value):
        raise InvalidInput(
            "must be 2-40 characters of lowercase letters, digits and _, starting with a letter",
            "source",
        )
    return value


def assert_can_write(source: Source, caller: Caller) -> None:
    if source.owner_uid != caller.uid and not caller.is_root:
        raise NotOwner(
            f"source {source.name!r} belongs to {source.owner_name}; only its owner writes its rows",
            "source",
        )


def check_status(value: Any) -> str:
    if value not in STATUSES:
        raise InvalidInput("must be ok or error", "status")
    return value
