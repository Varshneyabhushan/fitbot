"""The base of every error fitbot reports to a caller.

Each error carries a stable ``code`` that callers may rely on, a message for people,
and the ``field`` it is about when there is one. Adapters map these to their protocol.
"""

from __future__ import annotations

from typing import Any


class FitbotError(Exception):
    code = "error"

    def __init__(self, message: str, field: str | None = None, **details: Any):
        super().__init__(message)
        self.message = message
        self.field = field
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dict(self.details)
        out.update({"code": self.code, "message": self.message})
        if self.field is not None:
            out["field"] = self.field
        return out


class Busy(FitbotError):
    """The database was busy and nothing was written; the same request can be retried."""

    code = "busy"


class InvalidInput(FitbotError):
    """A request, a record or one of its values is not what the operation accepts."""

    code = "invalid"
