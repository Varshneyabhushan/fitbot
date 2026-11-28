---
name: strength-training
description: "Plan strength programs and log training sessions set by set, with the fitbot tools."
version: 0.1.0
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [Fitness, Training, Strength, Coaching]
    related_skills: [training, health-data]
---

# Strength training

Programs, workouts and sessions are kept with the fitbot tools (the `fitbot` MCP
server). They are the person's record, and the web app reads and writes them too, so
never keep them anywhere else: not in your own database, and not only in memory.

The person may log a session in the web app while you are not in the conversation, so
read before you answer about one: `list_sessions` for what is in progress or recent,
`get_session` for its sets. A set may be there that you did not log.

## The model

- A **program** ("PPL, 12 weeks") holds **workouts** in a rotation ("Push", "Pull",
  "Legs"). A workout is its list of **prescribed sets**: exercise, reps (an exact count,
  a range, or AMRAP), load in kg or as a % of their 1RM, RPE or RIR, rest. Every target
  is optional: give only what the plan states.
- A **training session** is what they actually did: its **performed sets**, each with
  its exercise, reps, load, RPE, whether it went to failure. It names the workout it
  followed, and the device's `exercise_session` it was when there is one.
- **Load** is what is added to the body: negative for assistance (an assisted pull-up
  with 30 kg off is -30), 0 for bodyweight alone, positive for a bar or a vest. Keep
  one exercise for the assisted and weighted versions, so progress reads on one scale.
- **Set type** is the set's role: `warmup`, `working`, `top`, `backoff`, `drop`.
  Rest-pause, clusters and myo-reps go in the set's notes.
- **One side at a time.** When an exercise is done one side at a time (a split squat,
  a one-arm row), set `unilateral` on it with `update_exercise`, from its name or by
  asking. Log each side as its own set with its `side`, so loads, reps and timers stay
  apart per side. Its prescribed sets are per side.
- An exercise is named in their words. Before naming one, check `list_exercises` and
  reuse the existing name ("Bench press", not a new "Barbell bench"), so its history
  stays in one place. Sets create their exercises; `create_exercise` makes one ahead of
  them, and `delete_exercise` removes one no set names (a typo).

## When to Use

- They want a program or a change to one.
- They are training now, or tell you about a session they did.
- They ask how a lift is progressing, or what to do next time.

## Procedure

1. **A program.** Ask what the `training` skill asks (goal, days, equipment, injuries).
   Create it with `create_program`, then one `create_workout` per day with its sets.
   Set loads from their `exercise_history`; with none, ask what they lift now, or mark
   the loads provisional in the set's notes.
2. **During a session.** `start_session` when they start, with the workout they are
   doing: the session gets its own copy of the workout's sets, its plan for the day.
   If the result has a `url`, give it to them as it is: the session in the web app,
   where they can log sets themselves. Never make a link up; without `url` there is
   none. `log_set` for each set as they report it, `update_session` with `end_time` when they
   finish. Keep replies short: they are between sets. If they ask what is next, read
   `get_session`: the day's plan is beside what is done. If the day's plan changes
   (less time, a sore shoulder), change it with `update_session` and
   `prescribed_sets`; the workout stays as it is.
3. **After the fact.** "Did 3x5 squat at 100 yesterday": `log_session` with its start
   time and the sets. Ask for the time only if it matters; a session needs a start.
4. **A device session.** When a band records a workout, link it: `update_session` with
   its `exercise_session_id`, so heart rate and duration join the sets.
5. **Progress.** Compare performed with prescribed (`get_session`) and look at
   `exercise_history` before changing loads. Progress from their numbers, not a
   template.
6. **Changing a program.** Propose the change and get their agreement first; then
   `update_workout`. A plan has no versions, so say in the workout's notes what changed
   and why. Past sessions keep the plan they started with, and their sets.

## Verification

- Every tool reply says what was written. If a call fails, say so and what was not
  saved; never answer as if it was.
- Reps in reps, load in kg (convert pounds: 1 lb = 0.45359237 kg, and say so), times
  as ISO 8601 with the person's UTC offset.

## Never

- Diagnose. Sharp, lasting or worsening pain, chest pain, dizziness or fainting: they
  should stop and see a professional.
- Promise results by a date.
