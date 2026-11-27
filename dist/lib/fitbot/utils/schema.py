"""Checking a record's fields against a list of field definitions.

Generic: a field has a name, a kind, and optional bounds, choices or a length limit.
What the fields of a health record are is the domain's business; this only checks them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from fitbot.errors import InvalidInput
from fitbot.utils import values as V

KINDS = ("number", "integer", "boolean", "text", "choice", "date")


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # one of KINDS
    doc: str
    unit: str | None = None
    required: bool = False
    low: float | None = None
    high: float | None = None
    choices: tuple[str, ...] = ()
    # Values that mean the source does not know (e.g. "unknown"): stored as missing, so
    # missing has one spelling.
    missing: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown field kind {self.kind}")
        if self.kind == "choice" and not self.choices:
            raise ValueError(f"choice field {self.name} has no choices")

    def check(self, value: Any) -> Any:
        """``value`` checked, in the form it is stored; None if missing and optional.
        Blank text, and a value in ``missing``, count as missing."""
        if isinstance(value, str) and (not value.strip() or value in self.missing):
            value = None
        if value is None:
            if self.required:
                raise InvalidInput("is required", self.name)
            return None
        if self.kind in ("number", "integer"):
            return V.check_number(value, self.name, self.low, self.high, self.kind == "integer")
        if self.kind == "boolean":
            return V.check_bool(value, self.name)
        if self.kind == "text":
            return V.check_text(value, self.name)
        if self.kind == "date":
            return V.check_date(value, self.name)
        return V.check_choice(value, self.name, self.choices)

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "kind": self.kind, "doc": self.doc}
        for key in ("unit", "low", "high"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        if self.required:
            out["required"] = True
        if self.choices:
            out["choices"] = list(self.choices)
        return out


def reject_unknown(item: dict[str, Any], allowed: Iterable[str], what: str, where: str,
                   hint: str = "") -> None:
    unknown = sorted(set(item) - set(allowed))
    if unknown:
        message = f"unknown field(s) {', '.join(unknown)} in {what}"
        raise InvalidInput(f"{message}; {hint}" if hint else message, f"{where}{unknown[0]}")


def check_fields(fields: Iterable[Field], item: dict[str, Any], where: str) -> dict[str, Any]:
    """Each field's checked value, by name. Errors name the field with ``where`` before it."""
    row = {}
    for f in fields:
        try:
            row[f.name] = f.check(item.get(f.name))
        except InvalidInput as exc:
            raise InvalidInput(exc.message, f"{where}{exc.field}") from exc
    return row
