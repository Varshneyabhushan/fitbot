"""WHOOP API v2 records -> fitbot measures, as docs/whoop.md sets out field by field.

Pure functions. Each kind of WHOOP record gives, for every measure it can produce, the
records it produces now (possibly none). A measure that gets no record from a newer
version of an original (a sleep rescored without a respiratory rate) is deleted by its
source_id, so a resend never leaves a stale value behind.

Values outside a measure's valid range are left out (they stay in the original); the
caller learns which, so it can report them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fitbot.domain.measures import MEASURES
from fitbot.domain.record import check_record
from fitbot.errors import InvalidInput

SOURCE = "whoop"
KJ_PER_KCAL = 4.184
# Generous for checking one record here; the service enforces the real limits.
_CHECK_JSON_BYTES = 1 << 20
_CHECK_JSON_DEPTH = 32

# The measures each kind of original can produce, with the WHOOP id they are keyed by.
PRODUCES = {
    "sleep": ("sleep_session", "respiratory_rate"),
    "recovery": ("resting_heart_rate", "heart_rate_variability_rmssd", "oxygen_saturation"),
    "cycle": ("total_calories_burned", "steps"),
    "workout": ("exercise_session", "distance"),
    "body_measurement": ("weight", "height"),
}


@dataclass
class Mapped:
    """What one WHOOP original becomes."""

    kind: str
    source_id: str  # the original's WHOOP id, and the source_id of what it produced
    records: dict[str, list[dict[str, Any]]]  # measure -> records (empty: none now)
    left_out: list[str] = field(default_factory=list)  # "measure.field: why"


def original_id(kind: str, record: dict[str, Any]) -> str:
    """WHOOP's id for an original: a recovery is identified by its sleep (as its webhooks
    are), the body measurement by when it was fetched."""
    if kind == "recovery":
        return str(record["sleep_id"])
    if kind == "body_measurement":
        return str(record["fetched_at"])
    return str(record["id"])


def _score(record: dict[str, Any]) -> dict[str, Any]:
    if record.get("score_state") not in (None, "SCORED"):
        return {}
    return record.get("score") or {}


def _origin(kind: str, oid: str) -> dict[str, Any]:
    return {"source_id": oid, "original_kind": kind, "original_id": oid}


def _interval(record: dict[str, Any]) -> dict[str, Any]:
    offset = record.get("timezone_offset")
    return {"start_time": record["start"], "end_time": record["end"],
            "start_offset": offset, "end_offset": offset}


def _point(time: str, offset: str | None) -> dict[str, Any]:
    return {"time": time, "time_offset": offset}


def _drop_none(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


def sleep(record: dict[str, Any]) -> Mapped:
    oid = original_id("sleep", record)
    score = _score(record)
    stages = score.get("stage_summary") or {}
    session = _drop_none({
        **_origin("sleep", oid), **_interval(record),
        "is_main_sleep": None if record.get("nap") is None else not record["nap"],
        "reported_awake_ms": stages.get("total_awake_time_milli"),
        "reported_light_ms": stages.get("total_light_sleep_time_milli"),
        "reported_deep_ms": stages.get("total_slow_wave_sleep_time_milli"),
        "reported_rem_ms": stages.get("total_rem_sleep_time_milli"),
        "reported_unknown_ms": stages.get("total_no_data_time_milli"),
    })
    rate = score.get("respiratory_rate")
    breathing = [] if rate is None else [{
        **_origin("sleep", oid), **_point(record["end"], record.get("timezone_offset")),
        "rate": rate}]
    return _checked("sleep", oid, {"sleep_session": [session], "respiratory_rate": breathing})


def recovery(record: dict[str, Any], its_sleep: dict[str, Any]) -> Mapped:
    """A recovery's readings, at the end of the sleep it was measured in."""
    oid = original_id("recovery", record)
    score = _score(record)
    at = _point(its_sleep["end"], its_sleep.get("timezone_offset"))
    base = {**_origin("recovery", oid), **at}
    rhr, hrv, spo2 = (score.get("resting_heart_rate"), score.get("hrv_rmssd_milli"),
                      score.get("spo2_percentage"))
    return _checked("recovery", oid, {
        "resting_heart_rate": [] if rhr is None else [{**base, "beats_per_minute": round(rhr)}],
        "heart_rate_variability_rmssd":
            [] if hrv is None else [{**base, "heart_rate_variability_millis": hrv}],
        "oxygen_saturation": [] if spo2 is None else [{**base, "percentage": spo2}],
    })


def cycle(record: dict[str, Any]) -> Mapped:
    """Total energy and steps over the cycle, once it has ended."""
    oid = original_id("cycle", record)
    if not record.get("end"):
        return Mapped("cycle", oid, {m: [] for m in PRODUCES["cycle"]})
    base = {**_origin("cycle", oid), **_interval(record)}
    kj = _score(record).get("kilojoule")
    steps = record.get("step_count")
    return _checked("cycle", oid, {
        "total_calories_burned": [] if kj is None else [{**base, "energy": kj / KJ_PER_KCAL}],
        "steps": [] if steps is None else [{**base, "count": steps}],
    })


def workout(record: dict[str, Any]) -> Mapped:
    oid = original_id("workout", record)
    base = {**_origin("workout", oid), **_interval(record)}
    meters = _score(record).get("distance_meter")
    return _checked("workout", oid, {
        "exercise_session": [_drop_none({**base, "activity_name": record.get("sport_name")})],
        "distance": [] if meters is None else [{**base, "distance": meters}],
    })


def body_measurement(record: dict[str, Any], offset: str | None) -> Mapped:
    """Weight and height at the time they were fetched (``record["fetched_at"]``)."""
    oid = original_id("body_measurement", record)
    base = {**_origin("body_measurement", oid), **_point(record["fetched_at"], offset)}
    kg, m = record.get("weight_kilogram"), record.get("height_meter")
    return _checked("body_measurement", oid, {
        "weight": [] if kg is None else [{**base, "weight": kg}],
        "height": [] if m is None else [{**base, "height": m}],
    })


def _checked(kind: str, oid: str, records: dict[str, list[dict[str, Any]]]) -> Mapped:
    """Keep only records the measure accepts; say why the others were left out."""
    kept: dict[str, list[dict[str, Any]]] = {}
    left_out = []
    for name, items in records.items():
        kept[name] = []
        for item in items:
            try:
                check_record(MEASURES[name], item, _CHECK_JSON_BYTES, _CHECK_JSON_DEPTH)
            except InvalidInput as exc:
                left_out.append(f"{name}.{exc.field or ''}: {exc.message}")
                continue
            kept[name].append(item)
    return Mapped(kind, oid, kept, left_out)
