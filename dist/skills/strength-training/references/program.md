# The long-term plan

1. **A program.** Ask what the `training` skill asks (goal, days, equipment,
   injuries). Create it with `create_program`, then one `create_workout` per day with
   its sets. Set loads from their `exercise_history`; with none, ask what they lift
   now, or mark the loads provisional in the set's notes.
2. **Changing a program.** Propose the change and get their agreement first; then
   `update_workout`. A plan has no versions, so say in the workout's notes what
   changed and why. Past sessions keep the plan they started with, and their sets.
