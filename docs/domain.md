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
  and their valid ranges, the sleep stage types, the exercise types, and how a record
  says where it came from. It is broad, concrete and already the target many wearables
  map into.
- **IEEE 1752.1** (the open standard for sleep and physical-activity data) for the
  definition of total sleep time and of a main sleep.

Names are Health Connect's, written in lowercase with underscores (`resting_heart_rate`,
`exercise_type = strength_training`).

## Every record

| Part | Meaning | From |
|---|---|---|
| time | a point (`time`) or an interval (`start_time`, `end_time`), in UTC; each of the record's times with its UTC offset when the source gives one, and the local time that implies | Health Connect: instantaneous, interval and series records keep the zone offset of each time; a record's parts have times only |
| origin | `source` (which integration), `source_id` (the source's own id for the record; optional), `device` (type, manufacturer, model), `recording_method` | Health Connect `Metadata`: data origin, client record id, `Device` (`watch`, `phone`, `scale`, `ring`, `fitness_band`, `chest_strap`, ...), recording method (`actively_recorded`, `automatically_recorded`, `manual_entry`); "unknown" is stored as missing |
| no date | a record has no calendar date: for an interval, which date it belongs to is a reader's choice | the local times are facts; the date is a choice |
| extra | anything else the source sent about this measurement | fitbot's sidecar (see Decisions, 3) |

## The measures

Adopted now: the measures at least one current source provides. Others are added the
same way, one definition each, when a source provides them.

### Activity

| Measure | Shape | Value | Unit | Valid range |
|---|---|---|---|---|
| `steps` | interval | count | steps | 1 - 1,000,000 |
| `distance` | interval | distance | m | 0 - 1,000,000 |
| `active_calories_burned` | interval | energy, excluding basal | kcal | 0 - 1,000,000 |
| `total_calories_burned` | interval | energy, including basal | kcal | 0 - 1,000,000 |
| `exercise_session` | interval | `exercise_type`, optional `title`, `notes`, `segments`, `laps`, `rate_of_perceived_exertion` (0-10) | | |

`exercise_type` is one of Health Connect's 61 exercise types (`running`, `strength_training`,
`weightlifting`, `badminton`, `walking`, `yoga`, ...); a type that does not map is
`other_workout`, as in Health Connect. A segment has its own type, repetitions, weight
and set index; a lap has a length.

### Body

| Measure | Shape | Value | Unit | Valid range |
|---|---|---|---|---|
| `weight` | point | weight | kg | 0 - 1,000 |
| `height` | point | height | m | 0 - 3 |
| `body_fat` | point | percentage | % | 0 - 100 |

### Sleep

| Measure | Shape | Value |
|---|---|---|
| `sleep_session` | interval | a list of stages, each an interval within the session, not overlapping |

Stage types, from Health Connect: `unknown`, `awake`, `sleeping` (asleep, stage not
known), `out_of_bed`, `light`, `deep`, `rem`, `awake_in_bed`.

### Vitals

| Measure | Shape | Value | Unit | Valid range |
|---|---|---|---|---|
| `heart_rate` | series | samples of (time, beats per minute) | bpm | 1 - 300 |
| `resting_heart_rate` | point | beats per minute | bpm | 1 - 300 |
| `heart_rate_variability_rmssd` | point | RMSSD | ms | 1 - 200 |
| `oxygen_saturation` | point | percentage | % | 0 - 100 |
| `respiratory_rate` | point | breaths per minute | /min | 0 - 1,000 |
| `skin_temperature` | interval | deltas (time, change) against an optional baseline, and a measurement location (`finger`, `toe`, `wrist`, `unknown`) | °C | delta -30 - 30; baseline 0 - 100 |
| `body_temperature` | point | temperature, and a measurement location | °C | 0 - 100 |

## Facts that follow by definition

These follow from the measures; each has a source. A reader computes them from the
measures rather than trusting a separately stored total:

| Fact | Definition | From |
|---|---|---|
| total sleep time | the time in a sleep session's sleep stages (`sleeping`, `light`, `deep`, `rem`): the time after sleep onset less the time awake | IEEE 1752.1 total sleep time |
| time in bed | a sleep session's start to end | Health Connect session interval |
| time per stage | the sum of a session's stage intervals of that type | Health Connect stages |
| a total over a period | the sum of interval records (steps, distance, calories) inside it | Health Connect aggregation |
| a session's duration | its start to end | Health Connect session interval |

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
  views and `describe`, never fitbot's code;
- gives guidance, not thresholds: general knowledge (adults are advised at least seven
  hours of sleep) is background the agent can cite, not a rule to apply;
- learns about the person from the person: what to ask, what to observe, and to keep
  their answers in the overlay;
- never diagnoses.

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
   original record). A source that sends heart rate over time maps to the `heart_rate`
   series: one sample per time, and a per-minute average is one sample per minute, with
   that noted on the record.
