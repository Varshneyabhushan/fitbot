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

Groups:

- `fitbot_read`: can read the database file. Holds the agent.
- `fitbot_ingest`: can connect to the ingest socket. Holds the agent and every
  integration user.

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
    config.yaml         minimal starter config: external_dirs, plugin, display, gateway
    cron/jobs.json      check-in jobs, arrive paused
  skills/               core skills, loaded through skills.external_dirs
  bin/                  core tools: health-query, health-ingest, nutrition and readiness
  lib/                  helper library for integrations: ingest client, OAuth, sync state
  plugin/               the fitbot plugin: the always-on coaching rules
  data/                 schema, migrations, views, the ingest service, backups, README.md
  integrations/whoop/   sync, webhook and sign-in service, run as fitbot_whoop when enabled
  system/               systemd units, the history timer, the fitbot command
  tests/
```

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

### Operations

The service exposes no SQL. Its operations are:

| Operation | Does |
|---|---|
| `register_source` | claims a source name (e.g. `googlefit`) for the caller's uid |
| `upsert` | inserts or updates records of one kind for a source the caller owns, keyed by `(source, source_id)` |
| `delete` | deletes records of a source the caller owns |
| `define_field` | documents an `extra` key: name, type, unit, description |
| `define_kind` | adds a new kind of entry for data no core table fits |
| `describe` | returns the core tables, kinds and defined fields |

### How the schema stays safe while `extra` stays open

- **Only migrations change the schema.** They ship in `dist/data/migrations`, are
  root-owned, and are run by the service at start. No request can run DDL.
- **Core columns are validated.** Each kind has a JSON Schema: types, units, ranges,
  required fields. An unknown top-level field is rejected with a pointer to `extra`.
- **`extra` is free-form.** It must be a JSON object, within size and depth limits, and
  is stored in a column with `CHECK (json_valid(extra))`. Anything an integration or the
  agent wants to keep goes there. Readers use `json_extract`.
- **Defined fields are documented, not enforced.** `define_field` makes a key
  discoverable to other skills. Defining one never changes the schema.
- **A source owns its rows.** Only the uid that registered `whoop` can write or delete
  `whoop` rows, so the agent cannot damage shipped integrations' data.
- **Everything is logged.** An `ingest_log` table records who wrote what and when.
- **Nightly backup** through SQLite's backup API, kept for a set number of days, so data
  writes are reversible too.

### Tables

Core kinds, independent of the source:

- `sleeps`, `recoveries`, `workouts`, `daily_strain`, `body_measurements`
- later: `meals`, `sets`

Every row has `source`, `source_id`, the core columns, `extra`, `written_by` and
`written_at`.

For data no core kind fits (mood, meditation, a new device's metric), the `entries`
table holds `kind`, `source`, `source_id`, `time`, `value`, `unit` and `extra`. The agent
creates new kinds with `define_kind`, without any schema change.

A kind or `extra` key that proves itself is promoted to a core column in a later
release, by a migration that copies the data across.

### Reads

Only writes go through the socket. The agent reads the database file directly,
read-only (`fitbot_read`), through `health-query` or `sqlite3 -readonly`, so every SQL
feature stays available:

- joins across kinds (sleep with recovery on the same day) and across sources
- `json_extract` on `extra`, in `WHERE` and `JOIN` clauses too
- joins with the agent's own database: `ATTACH 'file:…/health.db?mode=ro' AS h`

Core ships views for the common joins, such as a `daily` view of recovery, sleep and
strain per day, so skills don't repeat the same SQL.

A trial must confirm that read-only readers work with the journal mode we choose: in
WAL mode a reader also needs the `-shm` file.

### Same rules for core

A skill has no privileges of its own: it is text the agent follows, and every tool it
calls runs as the agent's OS user. So core skills and core tools write through
`health-ingest` like everything else, cannot change the schema, and cannot touch
another source's rows. Data the agent records from conversation (meals, manual
workouts) uses its own source, `chat`. Core using the same interface as the agent's own
code keeps that interface honest.

### How the agent learns to use it

Each reader gets its own document, and none of them copies the schema:

| For | What | Holds |
|---|---|---|
| the agent | the core skill `health-data` | when to read and when to write, example queries including joins, `extra` naming, adding a source or a kind |
| the agent, exact facts | `health-ingest describe`, `--help` | the live tables, kinds and defined fields, read from the database itself |
| humans | `dist/data/README.md` | how the service works, how to operate and restore it |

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
format, `health-query`'s output, and the table and column names. Changing any of them is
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

**The webhook is optional.** It needs a public HTTPS address, verifies each event with
an HMAC-SHA256 signature over the timestamp and body using the client secret, and only
triggers a sync sooner. The timer-driven sync works without it.

The current sync already implements the sign-in and refresh. Moving it into `dist/`
removes the hard-coded host paths and names, splits sign-in into the socket service, and
points the sync at the ingest socket instead of the database.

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
  map the data into the core kinds, put anything else in `extra` or a new kind, write
  the sync script, schedule it as a cron job.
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
| add data fields and new kinds of data | `extra`, `define_field`, `define_kind` |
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
  change in behaviour can be traced to its cause. Releases run `dist/tests`: calculation
  cases and skill scenarios.

## Milestones

1. **Data and WHOOP.**
   - `dist/data`: the source-independent schema with migrations and views, the ingest
     service, backups, and `health-query` rewritten on the new tables, with tests.
   - The `health-data` core skill and `dist/data/README.md`.
   - `dist/integrations/whoop`: today's sync and webhook, writing through ingest and
     running as `fitbot_whoop`, with its sign-in service, the account check, and
     `fitbot integration enable | disable | auth`.
   - `install.sh`: the users, folders and units for these pieces only.
   - Trial on an existing deployment, next to its live pipeline: a copy of the current data migrated
     across, and `health-query` compared with today's output.
2. **Core skills and tools**, written from today's `SOUL.md`, cron prompts and scripts,
   with personal details removed.
3. **Plugin, profile seeds and cron jobs**, and the trials of the Hermes behaviour we
   depend on:
   - a root-owned `external_dirs` skill cannot be patched, and a profile skill of the
     same name overrides it;
   - an entry-point plugin loads from a root-owned install, survives `hermes update`,
     and its prompt section appears;
   - with `SOUL.md` left out of `distribution_owned`, `hermes profile update` keeps the
     user's `SOUL.md`;
   - Hermes accepts a minimal `config.yaml`.
4. **Overlay history and the visibility jobs.**
5. **Migration.** Install next to the existing agent, move the data and `USER.md`,
   compare, switch the gateway. The old profile stays until the owner removes it.

Each milestone ends with tests passing and a commit reviewed by the owner.

## Risks

| Risk | Mitigation |
|---|---|
| An override of a core skill stops getting core improvements | `install.sh --upgrade` lists overrides whose core version changed; the user decides |
| `config.yaml` is kept on update, so new default keys never reach existing installs | core depends on few keys, with fixed paths; `--upgrade` prints what differs from the new default |
| A change to the core interface breaks the agent's own scripts and overrides | the interface is a versioned contract, with a release of overlap before removal |
| The always-on plugin section conflicts with what the user set in `SOUL.md` | write the section as defaults the user's persona and memory may override; keep it under 4,000 characters, with details in skills |
| Read-only readers fail in WAL mode | trial in milestone 1; fall back to a journal mode that works, or reads through the service |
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
