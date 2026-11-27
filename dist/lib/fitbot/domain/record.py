"""What every health record is, following Android Health Connect's record model.

- **Time.** A point measure has a ``time``; an interval measure has a ``start_time`` and an
  ``end_time``, the end after the start. Times are ISO 8601 and stored in UTC. Each of the
  record's times may carry the UTC offset where it happened (``time_offset``,
  ``start_offset``, ``end_offset``), and the local time that offset implies is stored with
  it. An offset is taken only from these fields, never guessed from how a timestamp is
  written. No calendar date is assigned to a record: for an interval, which date it
  belongs to is a reader's choice, not a fact.
- **Origin.** ``source_id`` is the source's own id for the record (Health Connect's client
  record id); a record that has one is updated when sent again. It is optional, as in
  Health Connect, and never invented: a record without one is only ever inserted, so a
  retry adds it twice. Every stored record also has fitbot's own ``id`` (Health Connect's
  record id), which is returned when it is written and can delete it. ``device_type``, ``device_manufacturer`` and ``device_model`` describe
  the device, and ``recording_method`` how the data was recorded (Health Connect's
  metadata), each in the source's own words: no core fact depends on them, so no list is
  imposed. ``original_kind`` and ``original_id`` name the source's original record this
  one was made from (kept verbatim, docs/domain.md Decisions 3). The source itself is the
  writer's registered source, not part of the record.
- **Parts.** Some measures carry a list of parts that belong to the record, such as a
  sleep session's stages. A part is a point or an interval (Health Connect's "series" is
  an interval record whose parts are points). As in Health Connect, a part has its own
  times but no offsets: the record's offsets apply to it.
- **Facts by definition.** Every interval record has its ``duration_ms``, start to end. A
  measure may define more (a sleep session's total sleep time); they are computed from the
  record here, once, so every reader gets the same value.
- **extra.** Anything else the source sent about this measurement, as a JSON object.

Every measured field is optional unless the measure makes no sense without it; missing
is stored as missing.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from fitbot.errors import InvalidInput
from fitbot.utils import values as V
from fitbot.utils.schema import Field, check_fields, reject_unknown

POINT = "point"
INTERVAL = "interval"

ORIGIN_FIELDS = (
    Field("device_type", "text", "the kind of device that recorded it, e.g. a band or a ring"),
    Field("device_manufacturer", "text", "the device's manufacturer"),
    Field("device_model", "text", "the device's model"),
    Field("recording_method", "text", "how it was recorded, e.g. automatically or by hand"),
    Field("original_kind", "text", "the kind of the source's original record it was made from"),
    Field("original_id", "text", "the source's id for that original record"),
)
# Text fields that identify a record rather than name something: describe does not list
# their values, which would be one per record.
IDENTIFIER_FIELDS = ("original_id",)
DURATION = Field("duration_ms", "integer", "start to end", unit="ms")

Row = dict[str, Any]
Parts = dict[str, list[Row]]


@dataclass(frozen=True)
class Part:
    """A list of parts inside a record, such as a sleep session's stages."""

    name: str
    doc: str
    shape: str  # POINT or INTERVAL
    fields: tuple[Field, ...]
    within_record: bool = False  # every part's time lies within the record's interval
    no_overlap: bool = False  # interval parts do not overlap each other

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "doc": self.doc, "shape": self.shape,
                "within_record": self.within_record, "no_overlap": self.no_overlap,
                "fields": [f.describe() for f in self.fields]}


_OFFSET_DOC = ("the UTC offset where it happened, e.g. +05:30 or Z; the local time is "
               "stored only from this field, never read from a timestamp's own suffix")
_TIMES_DOC = {
    POINT: {"time": "when, ISO 8601 (required)", "time_offset": _OFFSET_DOC},
    INTERVAL: {"start_time": "when it started, ISO 8601 (required)", "start_offset": _OFFSET_DOC,
               "end_time": "when it ended, ISO 8601 (required)", "end_offset": _OFFSET_DOC},
}


@dataclass(frozen=True)
class Measure:
    name: str
    group: str
    doc: str
    shape: str  # POINT or INTERVAL
    fields: tuple[Field, ...]
    adopted_from: str  # the standard's definition this measure follows, e.g. a record class
    parts: tuple[Part, ...] = ()
    # Rules across fields, beyond each field's own: called with the checked row and parts;
    # raises InvalidInput when they break. ``rules_doc`` says what they require.
    rules: Callable[[Row, Parts], None] | None = None
    rules_doc: str = ""
    # Facts that follow from a record by definition, beyond its duration: ``fact_fields``
    # declares them, ``facts`` computes them from the checked row and parts.
    fact_fields: tuple[Field, ...] = ()
    facts: Callable[[Row, Parts], Row] | None = None

    def __post_init__(self) -> None:
        if not self.adopted_from.strip():
            raise ValueError(f"{self.name}: say which standard's definition it follows")
        if self.rules is not None and not self.rules_doc.strip():
            raise ValueError(f"{self.name}: say what its rules require")
        if bool(self.fact_fields) != (self.facts is not None):
            raise ValueError(f"{self.name}: declare the facts it computes, and compute them")
        if any(p.within_record for p in self.parts) and self.shape != INTERVAL:
            raise ValueError(f"{self.name}: parts within the record need an interval record")

    @property
    def stored_fields(self) -> tuple[Field, ...]:
        """Every field of the stored row besides time and bookkeeping: origin, the measure's
        own, and the facts that follow from it."""
        facts = ((DURATION,) if self.shape == INTERVAL else ()) + self.fact_fields
        return ORIGIN_FIELDS + self.fields + facts

    def describe(self) -> dict[str, Any]:
        out = {"name": self.name, "group": self.group, "doc": self.doc, "shape": self.shape,
               "adopted_from": self.adopted_from,
               "times": _TIMES_DOC[self.shape],
               "fields": [f.describe() for f in ORIGIN_FIELDS + self.fields],
               "facts": [f.describe() for f in self.stored_fields
                         if f not in ORIGIN_FIELDS + self.fields],
               "parts": [p.describe() for p in self.parts]}
        if self.rules_doc:
            out["rules"] = self.rules_doc
        return out


@dataclass(frozen=True)
class CheckedRecord:
    """A record as it is stored: its row, and its parts' rows by part name."""

    row: dict[str, Any]
    parts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def _time_names(shape: str) -> tuple[tuple[str, str, str], ...]:
    """(time, offset, local time) names for a shape."""
    if shape == POINT:
        return (("time", "time_offset", "time_local"),)
    return (("start_time", "start_offset", "start_local"), ("end_time", "end_offset", "end_local"))


def _time_keys(shape: str, with_offsets: bool) -> set[str]:
    return {name for time, offset, _ in _time_names(shape)
            for name in ((time, offset) if with_offsets else (time,))}


def _times(shape: str, item: dict[str, Any], where: str, with_offsets: bool) -> dict[str, Any]:
    """The stored time columns; for a record, also its offsets and the local times they
    imply. A part has no offsets of its own."""
    out: dict[str, Any] = {}
    for time_name, offset_name, local_name in _time_names(shape):
        if item.get(time_name) is None:
            raise InvalidInput("is required", f"{where}{time_name}")
        out[time_name] = V.format_time(V.parse_time(item[time_name], f"{where}{time_name}"))
        if not with_offsets:
            continue
        offset = item.get(offset_name)
        if offset is None:
            out[offset_name] = out[local_name] = None
        else:
            out[offset_name] = V.format_offset(V.parse_offset(offset, f"{where}{offset_name}"))
            out[local_name] = V.local_time(out[time_name], out[offset_name])
    if shape == INTERVAL and out["end_time"] <= out["start_time"]:
        raise InvalidInput("must be after start_time", f"{where}end_time")
    return out


def _check_parts(part: Part, items: Any, record: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise InvalidInput("must be a list", part.name)
    rows = []
    for index, item in enumerate(items):
        where = f"{part.name}[{index}]."
        if not isinstance(item, dict):
            raise InvalidInput("must be an object", f"{part.name}[{index}]")
        reject_unknown(item, _time_keys(part.shape, with_offsets=False)
                       | {f.name for f in part.fields}, f"a {part.name} item", where, _EXTRA_HINT)
        row = _times(part.shape, item, where, with_offsets=False)
        row.update(check_fields(part.fields, item, where))
        if part.within_record:
            first = row["time"] if part.shape == POINT else row["start_time"]
            last = row["time"] if part.shape == POINT else row["end_time"]
            if first < record["start_time"] or last > record["end_time"]:
                raise InvalidInput("must lie within the record's start_time and end_time",
                                   f"{part.name}[{index}]")
        rows.append(row)
    if part.no_overlap and part.shape == INTERVAL:
        ordered = sorted(rows, key=lambda r: r["start_time"])
        for before, after in zip(ordered, ordered[1:]):
            if after["start_time"] < before["end_time"]:
                raise InvalidInput(f"{part.name} must not overlap", part.name)
    return rows


_EXTRA_HINT = "anything else the source sent goes in the record's extra"


def check_record(measure: Measure, record: Any, extra_max_bytes: int,
                 extra_max_depth: int) -> CheckedRecord:
    """Validate one incoming record of ``measure``: the row to store, and its parts."""
    if not isinstance(record, dict):
        raise InvalidInput("each record must be a JSON object")
    reject_unknown(record, _time_keys(measure.shape, with_offsets=True) | {"source_id", "extra"}
                   | {f.name for f in ORIGIN_FIELDS + measure.fields}
                   | {p.name for p in measure.parts}, f"a {measure.name} record", "",
                   _EXTRA_HINT)
    source_id = record.get("source_id")
    if source_id is not None and (isinstance(source_id, bool) or not isinstance(source_id, (str, int))
                                  or str(source_id).strip() == ""):
        raise InvalidInput("must be the record's id in its source, or left out", "source_id")
    row: dict[str, Any] = {"source_id": None if source_id is None else str(source_id)}
    row.update(_times(measure.shape, record, "", with_offsets=True))
    row.update(check_fields(ORIGIN_FIELDS + measure.fields, record, ""))
    extra = record.get("extra")
    row["extra"] = "{}" if extra is None else V.check_json_object(
        extra, "extra", extra_max_bytes, extra_max_depth)
    parts = {p.name: _check_parts(p, record.get(p.name, []), row) for p in measure.parts}
    if measure.rules is not None:
        measure.rules(row, parts)
    row.update(facts_of(measure, row, parts))
    return CheckedRecord(row, parts)


def facts_of(measure: Measure, row: Row, parts: Parts) -> Row:
    """The facts that follow from a record by definition: its duration if it is an
    interval, and the measure's own. Computed when a record is written, and again over
    stored records when the data service starts, so a changed definition never leaves old
    and new rows disagreeing."""
    facts: Row = {}
    if measure.shape == INTERVAL:
        facts["duration_ms"] = V.duration_ms(row["start_time"], row["end_time"])
    if measure.facts is not None:
        facts.update(measure.facts(row, parts))
    return facts
