# The domain

What fitbot knows about health, and where each piece of that knowledge comes from. This
is a design for review: nothing here is built yet. See [principles.md](principles.md)
for the rules it follows.

## Two halves

The domain is fitbot's knowledge of health, in two halves that ship together in the
build and that the agent cannot change:

| Half | What | Form | Rule |
|---|---|---|---|
| **Facts** | what a measurement is, what makes one valid, what follows from it by definition | code in `lib/fitbot/domain/` | every name, unit, range and definition comes from a standard; nothing is fitbot's own preference |
| **Practice** | how a coach reads the facts and works with a person: what to look for, what to ask, how to respond | skills in `skills/` | guidance, not thresholds; general knowledge is cited as background, and anything about the person is learned from them and kept in the overlay |

The facts are safe to assume because they are true for everyone (a step count is a count
over an interval; total sleep time excludes time awake). The practice is where judgement
lives, so it is written for the agent to apply with the person, never as rules the code
enforces.

## Where the facts come from

fitbot adopts existing definitions rather than inventing them:

- **Android Health Connect** for the measures, their names, their time shape, their units
  and their valid ranges, the sleep stage types, and how a record says where it came
  from. It is broad, concrete and already the target many wearables
  map into.
- **IEEE 1752.1** (the open standard for sleep and physical-activity data) for the
  definition of total sleep time and of a main sleep.

Names are Health Connect's, written in lowercase with underscores (`resting_heart_rate`,
`heart_rate_variability_millis`).

## Every record

| Part | Meaning | From |
|---|---|---|
| time | a point (`time`) or an interval (`start_time`, `end_time`), in UTC; each of the record's times with its UTC offset when the source gives one, and the local time that implies | Health Connect: instantaneous, interval and series records keep the zone offset of each time; a record's parts have times only |
| origin | `source` (which integration), `source_id` (the source's own id for the record; optional), `device` (type, manufacturer, model), `recording_method`, the device and method in the source's own words | Health Connect `Metadata`: data origin, client record id, device, recording method |
| no date | a record has no calendar date: for an interval, which date it belongs to is a reader's choice | the local times are facts; the date is a choice |
| extra | anything else the source sent about this measurement | fitbot's sidecar (see Decisions, 3) |

## The measures

Adopted now: the measures at least one current source provides. Others are added the
same way, one definition each, when a source provides them (Health Connect's
`active_calories_burned`, `body_fat`, `heart_rate`, `skin_temperature` and
`body_temperature` are the likely next ones). Field names are Health Connect's, in
snake_case.

A value outside a measure's valid range is rejected. The range is not loosened for a
source: the integration leaves such a value out of the measure and keeps it in the
source's original record.

### Activity

| Measure | Shape | Fields | Unit | Valid range |
|---|---|---|---|---|
| `steps` | interval | `count` | steps | 1 - 1,000,000 |
| `distance` | interval | `distance` | m | 0 - 1,000,000 |
| `total_calories_burned` | interval | `energy`, activity and basal | kcal | 0 - 1,000,000 |
| `exercise_session` | interval | `activity_name` | | |

`activity_name` is the activity in the source's own words (Open mHealth's physical
activity names an activity the same way). No list of exercise types is imposed: nothing
in the core depends on one, and Health Connect's list would turn every sport it lacks
into "other workout". Health Connect's segments, laps, route, title, notes and perceived
exertion are added when a source provides them.

### Body

| Measure | Shape | Fields | Unit | Valid range |
|---|---|---|---|---|
| `weight` | point | `weight` | kg | 0 - 1,000 |
| `height` | point | `height` | m | 0 - 3 |

### Sleep

| Measure | Shape | Fields |
|---|---|---|
| `sleep_session` | interval | `stages`: a list of intervals within the session, not overlapping, each of one stage type; or `reported_<stage>_ms`, the source's time per stage when it has no intervals (Decisions 1); `is_main_sleep` when the source says (IEEE 1752.1) |

Stage types, from Health Connect: `unknown`, `awake`, `sleeping` (asleep, stage not
known), `out_of_bed`, `light`, `deep`, `rem`, `awake_in_bed`. The reported stage times
together are no longer than the session.

### Vitals

| Measure | Shape | Fields | Unit | Valid range |
|---|---|---|---|---|
| `resting_heart_rate` | point | `beats_per_minute` | bpm | 1 - 300 |
| `heart_rate_variability_rmssd` | point | `heart_rate_variability_millis` (RMSSD) | ms | 1 - 200 |
| `oxygen_saturation` | point | `percentage` | % | 0 - 100 |
| `respiratory_rate` | point | `rate` | /min | 0 - 1,000 |

### Strength training

What a person plans to train and what they did, set by set. These are not measures:
the person or the agent writes them, not a device, so they have no source and either
may edit them, and every write is logged. The names are the training vocabulary (NSCA
and ACSM usage), so they read the way people who train talk (Decisions, 2026-11-28).

| Table | What | Like |
|---|---|---|
| `program` | a training program: `name`, `goal`, `starts_on`, `ends_on` (local dates), `notes` | a program in a workout app |
| `workout` | a planned day of a program, in the program's rotation by `position` ("Push", "Day A"): `name`, `notes`; a workout may stand alone | Hevy's routine, Strong's template, wger's day |
| `exercise` | an exercise, in the person's words ("Bench press"), unique ignoring case: `name`, `unilateral` (done one side at a time; unknown until someone says), `notes` | Hevy's exercise template |
| `prescribed_set` | one planned set of a workout, or of a session's own plan: its `exercise`, `position`, `set_type`, `amrap`, the targets (`repetitions_`, `load_`, `rpe_` and `rir_min` and `_max`, `intensity_pct_1rm`), `duration_ms`, `distance`, `rest_ms`, `superset`, `notes` | Health Connect `PlannedExerciseStep` (a repetitions goal; weight, RPE and AMRAP targets), with ranges as in Hevy and wger |
| `training_session` | a session actually trained: `start_time`, `end_time` (empty while it is in progress), each with its offset and local time, the `workout` it followed and the device's `exercise_session` it was, if any, `rpe` for the whole session, `notes`; and its own plan, a copy of its workout's prescribed sets made when it starts, which may be changed for that day | Health Connect `ExerciseSessionRecord`; Hevy's and Strong's workout |
| `performed_set` | one set actually done: its `exercise`, `position`, `set_type`, `repetitions`, `load`, `rpe`, `rir`, `to_failure`, `side`, `duration_ms`, `distance`, `time`, `superset`, `notes` | Health Connect `ExerciseSegment` (an interval of one exercise, with its repetitions), and Hevy's and Strong's set |

Sets are flat, as Health Connect's segments are: each names its exercise and its
`position` in the workout or session, so the order of exercises is the order of their
first sets, and a superset is the sets that share a `superset` number. A prescribed set
of a unilateral exercise is planned per side.

| Field | Meaning | Unit | Valid range | From |
|---|---|---|---|---|
| `repetitions` | repetitions done in the set | | 0 - 10,000 | Health Connect segment repetitions |
| `repetitions_min`, `repetitions_max` | the planned repetitions; equal for an exact count | | 0 - 10,000 | Health Connect repetitions goal; the range from Hevy and wger |
| `amrap` | as many repetitions as possible: the repetitions are open, and the performed set records them | | | Health Connect AMRAP target |
| `load` | the external load: what is lifted besides the body (a bar, a dumbbell, a vest), negative for assistance (a band, a counterweight), 0 for bodyweight alone; so assisted and weighted versions of an exercise are one scale | kg | -1,000 - 1,000 | Health Connect weight target; Hevy `weight_kg`; FIT set weight |
| `load_min`, `load_max` | the planned load; equal for an exact load | kg | -1,000 - 1,000 | as `load` |
| `intensity_pct_1rm` | the planned load as a percentage of the person's one-repetition maximum, as the plan states it; fitbot does not turn it into kg | % | 0 - 200 | the usual way programs prescribe intensity (NSCA) |
| `rpe` | rating of perceived exertion: of a set, on the RIR-based scale; of a session, session RPE | | 0 - 10 | Zourdos et al. (2016) for a set; Foster et al. (2001), Borg CR10, for a session; Health Connect's RPE target is 0 - 10 |
| `rpe_min`, `rpe_max`, `rir_min`, `rir_max` | planned effort, as a range; equal for an exact target | | as `rpe`, `rir` | Health Connect RPE target; wger RIR configs |
| `rir` | repetitions in reserve | | 0 - 100 | the RIR scale (Zourdos et al., 2016); wger |
| `to_failure` | whether a performed set was taken to failure: an outcome, not a role | | | Hevy's failure set |
| `side` | `left` or `right`, for a unilateral exercise: each side's set is its own, with its own load, reps and time; empty for both sides at once | | | Health Connect's left- and right-arm segment types, as a field |
| `duration_ms` | a timed set (a hold) | ms | 0 - 86,400,000 | Health Connect segment times |
| `distance` | a set over a distance (a carry) | m | 0 - 1,000,000 | Health Connect distance; Hevy |
| `rest_ms` | the planned rest after the set | ms | 0 - 86,400,000 | Hevy, wger |
| `set_type` | the set's role: `warmup`, `working`, `top` (the heaviest set of the day), `backoff` (lighter sets after it), `drop` | | | Hevy's and wger's set types, in the training vocabulary ("working" for their "normal"); intensity techniques (rest-pause, cluster, myo-reps) are kept in notes |
| `time` | when the set was finished, if known (UTC) | | | a single time, where a Health Connect segment has a start and an end |

Every field is optional except a name, a set's exercise and position, and a session's
start: a set logged as "five at 100" is a set, and every target of a plan is optional.
The ranges catch unit mistakes; none is a judgement. Nothing is computed from sets (no
volume, no estimated maximum, no "hard" set): those are the agent's, until one earns its
place (principles, 4). `set_type` is coded because the UI, and a reader telling warm-ups
from working sets, depend on it (principles, 8). A plan has no versions: a session keeps
the plan it started with, and its performed sets, whatever the workout says later.

## Facts that follow by definition

These follow from the measures; each has a source. fitbot computes them from a record
when it is written and stores them with it (`duration_ms`, `total_sleep_ms`,
`unclassified_ms`), so every reader gets the same value from plain SQL; a source's own
total is never stored in their place. The data service recomputes them when it starts,
so a release that changes a definition updates old records too. What is not known stays
not known: a stage the source did not report is missing, not zero.

| Fact | Definition | From |
|---|---|---|
| session duration | a session's start to end (not time in bed: a session may include time out of bed) | Health Connect session interval |
| time per stage | the sum of a session's stage intervals of that type, else the source's reported time | Health Connect stages |
| unclassified time | the part of a session that no stage says was asleep or awake: gaps between stages, `unknown` stages, stages not reported | follows from the above |
| total sleep time | the time in the asleep stages (`sleeping`, `light`, `deep`, `rem`); given only when sleep is known: an asleep stage is reported, or the stages classify the whole session | IEEE 1752.1 total sleep time |
| a total over a period | the sum of interval records (steps, distance, calories) inside it | Health Connect aggregation |

Nothing else is computed: no main sleep unless the source says so, no "good" or "bad",
no load, no zones.

## What is not in the domain

- **Vendor scores and summaries**: WHOOP's recovery, strain, sleep performance, sleep need
  and its heart-rate zone times. None of the standards has them; they are each vendor's
  own model. They are kept, not modelled (see Decisions, 3), so the agent can still
  read them.
- **Judgements**: what is hard, short, low or unusual for a person, and what a pattern
  means. That is the practice half: skills.
- **Facts about the person** that no source measures (their sleep need, what they count
  as training, their goals): the agent learns them from the person and keeps them in the
  overlay.

## Skills

Skills are the practice half of the domain. They ship in the build and the agent cannot
edit them; it can add its own, or override one, in the overlay. A skill:

- reads only stable interfaces: the measures and facts above, through read-only SQL
  tables and `describe`, never fitbot's code;
- gives guidance, not thresholds: general knowledge (adults are advised at least seven
  hours of sleep) is background the agent can cite, not a rule to apply;
- learns about the person from the person: what to ask, what to observe, and to keep
  their answers in the overlay;
- never diagnoses;
- holds only what the model would not do on its own: how fitbot's data is read and
  what to keep where. General health and coaching knowledge is the model's already;
  each line of a skill is there because an evaluation showed it changes what the agent
  does.

## Decisions

1. **Sources that report time per stage, not stage intervals.** WHOOP sends a stage
   summary per sleep (time in bed, awake, light, deep, REM), not the intervals. A sleep
   session carries the source's reported time per stage when it has no stage intervals.
   It is what the source measured; fitbot does not invent intervals from it.
   fitbot does not work out sleep stages itself (for example from overnight heart rate):
   staging is an estimation model, not a fact by definition. If a source ever provides
   the raw signals, the agent may reason over them; a staging computation joins the core
   only once it has earned it (principles, 4).
2. **Skin temperature as an absolute value.** Health Connect's skin temperature is a
   change against the person's baseline; WHOOP's value is an absolute temperature.
   Recording one as the other would make the measure mean different things by source, so
   WHOOP's value stays with its original record (3) until a source sends changes, or an
   absolute form is adopted from a standard.
3. **Vendor data.** Each source's original record is kept verbatim, linked to the
   measures made from it. Nothing is lost, nothing vendor-specific shapes the model, and
   the agent can still read a vendor's own values (WHOOP's recovery score, strain, sleep
   performance, heart-rate zone times) there.
4. **Heart rate.** WHOOP's API has no heart rate over time, only resting heart rate (a
   measure), and averages, maximums and zone times per day and per workout (kept with the
   original record). When a source sends heart rate over time, Health Connect's
   `heart_rate` series is added for it: one sample per time, and a per-minute average is
   one sample per minute, with that noted on the record.
