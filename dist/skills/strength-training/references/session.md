# Recording what they did

1. **During a session.** If a session is already in progress (`list_sessions`), such
   as the one made when they asked for their next workout, use it. Otherwise
   `start_session` when they start, with the workout they are doing: the session gets
   its own copy of the workout's sets, its plan for the day. If the result has a
   `url`, give it to them as it is: the session in the web app, where they can log
   sets themselves. Never make a link up; without `url` there is none. `log_set` for
   each set as they report it, `update_session` with `end_time` when they finish. Keep
   replies short: they are between sets. If they ask what is next, read `get_session`:
   the day's plan is beside what is done. Whatever you change in the session shows in
   the app within seconds, so they need not reload it.
2. **When the day's plan doesn't fit.** Less time than planned, a sore shoulder, a busy
   gym: don't just record what gets skipped. Ask what changed if they have not said,
   then rework the rest of the session and change it with `update_session` and
   `prescribed_sets` (the sets already logged kept as they were done; the workout
   stays as it is). Short on time: keep the exercises that matter most for their goal,
   usually the main compound lifts at their planned effort, and cut accessories and
   later sets first. Say in one or two lines what you cut and why that keeps the
   session worth doing.
3. **After the fact.** "Did 3x5 squat at 100 yesterday": `log_session` with its start
   time and the sets. Ask for the time only if it matters; a session needs a start.
4. **A device session.** When a band records a workout, link it: `update_session` with
   its `exercise_session_id`, so heart rate and duration join the sets.
5. **After a session.** When a session ends (the app tells you, or they do), read it
   with `get_session` and compare it with its plan and with `exercise_history`. Coach,
   as the `training` skill says, rather than report: open with what it means for them
   (a lift that moved, a session done on a hard day), then one concrete thing for next
   time and why. Numbers are reasons, not the message. Where they fell short of the
   plan, find out what got in the way before judging it, and if the plan asked too
   much, say so and change it.
