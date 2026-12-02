# Decisions

Why fitbot is built the way it is. Newest first. Each entry says what was decided, why,
and what was rejected.

## 2026-12-02: The agent plans a session started in the app; the app shows it live

**Decided.** Three changes, from the person's feedback after training with the app.

- *Live.* The open session screen reads the session again every 5 seconds and redraws
  what changed, keeping what the person is doing (the set under way, its timer, values
  typed and not yet logged, a field being typed in). The agent changes a session with
  the same tools as before; nothing tells the app.
- *Planned at start.* Starting a session from a workout in the app tells the agent, as
  finishing one does: a second signed webhook route, set up by `install.sh
  --session-webhook`. The agent plans the day (references/next-workout.md, "A session
  started in the app") and replaces the session's template copy with its plan, which
  the app shows within seconds. Until then, and when the webhook is not set up, a plan
  the same as the workout's reads "Template" in the app, one made for the day "Plan".
- *Coach.* The skills, SOUL and the check-ins' prompts tell the agent to lead with its
  own judgement of what to do next, and, when the plan isn't happening, to find out
  what got in the way and offer a workable plan, without guilt or blame. The rest timer
  counts up from 00:00. Pinch-zoom works again except on the workout's controls.

**Why.** The person found the agent read like a reporter: a plan came only when asked,
the template's loads were what the app offered at the gym, and a change the agent made
during a session did not show until the page was reloaded. This supersedes, for a
session started in the app, "the app waking the agent when a session starts" rejected
on 2026-11-29: with the screen live, the agent's plan reaches the person while they
warm up, and asking first is a step they skipped in practice. Polling is the simplest
way to see the agent's writes: they go through the data service, in another process,
so fitbot-web learns of them only by reading; a read every 5 seconds of one session on
localhost costs nothing that matters. Blocking every pinch kept accidental zooms out
but locked out anyone who needs the page larger.

**Rejected.** Server-sent events or a WebSocket (fitbot-web would still have to poll
the database to learn of a write, and keep connections open through the proxy); the
app suggesting loads itself (a load is a judgement, principles 1); one webhook route
for both events with a prompt that branches on the event.

## 2026-11-29: The web app tells the agent when a session is finished

**Decided.** When a session is ended through the web app, `fitbot-web` sends a signed
POST to a Hermes webhook on the same machine, naming the session. The webhook starts an
agent run with that id in its prompt; the agent reads the session with fitbot's tools
and its debrief goes to the person's chat. Optional, set up by `install.sh
--session-webhook`, with the secret Hermes generates.

**Why.** The person expects the agent to hear at once. The secret is there because
sharing a machine does not make a caller `fitbot-web`: any program on it can reach a
local port, and a request here starts an agent that has tools. A run of the webhook's
own gets exactly the id it was sent, and has the profile's MCP servers, so fitbot's
tools are all it needs.

**Rejected.** A webhook that starts a cron job, built first for the check-ins' tools:
under a systemd gateway Hermes (0.23) runs the job in another process and drops the
webhook's prompt, so the job never learned which session had finished. A cron monitor
(no secret or connection, but up to a minute's delay); an unauthenticated webhook on
localhost (Hermes allows it for testing only); sending the session's contents (a second
copy of what the agent can read, cut short by Hermes's prompt limits).

## 2026-11-29: Today's plan is the agent's, written when asked for

**Decided.** Choosing a day's exercises, sets, reps and loads from the person's goal and
history is the agent's work (skill `strength-training`). It happens when the person asks
the agent for their next workout: the agent starts the session with its own
`prescribed_sets`, leaving out a load it has no comparable history for and saying so,
and hands over the link. The web app suggests nothing of its own: it shows each set's
plan, note and what was done last time. A session started in the app still copies the
workout's plan.

**Why.** A target weight is a judgement (principles, 1), and the plan should reflect
the day it is trained. Asking for the link is a moment that already exists, so it needs
no trigger, no new table and no connection from the app to the agent.

**Rejected.** Planning ahead of time (stale by the workout, and a new concept for a
planned session); the app waking the agent when a session starts; a progression rule
in the app.

## 2026-11-28: A web app for training, over REST; no MCP App

**Decided.** An optional web app, `fitbot-web`, does everything about strength training
from a phone: programs and their workouts, exercises, the history of sessions, and the
session in progress, set by set. It is one more adapter over the same operations: a
REST API whose writes go through the data service, as the person's own OS user
`fitbot_web`, and whose reads are the shared read-only queries. It serves the app's
pages too, on localhost; the host puts it behind HTTPS on a private network.
`install.sh --web` installs it; without the flag nothing changes. The session page,
until now an MCP App, becomes a screen of the web app, and `fitbot-mcp` serves tools
only.

**Why.** The MCP App needed a chat host that draws MCP Apps while the agent runs the
loop, and there is none in this setup: Hermes draws none, Open WebUI draws them only for
tools it calls itself (so not for the agent's), and the hosts that do (Claude's and
ChatGPT's apps) bring their own model as the loop. A page nothing can show is dead code
(principles, simple before clever). The person trains away from the server, on a phone,
so the app is a web page they open, not something inside a chat.

MCP is for an agent loop to consume; a page has no loop, so it speaks REST, the
protocol every browser and tool already knows. Both adapters call the same operations,
so the app and the agent can do exactly the same things and cannot drift apart.

**Rejected.**
- *NestJS (or any second backend).* The API must call fitbot's operations through the
  data service and run fitbot's queries; a Node backend would sit in front of that and
  copy it, in a second language with an npm dependency tree. The adapter is a few
  hundred lines of standard-library Python.
- *The page calling `/mcp` over HTTP.* It works (one route covers every tool) but makes
  the browser an MCP client with no loop, and hides the resources from HTTP's methods,
  statuses and caching.
- *Keeping the MCP App beside the REST screen.* Two transports for one page, one of
  them used by nothing.
- *A separate repository.* The API belongs with the operations it adapts; only a much
  larger frontend would earn its own repository, consuming this API.

## 2026-11-28: Strength training is core, named in the training vocabulary

**Decided.** Strength-training programs and what was done in each session are core
tables in the health database (domain.md, Strength training), written through the data
service and read with SQL like every other table. They are named in the words of
strength and conditioning (NSCA and ACSM usage): a `program` holds `workout`s, each a
list of `prescribed_set`s of an `exercise`; a `training_session` is a list of
`performed_set`s. The person's own words name programs, workouts and exercises; no list
of exercises ships. A plan has no versions: a session started from a workout keeps its
own copy of the workout's prescribed sets, which may be changed for that day, and its
performed sets, so history never depends on the plan as it is now. An MCP server,
`fitbot-mcp`, offers the operations and the reads as tools, to the agent and to an MCP
App.

**Why.** This supersedes, for training data, "data the agent invents for itself goes in
its own SQLite database in the overlay" (2026-11-27, Relational schema), under which
plans and "what was in each workout" lived in tables the agent designed. A UI and typed
tools need a schema the agent cannot redesign. And a set of five at 100 kg is a fact
about the person, not something the agent invents: it is the same for every coach,
which is what the core holds (principles, 1).

The shape follows the workout apps (Hevy, Strong, wger): day templates of exercises
with their planned sets, and logged sessions of the sets done; none of them versions a
plan. Health Connect's `ExerciseSegment` (repetitions, weight, set index, RPE) has the
shape of a performed set, and domain.md maps each field to it, but its names
(`segment`, `weight`) do not say what they mean to someone who trains, so the training
vocabulary is used instead.

A set's `set_type` is its role (warm-up, working, top, back-off, drop); going to
failure is an outcome of a performed set (`to_failure`), not a role. `load` is signed,
so assisted and weighted versions of an exercise lie on one scale (-30 is 30 kg of
assistance). A prescribed set's targets are ranges (reps, load, RPE, RIR), with AMRAP
and a percentage of one-repetition maximum, all optional. An exercise done one side at a
time is `unilateral` (the agent says so from its name, or asks), and each side's set is
its own, with its `side`, so loads, reps and timers are kept apart per side while the
exercise keeps one history.

**Rejected.** Health Connect's names for the tables (`exercise_segment`,
`planned_exercise_step`); the apps' own (`routine`, `template`) and per-exercise join
tables (`routine_exercise`, `workout_exercise`): sets are flat, each naming its
exercise and its order, as Health Connect's segments are. Versioned plans. Keeping the
log in the overlay with a schema the skill suggests.

## 2026-11-27: Facts are stored with the record, and refreshed at start

**Decided.** The facts that follow from a record by definition (an interval's duration, a
sleep's total sleep time and unclassified time) are computed by the domain when the
record is written and stored in its row. The data service recomputes them over every
stored record when it starts, writing only those that changed.

**Why.** Readers use plain SQL, so the value must be in the database; and there must be
one definition, the domain's. Refreshing at start means a release that changes a
definition updates old rows too, so no trend mixes two definitions, and no one has to
remember to bump a version.

**Rejected.** SQL views: the definition would exist twice, in Python and in SQL, and
could drift. Stored facts without a refresh: old and new rows would silently disagree
after a change.

## 2026-11-27: A record's ids, as in Health Connect

**Decided.** Every stored record has fitbot's own `id` (Health Connect's record id),
returned when it is written. `source_id` is the source's own id (Health Connect's client
record id): optional, and never invented. A record with one is replaced when sent again;
a record without one is only inserted, and can be deleted by its `id`.

**Why.** An invented `source_id` could not be told from the vendor's, and readers joining
it back to the vendor would get nonsense. Retries are safe only when the source sends
its ids; `describe` and the skills say so.

## 2026-11-27: Measures adopted from Health Connect and IEEE 1752.1

**Decided.** The facts half of the domain is a catalogue of measures adopted from
Android Health Connect: its names, time shapes (point, interval, series), units, valid
ranges, sleep stage types and record origin. Total sleep time and main
sleep are defined as IEEE 1752.1 defines them. See domain.md.

**Why.** Every model fitbot designed itself encoded its designer's assumptions: first
WHOOP's shape (a readiness row, a day row, strain), then preferences. Health Connect,
HealthKit and IEEE 1752.1 agree on one measure per record, with totals computed rather
than stored, and none has vendor scores. Adopting Health Connect's catalogue means names
and definitions are checkable, and many wearables already map into it.

**Rejected.** fitbot's own record types (`days`, `readiness` with a score, `sleeps` with
stage totals, `workouts` with zone minutes); a home-made sport vocabulary.

## 2026-11-27: The core holds facts; judgement is the agent's

**Decided.** The core holds what a measurement is, what makes it valid, and what follows
from it by definition. It makes no coaching judgement: no thresholds, flags or coaching
settings. What is hard, short, low or unusual for a person is the agent's call, with the
person, guided by the skills.

**Why.** Each rule built into the core (readiness bands, short night, hard session,
illness watch, sleep debt, training load, calibration) encoded an assumption that goes
stale or restricts someone: a "hard" threshold gets easier as the person gets fitter.
Each needed settings to undo it, then calibration to tune the settings, then knobs to
bound the calibration. The agent can ask the person and adapt; the core cannot.

**Rejected.** All of the above, built and then removed; a coaching assessment command
(`fitbot-coach`); coaching settings in `config/fitbot.toml`.

## 2026-11-27: Skills are the practice half of the domain

**Decided.** The domain has two halves that ship together: the facts, in code, and the
practice, in skills. Skills give guidance, not thresholds; general knowledge is cited as
background; anything about the person is learned from them and kept in the overlay.

**Why.** How a coach reads the facts is domain knowledge too, but it is judgement, so it
belongs where the agent applies it with the person, not in code that enforces it.

## 2026-11-27: A source's original records are kept verbatim

**Decided.** Each source's original records are stored as they arrived, linked to the
measures made from them.

**Why.** Vendor scores and summaries (WHOOP's recovery, strain, sleep performance, zone
times, its absolute skin temperature) are in no standard. Keeping the originals loses
nothing and keeps them out of the model; the agent can still read them.

**Rejected.** Vendor values in each measure's `extra`, which has no home for a vendor
record that maps to no measure.

## 2026-11-27: fitbot does not estimate sleep stages

**Decided.** A sleep session takes stage intervals, or the source's reported time per
stage when it has no intervals (WHOOP). fitbot does not derive stages itself, from heart
rate or otherwise.

**Why.** Staging is an estimation model whose accuracy is disputed, not a fact by
definition. It joins the core only if the agent shows it is needed.

## 2026-11-27: The only settings are the data service's limits

**Decided.** `config/fitbot.toml` holds the data service's limits, as a typed section;
the overlay cannot change them.

**Why.** With no judgement in the core, nothing else is a setting. Facts about the
person are the agent's to learn.

**Rejected.** A generic settings registry with string keys; settings for coaching
thresholds.

## 2026-11-27: Domain in the middle

**Decided.** `domain/` is pure and imports nothing outside itself. Around it:
`use_cases/`, `persistence/`, `integrations/`, `adapters/`, `apps/`. A test enforces it.

**Why.** The domain should be the first thing a reader finds. A first cut called storage
bookkeeping "domain", which made the code say "this bot stores data".

**Rejected.** `db` as a package name (now `persistence`); a separate service tier.

## 2026-11-27: The agent learns from interfaces, not the source

**Decided.** The agent learns what data exists and how facts are defined from
`describe`, the tables and the skills. Skills tell it not to read fitbot's code.

**Why.** Behaviour inferred from code ties the agent to internals that change between
releases.

## 2026-11-27: Take whatever a source gives

**Decided.** Every measured field is optional unless a record makes no sense without it.
A missing value narrows what can be said; it never blocks the rest. Missing is not false.

**Why.** Requiring the full set one vendor provides shuts out other devices. A test once
found a source's sleeps silently dropped because a missing nap flag was read as "not a
main sleep".

## 2026-11-27: Relational schema; no generic entries table

**Decided.** Health data lives in typed tables, one per measure (see domain.md). A new
measure gets a real table through a migration. `extra` is a JSON sidecar for source-specific details of a
record, and core logic never depends on it. Data the agent invents for itself goes in
its own SQLite database in the overlay.

**Why.** A generic table of kind, value and JSON is a document store built inside SQL:
no types, no constraints, awkward joins, and it collects everything nobody modelled. The
agent keeps full freedom in its own database, where it owns the schema, and can still
join against the core data with a read-only `ATTACH`.

**Rejected.** An `entries` table with `define_kind`, and a `define_field` registry for
`extra` keys. `describe` lists the `extra` keys in use, so the registry was not needed.

## 2026-11-27: One named operation per capability

**Decided.** The ingest service offers `record_<measure>`, `delete_<measure>`,
`register_source`, `report_sync`, `adopt_source` and `describe`, each its own use case.
Operations whose rules are identical across measures may share one class, with one
instance per measure.

**Why.** Each operation has its own input, errors and rules, and can change on its own.
A single `upsert(kind)` entry point dispatching on a name hides that.

## 2026-11-27: Use-case architecture, adapted to SQL

**Decided.** Keep: named use cases as the capabilities, thin adapters, a composition
root per process, one config module, an import test for the tiers. Drop: repository
interfaces and in-memory fakes, and the separate service tier.

**Why.** The database is SQLite by design. Hiding SQL behind interfaces would lose SQL's
power and double the code, and tests are fast against a real SQLite file.

## 2026-11-27: Reads go straight to the database, read-only

**Decided.** The agent and tools read the database file read-only, with any SQL. Writes
go only through the ingest service.

**Why.** The agent is also an analyst: joins across tables and sources, `json_extract`
on `extra`, and its own database attached alongside are worth more than funnelling
reads through fixed queries. A read-only connection cannot break any rule.

## 2026-11-27: Rollback journal, not WAL

**Decided.** The database runs in `journal_mode=DELETE`.

**Why.** In WAL mode a reader must be able to create the `-shm` file, which a read-only
reader without write access to the folder cannot do. One writer (the ingest service)
with short transactions makes WAL's extra concurrency unnecessary.

## 2026-11-27: The caller is who the OS says

**Decided.** The ingest service identifies the caller from the socket (`SO_PEERCRED` on
Linux, `getpeereid` elsewhere), never from the request. A source's rows are written only
by the identity that registered it, or root.

**Why.** It makes ownership a fact the agent cannot forge, and it attributes every
write in `ingest_log` to a real OS user.
