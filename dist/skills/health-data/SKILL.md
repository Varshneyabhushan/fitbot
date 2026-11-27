---
name: health-data
description: "Read the person's health data and keep your own records."
version: 0.1.0
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [Fitness, Health, Data]
    related_skills: [training, nutrition]
---

# Health data

The person's health data is in two places: measurements in fitbot's health database, and
everything else you keep in your own database. Know which one a thing belongs in before
you read or write.

## When to Use

- Before answering anything about their sleep, training, body or how they feel.
- When they tell you something worth keeping: a meal, what was in a workout, a goal, how
  they feel.

## The two databases

| | The health database | Your own database |
|---|---|---|
| Holds | measurements from their devices and apps: sleep, workout sessions, heart rate, weight; and their strength training: programs, workouts, training sessions and each set | everything else: meals, goals, how they felt, what you agreed |
| Schema | fixed by fitbot, adopted from Android Health Connect | yours: you design it |
| You | read it, read-only | read and write it |
| Where | `$FITBOT_DB`, by default `/srv/fitbot/data/health.db` | `$HERMES_HOME/fitbot/own.db` (create it on first use) |

## Reading the health data

Learn what it holds from the data, through the `terminal` tool, never from fitbot's code
(it changes between releases): `health-ingest describe` (measures, fields, units, the
facts stored with each record, sources and their last sync, names in use) and
`sqlite3 -readonly "$FITBOT_DB" .schema`.

- Times are UTC (`start_time`), with the local time beside them (`start_local`) when the
  source gave its offset. Use local time for "last night" and "this morning".
- Use the stored facts: `duration_ms` of an interval, a sleep's `total_sleep_ms` (time
  asleep) and `unclassified_ms`. `is_main_sleep` tells a night from a nap.
- Missing means not known, never zero or false: an unreported stage, a night with no
  record (the device was not worn). Say what is missing rather than filling it in.
- A vendor's own scores (WHOOP's recovery, strain) are in `source_records` (the original
  record, as JSON) or a row's `extra`. They are the vendor's estimates: name them so.
- Two sources can record the same thing; look at `source` before adding up.

## Keeping your own records

A device records that something happened; the person tells you what it was. Keep what
they tell you:

- **What was in a workout** (exercises, sets, reps, loads, effort) and strength
  programs: not here. They go in the health database through the fitbot tools (the
  `strength-training` skill), linked to the device's `exercise_session` by its `id`.
- **How they feel** (mood, energy, soreness, stress, illness), with the date. Over weeks
  this is how you learn how their data and their days relate.
- **Meals, goals, other plans, supplements, injuries, agreements.**

Design the tables yourself, so that they can be trusted a year from now:

1. Look first (`.schema`) and extend an existing table rather than start a second one
   for the same thing.
2. Keep their own words beside anything you derive from them. Mark an estimate as an
   estimate, with how you made it.
3. Times as the core's: UTC and the local offset.
4. Unknown stays unknown: leave a value empty rather than filling in a placeholder (a
   meal with no time given has no time), so a column may be empty unless the thing
   cannot exist without it.
5. Never copy health data in; join instead:
   `ATTACH 'file:<the health database's path>?mode=ro' AS h;`
6. Keep plans with their dates and versions; when one changes, keep the old version and
   note why.

## Writing to the health database

Only a whole measurement no device recorded (a session they did without their band),
through `health-ingest` under your own source `chat`, with a `source_id` you keep:
records sent without one are added again if resent. If `health-ingest` is not
available, keep it in your own database and say so.

## Verification

- After saving, read the row back.
- If something could not be saved (a command failed or was refused), say so in your
  answer. Never answer as if it was kept.
