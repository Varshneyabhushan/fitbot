# Deciding today's training

1. **Their next workout.** When they ask for it, or for its link, decide today's plan
   then, not before.
   - **Read** the program (`list_programs`, `get_program`), their current goal in their
     words (the program's `goal`, and what they have told you since), recent sessions
     (`list_sessions`: which workout is next, and whether one is in progress), and
     `exercise_history` for each exercise you consider.
   - **Know the goal.** The goal decides the exercises, the volume and how hard the sets
     are. If you cannot tell what it is now (no goal saved, or what they said since
     points elsewhere), ask in one question before planning. If they want to train now,
     plan from the goal you have, say which goal you assumed, and ask.
   - **Plan** the exercises, sets, reps, effort and rest for that goal and today, with
     the `training` skill. Suggest each load from what they did in comparable sets; the
     workout's loads are the template's, not today's. With no comparable history, leave
     the load out. Note briefly in a set's notes why a target changed.
   - **Start** the session: `start_session` with the workout and `prescribed_sets`, the
     whole plan for the day, which they can edit in the app. The workout itself stays as
     it is. If a session is already in progress, don't start another; change its plan
     with `update_session` only if nothing is logged yet or they ask.
   - **Reply** with all of these every time, even when they asked only for the link. It
     is a workout laid out, so a short list fits.
     - The `url`.
     - One or two lines on how today's plan serves their goal.
     - What differs from the saved workout: one line for each exercise you changed (its
       sets, warm-ups too, its reps or its load, from what to what, and why), or that
       nothing differs.
     - The rest times you set that the saved workout does not have.
     - Each exercise with no comparable history, by name, or that all have some. Where
       you kept the template's load for one, say it is the template's, not a load chosen
       for them.
     - Any other load you left blank, and why.
2. **A session started in the app.** When the app tells you they have just started a
   session from a saved workout, it holds a copy of the workout's sets: the template's
   loads, not today's. Plan the day as in 1 (read, know the goal, plan), for this
   session; do not start another. Then `update_session` with its `prescribed_sets`: the
   whole plan, the sets already logged kept as they were done, in the same exercises and
   order, so what they have done keeps its place. The app shows your plan within
   seconds, in place of the template's. Reply as in 1, without the `url` (they are in the
   app already), and briefly: they are about to lift. If you cannot plan it (no history
   and no goal), leave the plan as it is and say what you need to know.
3. **Progress.** Compare performed with prescribed (`get_session`) and look at
   `exercise_history` before changing loads. Progress from their numbers, not a
   template.
