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
