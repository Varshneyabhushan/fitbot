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
  Health Connect. ``device_type``, ``device_manufacturer`` and ``device_model`` describe
  the device, and ``recording_method`` how the data was recorded, with Health Connect's
  vocabularies; "unknown" is stored as missing. The source itself is the writer's
  registered source, not part of the record.
- **Parts.** Some measures carry a list of parts that belong to the record: a sleep
  session's stages, a heart-rate record's samples (a "series" in Health Connect: an
  interval record with point parts), an exercise session's laps. As in Health Connect, a
  part has its own times but no offsets: the record's offsets apply to it.
- **extra.** Anything else the source sent about this measurement, as a JSON object.

Every measured field is optional unless the measure makes no sense without it; missing
is stored as missing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fitbot.errors import InvalidInput
from fitbot.utils import values as V
from fitbot.utils.schema import Field, check_fields, reject_unknown

POINT = "point"
INTERVAL = "interval"

# Health Connect, Device.TYPE_*. The last seven (from consumer_medical_device) need Health
# Connect's FEATURE_EXTENDED_DEVICE_TYPES and otherwise read as TYPE_UNKNOWN there.
DEVICE_TYPES = (
    "unknown", "watch", "phone", "scale", "ring", "head_mounted", "fitness_band",
    "chest_strap", "smart_display", "consumer_medical_device", "glasses", "hearable",
    "fitness_machine", "fitness_equipment", "portable_computer", "meter",
)
# Health Connect, Metadata.RECORDING_METHOD_*.
RECORDING_METHODS = ("unknown", "actively_recorded", "automatically_recorded", "manual_entry")

ORIGIN_FIELDS = (
    Field("device_type", "choice", "the kind of device that recorded it", choices=DEVICE_TYPES,
          missing=("unknown",)),
    Field("device_manufacturer", "text", "the device's manufacturer"),
    Field("device_model", "text", "the device's model"),
    Field("recording_method", "choice", "how it was recorded", choices=RECORDING_METHODS,
          missing=("unknown",)),
)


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


@dataclass(frozen=True)
class Measure:
    name: str
    group: str
    doc: str
    shape: str  # POINT or INTERVAL
    fields: tuple[Field, ...]
    adopted_from: str  # the standard's definition this measure follows, e.g. a record class
    parts: tuple[Part, ...] = ()

    def __post_init__(self) -> None:
        if not self.adopted_from.strip():
            raise ValueError(f"{self.name}: say which standard's definition it follows")
        if any(p.within_record for p in self.parts) and self.shape != INTERVAL:
            raise ValueError(f"{self.name}: parts within the record need an interval record")

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "group": self.group, "doc": self.doc, "shape": self.shape,
                "adopted_from": self.adopted_from,
                "fields": [f.describe() for f in ORIGIN_FIELDS + self.fields],
                "parts": [p.describe() for p in self.parts]}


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
    return CheckedRecord(row, parts)
