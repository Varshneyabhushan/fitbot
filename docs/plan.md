# Plan

How we meet [raw-requirements.md](raw-requirements.md) with Hermes. Everything the agent
needs is built in `dist/` and installed by `dist/install.sh`.

## Why this repo exists

The first version of this agent grew by letting it write its own code without review. The result works,
but it is tied to one machine and one person, nothing is tracked, and parts of it are
shaped around one data source (the database tables are WHOOP's). This repo rebuilds it
as something reviewed, reproducible and safe for the agent to keep improving.

## Decisions

- **Hermes-native.** We use what Hermes already provides: profile distributions,
  `skills.external_dirs`, plugins, cron, the gateway. No framework of our own.
- **Install from a local checkout.** A Hermes distribution installed from a git URL must
  have `distribution.yaml` at the repo root; a local directory can live anywhere. So
  `install.sh` copies `dist/` to `/opt/fitbot` and runs
  `hermes profile install /opt/fitbot/profile`.
- **Core stays out of the profile.** `hermes profile install` copies the distribution
  into the profile, which the agent owns, and rejects symlinks. So `dist/profile/` holds
  only overlay seeds. Everything core stays in `/opt/fitbot` and the profile only
  refers to it.
- **Protection by privilege.** Core is owned by root; the data is owned by a data user.
  The agent's OS user can read both and write neither.
- **The database is core and does not depend on any one source.** Integrations map
  their data into it; WHOOP is the first.
- **Linux with systemd** for now. `install.sh` expects a root-owned Hermes at
  `/opt/hermes`.

## The four pieces

| Piece | Where | Written by | Purpose |
|---|---|---|---|
| Core | `/opt/fitbot` (a copy of `dist/`) | root | skills, tools, plugin, schema, integrations shipped by the developer |
| Data | `/srv/fitbot/data/health.db` | `fitbot_data`, through the ingest service only | the one shared database |
| Overlay | the profile, `/home/fitbot/.hermes` | the agent and the user | everything learned or set after install |
| History | `/var/lib/fitbot/overlay.git` | root | a snapshot of the overlay after each change, so any change can be undone |

## OS identities

`install.sh` creates these, all system users without a login shell. Creating them is
safe to repeat. The names below are the defaults; `install.sh` takes a different prefix,
so nothing about one deployment is fixed in the build. Admin tasks go through one root
command, `fitbot`, with subcommands (`integration`, `data`, `overlay`).

| Identity | Runs | Owns |
|---|---|---|
| root | `install.sh`, upgrades, the history timer | core, Hermes code, units, history |
| `fitbot_data` | the data service (migrations, ingest socket, backups) | the database |
| `fitbot_<integration>` | one shipped integration, e.g. `fitbot_whoop` for the WHOOP sync, webhook and sign-in service; created when the user enables it | that integration's tokens |
| `fitbot` | the Hermes gateway | the overlay |
| `fitbot_web` | the web app, when installed (`install.sh --web`) | nothing |

Groups:

- `fitbot_read`: can read the database file. Holds the agent and `fitbot_web`.
- `fitbot_ingest`: can connect to the ingest socket. Holds the agent, every
  integration user and `fitbot_web`.

The gateway runs with `NoNewPrivileges=yes`, so `sudo` is not an option; writing data
through a socket owned by the data user is how the agent writes without owning the
schema.

## Layout of `dist/`

```text
dist/
  install.sh            install and --upgrade, run as root
  profile/              the Hermes distribution: overlay seeds only
    distribution.yaml   name, version, hermes_requires, env_requires, distribution_owned
    SOUL.md             generic persona template, no names
    config.yaml         minimal starter config: external_dirs, plugin, display, gateway;
                        cron.wrap_response false, so scheduled messages arrive plain
    cron/jobs.json      check-in jobs, arrive paused
  config/fitbot.toml    the data service's limits
  skills/               the practice half of the domain, loaded through skills.external_dirs
  bin/                  core tools: health-ingest, fitbot-mcp, fitbot-web
  lib/fitbot/           the Python code (see "Code structure"), including the WHOOP
                        integration: its mapping, and next its sync, webhook and sign-in
                        service, run as fitbot_whoop when enabled
  plugin/               the fitbot plugin, if the always-on part of the practice needs one
  web/                  the web app's pages, served by fitbot-web
  data/                 migrations (the schema), README.md
  system/               systemd units, the history timer, the fitbot command
  tests/
```

## Code structure

The domain is in the middle and does no I/O; everything else is arranged around it.

```text
lib/fitbot/
  domain/                 the facts half of the domain (see domain.md); pure
    record                what every record shares: time, origin, extra, validation
    activity/ body/       the measures, grouped as Health Connect groups them, each
    sleep/ vitals/        with its fields, units, valid ranges and facts by definition
    strength_training     programs, workouts, exercises and their sets
    sources               who may write which data
  use_cases/ingest/       the data service's write operations for measures and sources
  use_cases/strength_training/  its write operations for strength training
  persistence/            SQLite: connecting, migrations, writes, shared read queries
  integrations/           outside systems: the ingest client, WHOOP
  adapters/               the ingest socket, the health-ingest CLI, the MCP server,
                          the REST API
  apps/                   composition roots, one per process
  config.py               the environment and the settings file
skills/                   the practice half of the domain
```

It borrows the useful parts of use-case architecture: every capability is a named use
case, adapters only translate a protocol into a use-case call, and each process has one
composition root. It drops the parts that fight an SQL-centred system: no repository
interfaces or in-memory fakes (tests use a real SQLite file), and no separate service
tier.

`tests/test_architecture.py` checks from the imports that the domain imports nothing
outside itself and does no I/O, that each layer imports only what it may, and that use
cases never import each other.

The agent is an adapter too. It can do exactly what the use cases allow, through the
same socket as every integration, and has no back channel for writing. Reads are the
one deliberate exception: see Reads.

## The domain

[domain.md](domain.md) is the design: the facts (the measures, adopted from Health
Connect and IEEE 1752.1, and the facts that follow from them by definition) and the
practice (skills). The core makes no coaching judgement: what is hard, short, low or
unusual for a person is the agent's call, with the person, guided by the skills.

## The data service

A small Python service (standard library only) running as `fitbot_data`. It is the
only process that opens the database for writing.

### Socket

- systemd socket activation: `/run/fitbot/ingest.sock`, mode `0660`, group
  `fitbot_ingest`.
- The service reads the caller's uid from the socket (`SO_PEERCRED`), so every write is
  attributed to an OS identity, not to whatever the request claims.
- Protocol: one JSON request per line, one JSON reply per line. The client is
  `health-ingest` in `bin/`, which reads JSON on stdin.
- The agent finds everything at fixed paths (`health-ingest` on its `PATH`, the socket
  at `/run/fitbot/ingest.sock`, the database at `/srv/fitbot/data/health.db`), so it
  needs no environment. Hermes gives the agent's shell only allowlisted variables:
  `FITBOT_DB` and `FITBOT_INGEST_SOCKET` exist for tests and other layouts, and reach
  the agent only through `terminal.env_passthrough` (from the profile's `.env`) or
  `terminal.client_env_passthrough` (from the shell that started a CLI session).

### Operations

The service exposes no SQL. Each operation is one use case:

| Operation | Does |
|---|---|
| `register_source` | claims a source name (e.g. `googlefit`) for the caller's uid; a no-op if the caller already owns it |
| `record_<measure>` | inserts or updates records of one measure for a source the caller owns, keyed by `(source, source_id)`, so a retry is safe when the source gives its ids; returns each record's fitbot `id`; one bad record rejects the whole request |
| `record_originals` | keeps a source's original records verbatim, by kind and the source's id, so vendor data is never lost |
| `delete_<measure>` | deletes records of one measure by `source_id` or by fitbot `id`, from a source the caller owns |
| `delete_originals` | deletes original records of one kind by the source's ids, when the source deletes them |
| `report_sync` | an integration reports how its last sync went; the visibility job reads it |
| `adopt_source` | hands a source to another identity; root only, used when an integration is promoted |
| `describe` | the live operations, tables and fields, the facts stored with each record, the kinds of originals, sources, the names in use for text fields, the `extra` keys in use, and limits |

Strength training (domain.md) has operations of its own. Its rows have no source:
any caller in `fitbot_ingest` may write them, and `ingest_log` records who did.

| Operation | Does |
|---|---|
| `create_program`, `update_program`, `delete_program` | a program and its details; deleting one leaves its workouts standing alone |
| `create_workout`, `update_workout` | a workout with its whole prescription (its prescribed sets), replaced as a whole on update |
| `delete_workout` | a workout; sessions that followed it keep their sets |
| `create_exercise` | an exercise on its own, before any set names it; exercises are also created by name when first used |
| `update_exercise` | renames an exercise, says whether it is unilateral, or changes its notes |
| `delete_exercise` | an exercise no set names; one that a set names is refused (`in_use`), since deleting it would delete history |
| `start_session` | starts a training session now or at a given time, optionally following a workout, whose prescribed sets it copies as its own plan for the day |
| `log_set`, `update_set`, `delete_set` | one performed set of a session, as it happens |
| `update_session` | ends a session, changes its plan for the day, or changes its times, notes, RPE, workout or device session |
| `log_session` | a whole session at once, after the fact |
| `delete_session` | a session and its sets |

When it starts, the service also recomputes the stored facts from their current
definitions (DECISIONS.md, 2026-11-27).

`<measure>` is one of the measures in [domain.md](domain.md).

### How the schema stays safe while `extra` stays open

- **Only migrations change the schema.** They ship in `dist/data/migrations`, are
  root-owned, and are run by the service at start. No request can run DDL.
- **Fields are validated.** Each measure declares its fields with types, units, ranges
  and required fields, as [domain.md](domain.md) sets out. An unknown field is rejected
  with a pointer to `extra`.
- **`extra` is a sidecar for source-specific details** of a record (WHOOP's
  `score_state`, Google Fit's own sleep score). It must be a JSON object within size and
  depth limits, stored in a column with `CHECK (json_valid(extra) AND json_type(extra) =
  'object')`. Readers use `json_extract`. Core logic never depends on it. `describe`
  lists the keys in use per table and source, so no registry is needed.
- **A source owns its rows.** Only the uid that registered `whoop` can write or delete
  `whoop` rows, so the agent cannot damage shipped integrations' data.
- **Everything is logged.** An `ingest_log` table records who wrote what and when.
- **Nightly backup** through SQLite's backup API, kept for a set number of days, so data
  writes are reversible too.

### Tables

One table per measure in [domain.md](domain.md), plus `source_records`, which keeps each
source's original records verbatim, linked to the measures made from them, and the
strength-training tables (`program`, `workout`, `exercise`, `prescribed_set`,
`training_session`, `performed_set`), which have no source and no `extra`.

Every row has fitbot's `id`, its times (each with its UTC offset and the local time that
implies, when the source gives the offset), its origin (`source`, `source_id`, device,
recording method, the original it was made from), its own fields, the facts that follow
from it, `extra`, `written_by` and `written_at`.

This is a relational schema, not a document store: a new concept gets a real table,
through a migration in a release. Data the agent invents for itself (a mood log, an
experiment) goes in **its own SQLite database in the overlay**, where it owns the schema
and can join against the core data with a read-only `ATTACH`. A table or `extra` key
that proves itself is promoted into core by a migration that copies the data across.

### Reads

Only writes go through the socket. The agent reads the database file directly,
read-only (`fitbot_read`), with `sqlite3 -readonly` or any SQLite client, so every SQL
feature stays available:

- joins across tables (sleep with readiness on the same day) and across sources
- `json_extract` on `extra`, in `WHERE` and `JOIN` clauses too
- joins with the agent's own database: `ATTACH 'file:…/health.db?mode=ro' AS h`

The facts that follow by definition (a duration, total sleep time) are columns of the
record, computed by the domain, so every reader gets the same value.

The database uses SQLite's rollback journal, not WAL: in WAL mode a read-only reader
would need to create the `-shm` file. The current deployment already runs this way.

### Same rules for core

A skill has no privileges of its own: it is text the agent follows, and every tool it
calls runs as the agent's OS user. So core skills and core tools write through
`health-ingest` like everything else, cannot change the schema, and cannot touch
another source's rows. Measurements the agent records from conversation (a session
done without the band) use its own source, `chat`; strength training goes in its own
tables, through its own operations. Core using the same interface as the agent's own
code keeps that interface honest.

### How the agent learns to use it

Each reader gets its own document, and none of them copies the schema:

| For | What | Holds |
|---|---|---|
| the agent | the core skill `health-data` | when to read and when to write, example queries including joins, `extra` conventions, adding a source, keeping its own database |
| the agent, exact facts | `health-ingest describe`, `--help` | the live operations, tables, fields and `extra` keys, read from the database itself |
| humans | `dist/data/README.md` | how the service works, how to operate and restore it |

### The MCP server

`fitbot-mcp` offers the strength-training operations and reads as MCP tools, over
stdio, standard library only. It is an adapter like the ingest socket's: it writes
through the socket, so it runs as whoever starts it and is checked as that OS user, and
it reads with a read-only connection. Hermes starts it for the agent (`mcp_servers` in
the profile's `config.yaml`). It serves tools only: the web app below has its own
adapter.

The tools' input schemas are made from the domain's field definitions, so they cannot
drift from what the data service accepts. Reads are tools too (`list_programs`,
`get_program`, `list_sessions`, `get_session`, `exercise_history`), running fixed
read-only queries the web app and the agent share; the agent can still query anything
itself.

### The web app

`fitbot-web` is an optional web app for strength training, installed with
`install.sh --web`: programs and their workouts, exercises, the history of sessions, and
the session in progress, from a phone. It runs as `fitbot_web`, in `fitbot_ingest` and
`fitbot_read`, so what it writes is checked and logged as that user, and it listens on
localhost only; the host puts it behind HTTPS on a private network (a tailnet, say), so
only the person's own devices reach it. It has no accounts: whoever can reach it is the
person.

It serves two things:

- **A REST API** under `/api`, a thin adapter (`adapters/http_api.py`) over the same
  operations and reads as `fitbot-mcp`: each route names one operation or read, writes
  go through the ingest socket and reads use the shared queries. Success is the
  operation's result as JSON; an error is `{"error": {code, message, field}}` with its
  HTTP status (`invalid` 400, `not_found` 404, `in_use` 409, `busy` and `unavailable`
  503). A POST or PATCH must be JSON (`Content-Type: application/json`), and no write
  may come from another site, same-site ones included (`Sec-Fetch-Site`), so another
  site open in the same browser cannot write.
- **The app's pages** (`dist/web/`): plain HTML, CSS and JavaScript modules, no build
  step. It installs to the home screen and opens full screen (a web app manifest), and
  a service worker keeps the pages, so it opens without signal. Like a native app, a
  double tap never zooms it, nor does a pinch that starts on a control (a slip of the
  hand mid-set); a pinch elsewhere does, for anyone who needs it larger.

The app can tell the agent that a session was started from a workout, and that one was
finished (`install.sh --session-webhook`). When a write through the REST API starts a
session following a workout, or ends one that was open, `fitbot-web` posts its id and
start or end, in the background, to a Hermes webhook on `127.0.0.1`
(`integrations/session_webhook.py`), one route for each, signed with that route's
secret, which only root and `fitbot-web` hold on fitbot's side. The route starts an
agent run in the gateway with the id in its prompt and the skills `training` and
`strength-training`: for a start, the run plans the day and replaces the session's
template copy with its plan (`update_session`), which the open session screen picks up;
for an end, it reads the session and coaches the person on it. Its reply goes to the
person's chat. Such a run has the profile's MCP servers and Hermes's web and vision
tools, but no terminal, so it reads no SQL and links no device session. The write never
waits on this or fails with it.

The agent can hand over a session's link. `install.sh --web-url URL` keeps the address
the person opens the app at in `/etc/fitbot/web.conf` (readable by all, like the rest of
`/etc/fitbot`), `config.web_url()` reads it, and `fitbot-mcp`'s composition root adds
`url` to what names a session (`start_session`, `get_session`, `log_session`): the
session screen while it is open, its history page once ended. The address is the
host's, so it lives in the host's settings, never in the build; without it there is no
`url`, and the skill tells the agent not to make one up.

| Method and path | Operation or read |
|---|---|
| `GET /api/programs` · `POST` | `list_programs` · `create_program` |
| `GET /api/programs/{id}` · `PATCH` · `DELETE` | `get_program` · `update_program` · `delete_program` |
| `POST /api/workouts` | `create_workout` |
| `GET /api/workouts/{id}` · `PATCH` · `DELETE` | `get_workout` · `update_workout` · `delete_workout` |
| `GET /api/exercises` · `POST` | `list_exercises` · `create_exercise` |
| `PATCH /api/exercises/{id}` · `DELETE` | `update_exercise` · `delete_exercise` |
| `GET /api/history?exercise=…&sessions=…` | `exercise_history` |
| `GET /api/sessions?since=…&until=…&limit=…` · `POST` | `list_sessions` · `start_session` |
| `POST /api/sessions/logged` | `log_session` |
| `GET /api/sessions/{id}` · `PATCH` · `DELETE` | `get_session` · `update_session` · `delete_session` |
| `POST /api/sessions/{id}/sets` | `log_set` |
| `PATCH /api/sets/{id}` · `DELETE` | `update_set` · `delete_set` |

The session screen is the page designed for the session: an overview of set chips and a
focus mode that goes set by set, which a session in progress opens on, the set in hand
front and centre. Start counts the working time, with the set's load and reps open to
change; End logs the set as it then reads (with its `duration_ms` and `time`) and turns
the screen to the rest timer, which counts up from 00:00, so the person sees how long
they have rested, and marks (with a beep) when the planned rest is reached. The set just
logged shows as one line, which opens it in the overview to be corrected, and Finish
ends the session. Each set shows its plan, its note and what was done last time, or
that there is no comparable history; a plan the same as the workout's own reads as the
template's ("Template"), one made for the day as the plan ("Plan"). Reopened, it
rebuilds from `get_session`, the rest still running from the last set's end.

While it is open, the screen reads the session again every 5 seconds and, when the
agent (or another phone) has changed it, redraws in place, marks the sets that changed,
and says so. It keeps what the person is doing: the set under way and its timer, the
rest, the values they typed into a set not yet logged, and it never redraws while they
type or just after they touch the screen. A read that crossed one of the phone's own
writes is dropped, so a set just sent never flickers out.

The gym may have no signal, so the app's writes go through a queue kept on the phone:
each is sent in order, and one that cannot be sent waits and is retried until it is,
with the screen showing what is waiting. A set keeps the time it was done, so sending
it late changes nothing. Before a set is sent again after a lost reply, the app looks
for it in the session (same exercise and time) so it is not logged twice.

The agent sees what the app writes, and the app what the agent writes, within seconds on
the open session screen: both use the same tables. Talking to the agent stays in the chat (Discord, or any Hermes client).

### Backups

A systemd timer running as `fitbot_data`:

- copies the database with SQLite's backup API, which is consistent while it is in use;
- checks each copy with `PRAGMA integrity_check`;
- keeps a set number of daily and weekly copies;
- restores with `fitbot data restore <date>`, run as root;
- reports failures through the visibility job.

Copies to another machine (S3 and the like) are host-specific, so they are not on by
default: the user configures them through a hook.

### The interface is a contract

The agent's own scripts and overrides depend on `health-ingest`'s operations and JSON
format, and the table and column names. Changing any of them is
a versioned change, with a release of overlap before anything is removed. This is about
compatibility, not network exposure: the ingest socket is a local Unix socket guarded by
file permissions.

## Integrations

- **Shipped integrations** (WHOOP first) are part of the build: their code is
  root-owned in `/opt/fitbot/integrations/`, each runs as its own OS user, and each
  writes through ingest under its own source.
- **Every shipped integration is installed, and each is off until the user enables it**,
  because each needs the user's own account and keys. `fitbot integration enable
  whoop` creates its OS user, asks for its keys and starts its units; `disable` stops
  them.
- **Integrations the agent builds** live in the overlay: a script and a cron job running
  as the agent, writing through ingest under a source it registered.
- A shipped integration that listens on the network (the WHOOP webhook) is exposed by
  the host's admin (reverse proxy, firewall), not by us.

### Secrets never go through chat

Hermes never asks for secrets on messaging platforms: whatever is typed in chat reaches
the model provider and the session history. So an integration's client ID and secret are
always entered on the machine. Signing in can still happen in chat, because the sign-in
link and the redirect URL carry only a one-time code, which is useless without the
secret.

### Connecting a shipped integration (WHOOP)

WHOOP uses OAuth 2.0 with the authorization-code flow. No WHOOP credentials ship with
the build: each user registers their own WHOOP developer app.

**Setup, once, by an admin on the machine:**

1. Register an app at the WHOOP developer dashboard. It gives a client ID and a client
   secret. Set a redirect URI; it does not have to serve anything.
2. `sudo fitbot integration enable whoop` creates `fitbot_whoop`, asks for the client
   ID, client secret and redirect URI, stores them in `/srv/fitbot/whoop/whoop.env`
   (mode `0600`, owned by `fitbot_whoop`), and starts the integration's units.

**Sign-in, in chat or in the terminal:**

Each shipped integration runs a small sign-in service as its own OS user, on a local
socket (`/run/fitbot/whoop/auth.sock`, group `fitbot_ingest`). It has two operations:

| Operation | Does |
|---|---|
| `start` | creates a one-time `state` and returns the WHOOP sign-in URL |
| `finish` | takes the redirect URL, checks `state`, exchanges the code for tokens with the client secret, and stores them |

1. The user says "connect WHOOP" or "reconnect WHOOP". The agent calls `start` and sends
   the link.
2. The user opens it in any browser, signs in and approves the scopes: `offline
   read:recovery read:cycles read:sleep read:workout read:profile read:body_measurement`.
3. WHOOP redirects to the redirect URI with `?code=…&state=…`. The user pastes that URL
   from the address bar into chat, even if the page itself fails to load.
4. The agent passes it to `finish`. The agent never sees the client secret or the tokens.

`sudo fitbot integration auth whoop` runs the same two steps in the terminal.

**Guards:**

- **The same WHOOP account only.** After the exchange, the service reads the WHOOP user
  ID and compares it with the account linked before. A different account is refused
  until the admin approves it on the machine, so nobody who can message the bot can mix
  their own data into the user's.
- **The `state` value expires** after a few minutes and works once.
- **Disconnecting and disabling stay admin-only**, so nothing in chat can turn an
  integration off.

**Staying connected:** tokens are kept in `whoop_tokens.json` (mode `0600`). The sync
refreshes the access token before it expires and saves the new refresh token
atomically; `offline` is what grants the refresh token. If the refresh token is revoked
or expires, the sync fails, the visibility job reports the source as stale, and the user
reconnects in chat.

### Syncing WHOOP

WHOOP's records change after they are created (in the first deployment's data, sleeps
and recoveries were rescored up to 30 hours later), its webhooks can be missed, and its
API can only list records by start time, not by when they changed. So the webhook does
the precise work, and polling is the safety net.

**One worker, two triggers.** `fitbot-whoop-sync.service` (oneshot, as `fitbot_whoop`)
is started by the webhook queue (a systemd path unit), at once, and by a timer, hourly.
systemd never runs two at once, so webhook and polling writes never race.

**The webhook** is optional: it needs a public HTTPS address, which the host's reverse
proxy gives to a local port. The receiver checks each event's HMAC-SHA256 signature over
the timestamp and body with the client secret, drops repeats by `trace_id` (kept on disk
for two hours; WHOOP retries for about one), writes the event to a queue directory and
replies at once. The worker then fetches only what changed:

| Event | The worker |
|---|---|
| `sleep.updated` | fetches the sleep, then its cycle and the cycle's recovery |
| `recovery.updated` | the id is its sleep's: fetches the sleep, then its cycle's recovery |
| `workout.updated` | fetches the workout |
| `*.deleted` | deletes the records made from it and its original; fetches nothing |

**Polling:**

- hourly, only records that started after the newest one held, and the open cycle until
  it ends (cycles have no webhook);
- once a day, the last 48 hours again, for webhooks WHOOP missed; a record held in that
  window that WHOOP no longer returns was deleted there, and is deleted here;
- without the webhook, the hourly run covers the last 48 hours, so edits still arrive.

The window and the daily schedule are settings of the integration, not of the core.

**Nothing is written twice.** Records are keyed by WHOOP's ids. The worker compares
each fetched record's `updated_at` with its stored original and writes only what WHOOP
changed. The body measurement has no time of its own, so it is fetched daily and weight
or height is written only when the value changes. The profile is fetched only at
sign-in, for the same-account guard.

**State.** What is already held is read from the originals in the health database,
read-only, so there is no second copy to drift. Only the event queue and the record of
seen `trace_id`s live in `/srv/fitbot/whoop/`.

**Limits and visibility.** WHOOP allows 100 requests a minute and 10,000 a day; a
`429` waits for the time WHOOP gives. Each run ends with `report_sync`, so a failing or
stale source shows up.

The current deployment's sign-in and token refresh move across as they are. Its
readers of the old `whoop_*` tables (the agent's check-in scripts, and a service on the
host) are ported to the new tables at the migration step.

## Adding integrations

There are three ways a new integration arrives.

### 1. The developer ships it

A release adds it to `/opt/fitbot/integrations/`. `sudo fitbot upgrade` installs it,
switched off like WHOOP, and the user enables it with `sudo fitbot integration enable
<name>`. The agent tells the user what to run, shows which integrations are installed,
connected or stale, and handles sign-in in chat.

### 2. The agent builds it

This is the main way the agent extends itself. Core gives it two things so that each
new integration is reliable rather than improvised:

- **The core skill `add-integration`**, which teaches the pattern: register a source,
  map the data into the measures, keep the source's original records, write the sync
  script, schedule it as a cron job.
- **A read-only helper library in `/opt/fitbot/lib`**: the ingest client, OAuth sign-in
  and token refresh, sync state (where the last sync stopped), backfill and retries. The
  agent imports it, so a new integration is a short script that is mostly field mapping,
  and the shared parts cannot be broken.

The integration lives in the overlay, so it is in the history and can be reverted. The
visibility job watches every source, so it gets stale-data alerts with no extra work.

The user enters the client ID and secret on the machine, as the agent's OS user
(`hermes config set GOOGLEFIT_CLIENT_SECRET …`, which writes the profile's `.env`, or the
CLI's secure prompt for a skill's required variables). Sign-in happens in chat. The
tokens live in the overlay, readable by the agent, which is acceptable because the agent
runs that integration's code anyway.

### 3. Promotion

An integration the agent built that proves itself is reviewed from the overlay history
and shipped in the next release. `sudo fitbot integration adopt <name>` then hands the
source over to the new integration's OS user and stops the agent's cron job. The source
name stays the same, so the data continues without a break.

## What the agent can and cannot do

The line is: the agent can change anything it owns and add anything new, but cannot
damage what was shipped.

| The agent can | How |
|---|---|
| add skills, and override a core skill | write a same-named skill in the profile; it outranks `external_dirs`. Deleting it brings the core skill back. |
| change its persona, name, voice, how it addresses the user | `SOUL.md`, memory |
| change any setting, turn anything off | `config.yaml` |
| add integrations | a script and a cron job in the overlay, writing through `health-ingest` as a new source |
| add source-specific fields, and new kinds of data | `extra` on core records; its own database in the overlay for anything new |
| plan and log strength training | the strength-training operations, through `fitbot-mcp`; the person does the same in the web app |
| keep its own data in any shape | its own database in the overlay |
| replace a core calculation | an override skill that calls its own script instead of the core tool |
| write its own plugins | in the profile's `plugins/`, enabled in its `config.yaml` |
| see and undo its own past changes | read the history (readable by the agent), and restore files it owns |

| The agent cannot | Because |
|---|---|
| edit core skills, tools, the plugin or migrations | `/opt/fitbot` is root-owned |
| change the database schema | only the data service runs migrations |
| write or delete another source's rows | sources are owned by the uid that registered them |
| read WHOOP tokens | they belong to `fitbot_whoop` |
| rewrite the history | it is root-owned |
| update Hermes or itself | `/opt/hermes` and `/opt/fitbot` are root-owned |

## Overlay history

- A root systemd timer snapshots the overlay every few minutes into
  `/var/lib/fitbot/overlay.git`. The snapshot covers `SOUL.md`, `config.yaml`, the
  profile's `skills/`, `scripts/`, `plugins/` and `cron/jobs.json`, and `memories/`.
- It excludes secrets (`.env`, `auth.json`, tokens) and runtime state (sessions,
  `state.db`, logs, caches).
- `fitbot overlay log | show | diff | revert <commit>` is for the user as admin. The
  history is readable by the agent, so it can show a change in chat and restore files it
  owns.

## Visibility

- **Runtime failures:** a script-only cron job (no model call) messages the user when a
  job failed, a source has gone stale, ingest rejected records, or a backup failed.
- **Bad coaching:** a weekly message lists what changed in the overlay that week, so a
  change in behaviour can be traced to its cause. Releases run `dist/tests`, including
  skill scenarios.

## Milestones

1. **The core.** Committed in stages, each reviewed:
   - the record: time, origin, extra and validation;
   - the measures, by group, with their facts by definition;
   - the data service: sources, persistence, write operations, socket, `health-ingest`;
   - WHOOP: its mapping into the measures and its original records, and the importer for
     an old database.
2. **WHOOP's sync and sign-in**, `install.sh`, the `health-data` skill and
   `dist/data/README.md`, and a trial on a copy of an existing deployment's data.
3. **Skills**: the practice half of the domain, written from what a coach does (and from
   the first agent's prompts and scripts, for what it was asked, not for its numbers),
   with personal details removed.
4. **Plugin, profile seeds and cron jobs**, and the trials of the Hermes behaviour we
   depend on:
   - a root-owned `external_dirs` skill cannot be patched, and a profile skill of the
     same name overrides it;
   - an entry-point plugin loads from a root-owned install, survives `hermes update`,
     and its prompt section appears;
   - with `SOUL.md` left out of `distribution_owned`, `hermes profile update` keeps the
     user's `SOUL.md`;
   - Hermes accepts a minimal `config.yaml`.
5. **Overlay history and the visibility jobs.**
6. **Migration.** Install next to the existing agent, move the data and `USER.md`,
   compare, switch the gateway. The old profile stays until the owner removes it.

Each milestone ends with tests passing and a commit reviewed by the owner.

## Risks

| Risk | Mitigation |
|---|---|
| An override of a core skill stops getting core improvements | `install.sh --upgrade` lists overrides whose core version changed; the user decides |
| `config.yaml` is kept on update, so new default keys never reach existing installs | core depends on few keys, with fixed paths; `--upgrade` prints what differs from the new default |
| A change to the core interface breaks the agent's own scripts and overrides | the interface is a versioned contract, with a release of overlap before removal |
| The always-on plugin section conflicts with what the user set in `SOUL.md` | write the section as defaults the user's persona and memory may override; keep it under 4,000 characters, with details in skills |
| The overlay history holds personal data (memories) | it stays on the machine, root-owned, never pushed; secrets excluded |
| Bundled Hermes skills unrelated to fitness clutter the profile | the starter config opts out of bundled skills |

### Checked later, not now

- **Hermes updates** could change behaviour we rely on: skill precedence, update
  semantics, plugin loading, prompt-section limits. Low risk, since the agent only gets
  better for the user; once the build works we pin `hermes_requires` and decide whether
  a smoke test is worth it. `/opt/hermes` may be shared with other agents on the host.

### Not ours

- **The curator** may archive agent-created skills it thinks are stale, overrides
  included. That is Hermes behaviour the user configures, and it never touches core
  skills in `external_dirs`.
