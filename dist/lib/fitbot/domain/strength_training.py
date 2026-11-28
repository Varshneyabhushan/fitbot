"""Strength training: programs, workouts and exercises, and the sets planned and done.

Named in the training vocabulary (NSCA and ACSM usage), so the names say what they mean
to someone who trains; docs/domain.md maps each field to Health Connect's planned
exercise step and exercise segment, and to the workout apps.

- A ``program`` holds ``workout``s, in its rotation by ``position``; a workout may stand
  alone. A workout's plan is its list of ``prescribed_set``s.
- A session started from a workout gets its own copy of the workout's prescribed sets,
  which may then be changed for that day; changing the workout later leaves it alone.
- A ``training_session`` is what was actually trained, set by set: its
  ``performed_set``s. It may say which workout it followed and which device session
  (``exercise_session``) it was.
- Sets are flat, as Health Connect's segments are: each names its exercise and its
  position. A superset is the sets that share a ``superset`` number.
- An exercise is named in the person's words; no list of exercises is imposed. One done
  a side at a time is ``unilateral``, and each side's set is its own, with its ``side``.

These are facts the person reports, not measurements from a source, so they have no
source. Every field is optional except a name, a set's exercise, and a session's
start. The ranges catch unit mistakes; none of them is a judgement. Nothing is computed
from the sets: no volume, no estimated maximum, no "hard" set.
"""

from __future__ import annotations

from typing import Any

from fitbot.errors import FitbotError, InvalidInput
from fitbot.utils import values as V
from fitbot.utils.schema import Field, check_fields, reject_unknown

# A set's role in the workout, in the training vocabulary: warm-ups, the working sets,
# a top set and its back-off sets, drop sets (Hevy's and wger's types, with "working" for
# their "normal"). Coded because a reader, and the UI, must tell a warm-up from the sets
# the plan is about. Going to failure is an outcome, not a role: ``to_failure``.
# Intensity techniques (rest-pause, cluster, myo-reps) are kept in notes.
SET_TYPES = ("warmup", "working", "top", "backoff", "drop")

# Sanity limits only. A day is the longest a set, a hold or a rest can be.
_DAY_MS = 86_400_000


class NotFound(FitbotError):
    """The program, workout, exercise, session or set named by its id does not exist."""

    code = "not_found"


class InUse(FitbotError):
    """The row is still named by others (an exercise by its sets), so deleting it would
    delete them too."""

    code = "in_use"


NOTES = Field("notes", "text", "anything else, in the person's words")
NAME = Field("name", "text", "its name, in the person's words", required=True)

PROGRAM_FIELDS = (
    NAME,
    Field("goal", "text", "what the program is for, in the person's words"),
    Field("starts_on", "date", "the local date it starts"),
    Field("ends_on", "date", "the local date it ends"),
    NOTES,
)

WORKOUT_FIELDS = (
    Field("program_id", "integer", "the program it belongs to; none if it stands alone"),
    Field("position", "integer", "its place in the program's rotation, from 1", low=1,
          high=10_000),
    NAME,
    NOTES,
)

EXERCISE_FIELDS = (
    NAME,
    Field("unilateral", "boolean", "whether it is done one side at a time, so each side's "
          "sets are logged apart; unknown until someone says"),
    NOTES,
)
SIDES = ("left", "right")

# What one set is, planned or done.
EXERCISE = Field("exercise", "text", "the exercise, in the person's words", required=True)
POSITION = Field("position", "integer", "its place among the sets, from 1", low=1,
                 high=10_000)
SET_TYPE = Field("set_type", "choice", "its role: warmup, working, top, backoff or drop",
                 choices=SET_TYPES)
# Load is what is added to the body's own weight, so assisted and weighted versions of
# one exercise are one scale: -30 is 30 kg of assistance, 0 bodyweight alone, +10 a vest.
_LOAD_DOC = ("the external load: what is lifted besides the body (a bar, a dumbbell, a "
             "vest), negative for assistance (a band, a counterweight), 0 for bodyweight "
             "alone")
_LOAD_LIMIT = 1_000
_RPE_DOC = "rating of perceived exertion for the set, 0-10 (the RIR-based scale, Zourdos et al. 2016)"
LOAD = Field("load", "number", _LOAD_DOC, unit="kg", low=-_LOAD_LIMIT, high=_LOAD_LIMIT)
RPE = Field("rpe", "number", _RPE_DOC, low=0, high=10)
RIR = Field("rir", "number", "repetitions in reserve", low=0, high=100)
DURATION = Field("duration_ms", "integer", "how long the set lasts, for a timed set",
                 unit="ms", low=0, high=_DAY_MS)
DISTANCE = Field("distance", "number", "how far, for a set over a distance", unit="m",
                 low=0, high=1_000_000)
SUPERSET = Field("superset", "integer", "sets that share this number are one superset",
                 low=1, high=10_000)

# A target is a range: the least and the most, equal for an exact value. Every target is
# optional, and any of them may be given alone.
RANGES = (("repetitions_min", "repetitions_max"), ("load_min", "load_max"),
          ("rpe_min", "rpe_max"), ("rir_min", "rir_max"))

PRESCRIBED_SET_FIELDS = (
    EXERCISE, POSITION, SET_TYPE,
    Field("amrap", "boolean", "as many repetitions as possible: the repetitions are open, "
          "and the performed set records what was done"),
    Field("repetitions_min", "integer", "the fewest repetitions planned", low=0,
          high=10_000),
    Field("repetitions_max", "integer", "the most repetitions planned; equal to the "
          "fewest for an exact count", low=0, high=10_000),
    Field("load_min", "number", "the least load planned; " + _LOAD_DOC, unit="kg",
          low=-_LOAD_LIMIT, high=_LOAD_LIMIT),
    Field("load_max", "number", "the most load planned; equal to the least for an exact "
          "load", unit="kg", low=-_LOAD_LIMIT, high=_LOAD_LIMIT),
    Field("intensity_pct_1rm", "number", "the load as a percentage of the person's "
          "one-repetition maximum, as the plan states it", unit="%", low=0, high=200),
    Field("rpe_min", "number", "the least effort planned; " + _RPE_DOC, low=0, high=10),
    Field("rpe_max", "number", "the most effort planned", low=0, high=10),
    Field("rir_min", "number", "the fewest repetitions in reserve planned", low=0, high=100),
    Field("rir_max", "number", "the most repetitions in reserve planned", low=0, high=100),
    DURATION, DISTANCE,
    Field("rest_ms", "integer", "the rest planned after the set", unit="ms", low=0,
          high=_DAY_MS),
    SUPERSET, NOTES,
)

PERFORMED_SET_FIELDS = (
    EXERCISE, POSITION, SET_TYPE,
    Field("repetitions", "integer", "the repetitions done", low=0, high=10_000),
    LOAD, RPE, RIR,
    Field("to_failure", "boolean", "whether the set was taken to failure"),
    Field("side", "choice", "the side, for an exercise done one side at a time",
          choices=SIDES),
    DURATION, DISTANCE, SUPERSET, NOTES,
)
# A performed set's time, when it was finished, is checked as a time, not as a field:
# UTC, with no offset of its own (the session's applies), as a Health Connect segment's.
SET_TIME = "time"

SESSION_TIMES = (("start_time", "start_offset", "start_local"),
                 ("end_time", "end_offset", "end_local"))
SESSION_FIELDS = (
    Field("workout_id", "integer", "the workout it followed, if any"),
    Field("exercise_session_id", "integer", "the device's exercise_session it was, if any"),
    Field("rpe", "number", "rating of perceived exertion for the whole session, 0-10 "
          "(session RPE, Foster et al. 2001, on the Borg CR10 scale)", low=0, high=10),
    NOTES,
)

# Every stored column of each table besides id, written_by and written_at, in order. A
# set stores its exercise by id.
TABLES: dict[str, tuple[str, ...]] = {
    "program": tuple(f.name for f in PROGRAM_FIELDS),
    "workout": tuple(f.name for f in WORKOUT_FIELDS),
    "exercise": tuple(f.name for f in EXERCISE_FIELDS),
    "prescribed_set": ("workout_id", "training_session_id", "exercise_id")
    + tuple(f.name for f in PRESCRIBED_SET_FIELDS if f is not EXERCISE),
    "training_session": tuple(n for names in SESSION_TIMES for n in names)
    + tuple(f.name for f in SESSION_FIELDS),
    "performed_set": ("training_session_id", "exercise_id")
    + tuple(f.name for f in PERFORMED_SET_FIELDS if f is not EXERCISE) + (SET_TIME,),
}

Row = dict[str, Any]


def _object(item: Any, where: str) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise InvalidInput("must be a JSON object", where.rstrip(".") or None)
    return item


def _named(row: Row, name: str) -> Row:
    """Names are compared ignoring case and surrounding space, so they are stored without
    it."""
    if row.get(name) is not None:
        row[name] = row[name].strip()
    return row


def check_program(item: Any) -> Row:
    item = _object(item, "")
    reject_unknown(item, [f.name for f in PROGRAM_FIELDS], "a program", "")
    row = _named(check_fields(PROGRAM_FIELDS, item, ""), "name")
    if row["starts_on"] and row["ends_on"] and row["ends_on"] < row["starts_on"]:
        raise InvalidInput("must not be before starts_on", "ends_on")
    return row


def check_workout(item: Any) -> Row:
    item = _object(item, "")
    reject_unknown(item, [f.name for f in WORKOUT_FIELDS], "a workout", "")
    return _named(check_fields(WORKOUT_FIELDS, item, ""), "name")


def check_exercise(item: Any) -> Row:
    item = _object(item, "")
    reject_unknown(item, [f.name for f in EXERCISE_FIELDS], "an exercise", "")
    return _named(check_fields(EXERCISE_FIELDS, item, ""), "name")


def check_prescribed_set(item: Any, where: str = "") -> Row:
    item = _object(item, where)
    reject_unknown(item, [f.name for f in PRESCRIBED_SET_FIELDS], "a prescribed set", where)
    row = _named(check_fields(PRESCRIBED_SET_FIELDS, item, where), "exercise")
    for least, most in RANGES:
        if row[least] is not None and row[most] is not None and row[most] < row[least]:
            raise InvalidInput(f"must not be below {least}", f"{where}{most}")
    return row


def check_performed_set(item: Any, where: str = "") -> Row:
    item = _object(item, where)
    reject_unknown(item, [f.name for f in PERFORMED_SET_FIELDS] + [SET_TIME],
                   "a performed set", where)
    row = _named(check_fields(PERFORMED_SET_FIELDS, item, where), "exercise")
    time = item.get(SET_TIME)
    row[SET_TIME] = None if time is None else V.format_time(
        V.parse_time(time, f"{where}{SET_TIME}"))
    return row


def check_session(item: Any) -> Row:
    """A session's times and fields. The start is required; the end is missing while the
    session is in progress. Each time may carry its UTC offset, and the local time that
    implies is stored with it, as for every record (domain/record.py)."""
    item = _object(item, "")
    reject_unknown(item, [n for names in SESSION_TIMES for n in names[:2]]
                   + [f.name for f in SESSION_FIELDS], "a training session", "")
    row: Row = {}
    for time_name, offset_name, local_name in SESSION_TIMES:
        time, offset = item.get(time_name), item.get(offset_name)
        if time is None:
            if time_name == "start_time":
                raise InvalidInput("is required", time_name)
            if offset is not None:
                raise InvalidInput("needs end_time", offset_name)
            row[time_name] = row[offset_name] = row[local_name] = None
            continue
        row[time_name] = V.format_time(V.parse_time(time, time_name))
        if offset is None:
            row[offset_name] = row[local_name] = None
        else:
            row[offset_name] = V.format_offset(V.parse_offset(offset, offset_name))
            row[local_name] = V.local_time(row[time_name], row[offset_name])
    if row["end_time"] is not None and row["end_time"] <= row["start_time"]:
        raise InvalidInput("must be after start_time", "end_time")
    row.update(check_fields(SESSION_FIELDS, item, ""))
    return row
