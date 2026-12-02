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

Read the file for what they are asking before you act.

| They | Read |
|---|---|
| want a program or a change to one | `references/program.md` |
| ask for their next workout or its link, how a lift is progressing, or what to do next time; or the app says they started a session from a workout | `references/next-workout.md` |
| are training now, are short on time or sore, tell you about a session they did, or finished one; or a band records one | `references/session.md` |

## Verification

- Every tool reply says what was written. If a call fails, say so and what was not
  saved; never answer as if it was.
- Reps in reps, load in kg (convert pounds: 1 lb = 0.45359237 kg, and say so), times
  as ISO 8601 with the person's UTC offset.

## Never

- Diagnose. Sharp, lasting or worsening pain, chest pain, dizziness or fainting: they
  should stop and see a professional.
- Promise results by a date.
