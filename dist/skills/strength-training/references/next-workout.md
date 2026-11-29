# Deciding today's training

1. **Their next workout.** When they ask for it, or for its link, decide today's plan
   then, not before. Read the program (`list_programs`, `get_program`), their current
   goal in their words (the program's `goal`, and what they have told you since),
   recent sessions (`list_sessions`: which workout is next, and whether one is in
   progress), and `exercise_history` for each exercise you consider. Choose the
   exercises, sets, reps, effort and rest for that goal and today, with the `training`
   skill. Suggest each load from what they did in comparable sets; the workout's loads
   are the template's, not today's. With no comparable history, leave the load out and
   say so. Note briefly in a set's notes why a target changed. Then `start_session`
   with the workout and `prescribed_sets`: the whole plan for the day, which they can
   edit in the app. The workout itself stays as it is. If a session is already in
   progress, don't start another: give its link, and change its plan with
   `update_session` only if nothing is logged yet or they ask. Tell them what you
   changed, which exercises have no history, and give the `url`.
2. **Progress.** Compare performed with prescribed (`get_session`) and look at
   `exercise_history` before changing loads. Progress from their numbers, not a
   template.
