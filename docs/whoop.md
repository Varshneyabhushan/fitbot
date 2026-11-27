# WHOOP: how its records become measures

WHOOP fits fitbot's model, not the other way round. What WHOOP measures goes into the
measures in [domain.md](domain.md); everything else stays in WHOOP's original record,
which is kept verbatim (`source_records`, by kind and WHOOP's id), so nothing is lost and
a mapping can be redone over the originals.

The facts below were checked against a real deployment's WHOOP history (240 sleeps,
221 recoveries, 228 cycles, 328 workouts), not only against WHOOP's documentation.

## Every record

| Our field | From WHOOP | Notes |
|---|---|---|
| `source` | `whoop` | |
| `start_time`, `end_time` / `time` | `start`, `end` | UTC, as sent |
| `start_offset`, `end_offset` / `time_offset` | `timezone_offset` (`+05:30`) | WHOOP gives one offset per record; it is used for both times |
| `source_id` | the record's WHOOP id | per measure, see below |
| `original_kind`, `original_id` | the kind and id of the WHOOP record it came from | |
| device and recording method | left empty | WHOOP's API does not say; nothing is guessed |

A record without a score (`score_state` not `SCORED`, `score` null) keeps its times and
gives nothing from its score. An open cycle (no `end` yet) writes nothing until it ends.

## Sleep (`/v2/activity/sleep`, kind `sleep`)

| Our measure and field | From WHOOP |
|---|---|
| `sleep_session`, `source_id` | `id` |
| `is_main_sleep` | not `nap` |
| `reported_awake_ms` | `score.stage_summary.total_awake_time_milli` |
| `reported_light_ms` | `total_light_sleep_time_milli` |
| `reported_deep_ms` | `total_slow_wave_sleep_time_milli` |
| `reported_rem_ms` | `total_rem_sleep_time_milli` |
| `reported_unknown_ms` | `total_no_data_time_milli` (see choice 2) |
| `respiratory_rate.rate`, at the sleep's end, `source_id` = the sleep's `id` | `score.respiratory_rate` (see choice 3) |

Stays in the original: `total_in_bed_time_milli` (it equals start to end, our
`duration_ms`, in every record checked), sleep performance, consistency and efficiency,
sleep need and its parts, sleep cycle count, disturbance count, `cycle_id`.

## Recovery (`/v2/recovery`, kind `recovery`, id `sleep_id`)

A recovery is measured during its sleep and has no time of its own (choice 1).

| Our measure and field | From WHOOP |
|---|---|
| `resting_heart_rate.beats_per_minute` | `score.resting_heart_rate` |
| `heart_rate_variability_rmssd.heart_rate_variability_millis` | `score.hrv_rmssd_milli` |
| `oxygen_saturation.percentage` | `score.spo2_percentage` (missing on some mornings) |

Each at the end of the recovery's sleep, with `source_id` = `sleep_id`.

Stays in the original: recovery score, `user_calibrating`, skin temperature (domain.md,
Decisions 2), `cycle_id`.

## Cycle (`/v2/cycle`, kind `cycle`)

A cycle runs from one sleep's start to the next (about 24 hours).

| Our measure and field | From WHOOP |
|---|---|
| `total_calories_burned.energy`, over the cycle, `source_id` = `id` | `score.kilojoule` ÷ 4.184 (kcal); it includes resting energy: the median cycle is 8,869 kJ, about 2,120 kcal |
| `steps.count`, over the cycle, `source_id` = `id` | `step_count`; a count of 0 is not written (Health Connect requires at least 1) |

Stays in the original: day strain, average and maximum heart rate.

## Workout (`/v2/activity/workout`, kind `workout`)

| Our measure and field | From WHOOP |
|---|---|
| `exercise_session`, `source_id` = `id` | `start`, `end` |
| `activity_name` | `sport_name`, as WHOOP writes it |
| `distance.distance`, over the workout, `source_id` = `id` | `score.distance_meter`, when WHOOP has it (5 of 328 workouts) |

Stays in the original: strain, average and maximum heart rate, heart-rate zone times,
energy (choice 4), percent recorded, altitude, `sport_id`.

## Body measurement (`/v2/user/measurement/body`, kind `body_measurement`)

| Our measure and field | From WHOOP |
|---|---|
| `weight.weight` | `weight_kilogram` |
| `height.height` | `height_meter` |

Fetched daily and written only when a value changes, at the time it was fetched
(choice 5), with `source_id` = that time.

Stays in the original: maximum heart rate.

## Not kept

The profile (name and email) is read only at sign-in, to check the account is the same
one, and is not stored.

## Decided

1. **A recovery's readings are taken at the end of its sleep.** WHOOP measures them
   during the sleep and gives no time; its `created_at` and `updated_at` are when it
   computed them, up to 30 hours later. Every recovery's sleep is held.
2. **WHOOP's "no data" time is the `unknown` stage.** Health Connect's `unknown` means
   not known whether asleep, so it counts as unclassified, never as sleep. With it, a
   sleep's stages add up to the whole session, as they do in every record checked. It
   is non-zero in 2 of 240 sleeps.
3. **Respiratory rate is a reading at the sleep's end**, like the recovery's readings.
4. **Workout energy stays in the original, linked from the session.** It includes
   resting energy (the slowest walks are about 335 kJ an hour, the whole-day resting
   rate), so it is part of the cycle's total; written as a measure, any sum would count
   it twice. It is one join away:

   ```sql
   SELECT e.start_local, e.activity_name,
          json_extract(o.body, '$.score.kilojoule') / 4.184 AS kcal
   FROM exercise_session e
   JOIN source_records o ON o.source = e.source AND o.kind = e.original_kind
                        AND o.source_id = e.original_id;
   ```

5. **Weight and height take the time they were fetched**, because WHOOP gives none, and
   are written only when they change, so polling never invents new weigh-ins.
6. **A value outside its measure's valid range is not written as a measure**; it stays
   in the original, and the sync reports how many were left out.
