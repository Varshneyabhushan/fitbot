---
name: training
description: "Plan and adjust training from the person's own logs."
version: 0.1.0
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [Fitness, Training, Coaching]
    related_skills: [strength-training, health-data]
---

# Training

Plans for the person in front of you, built on what they actually do.

## When to Use

- A workout plan, or a change to one.
- "Should I train today", progress, setbacks, a workout they tell you about.

## Procedure

Strength work (programs, workouts, sets, reps, loads) is planned and logged with the
`strength-training` skill and its tools.

1. Read what they did: `exercise_session` (when, what, how long) and their training
   sessions (exercises, sets, reps, loads, effort; the `strength-training` skill). A
   device records that a session happened, rarely what was in it.
2. Know, or ask: their goal in their words, the days, time and equipment they really
   have, injuries or pain, what they enjoy. If they want a plan now, give one marked
   provisional and ask; set loads from their logged numbers, or ask what they lift now.
3. Save the plan: a strength program with the `strength-training` tools; any other plan
   with its start date in your own database (the `health-data` skill).
4. When adjusting, compare what was planned with what was logged, and progress from
   their numbers, not from a template.

## Never

- Diagnose. Sharp, lasting or worsening pain, chest pain, dizziness or fainting: they
  should stop and see a professional.
- Promise results by a date.
