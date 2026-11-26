"""Sleep: the sleep session, and the facts that follow from it by definition.

A sleep session follows Health Connect's SleepSessionRecord: an interval with stages, each
an interval inside the session, not overlapping, of one of Health Connect's stage types.

A source that reports its time per stage but not the stage intervals (WHOOP does) gives
those times in the ``reported_<stage>_ms`` fields, one per stage type; fitbot does not
invent intervals from them. When a session has both, the intervals are the finer fact and
are used. Whether the session is the person's main sleep or a nap is recorded when the
source says so (IEEE 1752.1's ``is_main_sleep``), never inferred.

What is not known stays not known: a stage the source did not report is missing, not zero,
and time no stage classifies is reported as unclassified, never counted as sleep or as
waking.

fitbot does not work out sleep stages itself: staging is an estimation model, not a fact
by definition (docs/domain.md, Decisions 1).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from fitbot.domain.record import INTERVAL, Measure, Part
from fitbot.errors import InvalidInput
from fitbot.utils import values as V
from fitbot.utils.schema import Field

GROUP = "sleep"

# Health Connect, SleepSessionRecord.STAGE_TYPE_*.
STAGE_TYPES = ("unknown", "awake", "sleeping", "out_of_bed", "light", "deep", "rem",
               "awake_in_bed")
# The stages that are sleep (IEEE 1752.1: total sleep time is the time after sleep onset
# less the time awake). Health Connect's "unknown" is "unspecified or unknown if the user
# is sleeping", so it says nothing either way: it counts as unclassified.
ASLEEP_STAGES = ("sleeping", "light", "deep", "rem")
CLASSIFIED_STAGES = tuple(s for s in STAGE_TYPES if s != "unknown")


def _reported(stage: str) -> Field:
    # No upper bound of its own: the stages together cannot exceed the session.
    return Field(f"reported_{stage}_ms", "integer",
                 f"time in the {stage} stage, as the source reports it", unit="ms", low=0)


def _ms(start: str, end: str) -> int:
    return V.duration_ms(start, end)


def session_duration_ms(row: Mapping[str, Any]) -> int:
    """The session's start to end."""
    return _ms(row["start_time"], row["end_time"])


def _facts(row: Mapping[str, Any], parts: Mapping[str, Any]) -> dict[str, Any]:
    times = stage_times(row, parts["stages"])
    return {"total_sleep_ms": times.total_sleep_ms, "unclassified_ms": times.unclassified_ms}


def check_session(row: Mapping[str, Any], parts: Mapping[str, Any]) -> None:
    """The reported stage times together cannot be longer than the session: the stages
    are mutually exclusive parts of it."""
    reported = [row.get(f"reported_{s}_ms") for s in STAGE_TYPES]
    total = sum(ms for ms in reported if ms is not None)
    if total > session_duration_ms(row):
        raise InvalidInput("the reported stage times together are longer than the session",
                           "reported_*_ms")


SLEEP_SESSION = Measure(
    "sleep_session", GROUP, "One sleep, a night's or a nap, with its stages.", INTERVAL,
    (Field("is_main_sleep", "boolean",
           "true for the main sleep, false for a nap; missing if the source does not say"),
     *(_reported(stage) for stage in STAGE_TYPES)),
    parts=(Part("stages", "the stages of the sleep", INTERVAL,
                (Field("stage", "choice", "the stage", required=True, choices=STAGE_TYPES),),
                within_record=True, no_overlap=True),),
    adopted_from="Health Connect SleepSessionRecord; is_main_sleep from IEEE 1752.1 sleep episode",
    rules=check_session,
    rules_doc="the reported_<stage>_ms times together are no longer than the session",
    fact_fields=(
        Field("total_sleep_ms", "integer", "IEEE 1752.1 total sleep time: time in the asleep "
              "stages; missing when sleep is not known", unit="ms"),
        Field("unclassified_ms", "integer", "time no stage says was asleep or awake", unit="ms"),
    ),
    facts=lambda row, parts: _facts(row, parts),
)

MEASURES = (SLEEP_SESSION,)


@dataclass(frozen=True)
class StageTimes:
    """What a session says about its stages."""

    per_stage_ms: dict[str, int | None]  # None: the source did not report that stage
    unclassified_ms: int  # time no stage says was asleep or awake
    total_sleep_ms: int | None  # IEEE 1752.1 total sleep time; None when sleep is not known


def stage_times(row: Mapping[str, Any], stages: Iterable[Mapping[str, Any]]) -> StageTimes:
    """Time per stage, from the stage intervals, else from the source's reported times.

    Total sleep time is the time in the asleep stages, given only when sleep is known:
    when some asleep stage is reported, or when the stages classify the whole session (all
    of it awake, say). Otherwise it is None, never zero by default.
    """
    stages = list(stages)
    duration = session_duration_ms(row)
    if stages:
        per_stage: dict[str, int | None] = dict.fromkeys(STAGE_TYPES, 0)
        for s in stages:
            per_stage[s["stage"]] += _ms(s["start_time"], s["end_time"])
        asleep_known = any(s["stage"] in ASLEEP_STAGES for s in stages)
    else:
        per_stage = {s: row.get(f"reported_{s}_ms") for s in STAGE_TYPES}
        # A reported zero is known; only a stage left out is not.
        asleep_known = any(per_stage[s] is not None for s in ASLEEP_STAGES)
    classified = sum(per_stage[s] or 0 for s in CLASSIFIED_STAGES)
    unclassified = duration - classified
    if asleep_known or (classified and unclassified == 0):
        total = sum(per_stage[s] or 0 for s in ASLEEP_STAGES)
    else:
        total = None
    return StageTimes(per_stage, unclassified, total)
