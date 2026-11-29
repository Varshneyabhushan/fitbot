# Operating fitbot

What runs, how to install and upgrade it, how to enable WHOOP, and how to move an
existing WHOOP history in. For the design, see docs/plan.md.

## What runs

| Unit | As | Does |
|---|---|---|
| `fitbot-data.socket`, `fitbot-data.service` | `fitbot_data` | the only writer of `/srv/fitbot/data/health.db`, through `/run/fitbot/ingest.sock` |
| `fitbot-whoop-sync.service`, `.timer`, `.path` | `fitbot_whoop` | one WHOOP sync: hourly, and at once when a webhook event is queued |
| `fitbot-whoop-webhook.service` | `fitbot_whoop` | WHOOP's webhook receiver, on a local port the host's reverse proxy forwards to |
| `fitbot-agent.service` | the agent user | the Hermes gateway for the profile `fitbot` |
| `fitbot-web.service` (optional) | `fitbot_web` | the web app for strength training and its REST API, on a local port the host's reverse proxy serves |

The core is in `/opt/fitbot`, root-owned. Readers (the agent, the check-ins) open the
database read-only through the group `fitbot_read`; writers reach the socket through
the group `fitbot_ingest`.

## Install and upgrade

    sudo ./install.sh --agent-user NAME

Run it again to upgrade. It never enables WHOOP or starts the agent. Settings an admin
may change are in `/etc/fitbot/`, which upgrades keep.

## Start the agent

If the agent user's Hermes already runs a gateway that serves several profiles (Hermes's
default "multiplexer"), the profile `fitbot` is served by it: do not start
`fitbot-agent.service`. Route the chat to the profile instead, in that gateway's default
profile, and restart the gateway:

    hermes config set gateway.profile_routes '[{"name": "fitbot", "platform": "discord", "chat_id": "<channel id>", "profile": "fitbot"}]'

Removing the route sends the chat back. Otherwise, `systemctl enable --now
fitbot-agent.service` runs the profile's own gateway. Either way, set the profile's
model (`hermes -p fitbot model`), give the check-ins' delivery target to the installer
(`install.sh ... --deliver <platform>:<chat id>`; it is kept and reapplied on every
upgrade, which replaces the shipped check-ins' definitions), and resume them
(`hermes -p fitbot cron resume <id>`). Hermes installs a messaging platform's library on first use; under a
sandboxed gateway it cannot, so install it as the agent user first: `hermes pm install
--extra discord`.

## The web app (optional)

`install.sh --web` (or `--web HOST:PORT`, `127.0.0.1:8793` unless given) installs
`fitbot-web`: programs, workouts, exercises, the history of sessions and the session in
progress, from a phone. It has no accounts, so serve it only on a private network, for
example a reverse proxy bound to the host's tailnet address:

    https://training.example.ts.net {
        reverse_proxy 127.0.0.1:8793
    }

Give the address the person opens it at with `--web-url https://training.example.ts.net`:
the agent's tools then return a session's link (`url` on `start_session`, `get_session`
and `log_session`), so the agent can hand it over when a session starts.

The address and the link are kept in `/etc/fitbot/web.conf`; later upgrades keep both. To
remove it: `systemctl disable --now fitbot-web.service`, then delete
`/etc/fitbot/web.conf`.

### Telling the agent about finished sessions

`install.sh --session-webhook` makes the web app tell the agent when a session is
finished, so it sends a debrief at once. Name the profile that talks to the person if it
is not `fitbot` (`--webhook-profile default`), and the port if 8644 is taken
(`--session-webhook 8645`). It needs a delivery target for the debrief (`--deliver
<platform>:<chat id>`, given once and kept). It enables that profile's Hermes webhook on
`127.0.0.1`, adds the route `fitbot-session`, which starts the agent with the session's
id and the skill `strength-training`, and gives the web app the secret Hermes generated
for it. Then restart that profile's gateway; a gateway serving several profiles takes the
webhook in its default profile. That profile needs fitbot's skills and MCP server.

If the gateway cannot be reached, the web app retries for a few minutes, then logs it
(`journalctl -u fitbot-web`); the session is saved either way. To turn it off, delete
`/etc/fitbot/web-webhook.conf`, restart `fitbot-web`, and run
`hermes webhook remove fitbot-session` for that profile.

## Enable WHOOP

1. Register an app in WHOOP's developer dashboard, with a redirect URI (it need not
   serve anything) and the scopes `offline read:recovery read:cycles read:sleep
   read:workout read:profile read:body_measurement`.
2. Put its keys where only the integration can read them:

       sudo install -o fitbot_whoop -g fitbot_whoop -m 0600 /dev/null /srv/fitbot/whoop/whoop.env
       sudoedit /srv/fitbot/whoop/whoop.env     # WHOOP_CLIENT_ID=, WHOOP_CLIENT_SECRET=, WHOOP_REDIRECT_URI=

3. Sign in: `sudo -u fitbot_whoop fitbot-whoop sign-in` prints a link that works once,
   for ten minutes. Open it, approve, and pass the address WHOOP sent you to (even if
   the page did not load) to `sudo -u fitbot_whoop fitbot-whoop finish 'URL'`.
4. Start syncing: `sudo systemctl enable --now fitbot-whoop-sync.timer fitbot-whoop-sync.path`.
5. Optionally, the webhook: forward `https://<host>/whoop/webhook` to
   `127.0.0.1:8766`, register that URL in WHOOP's dashboard, set `webhook = true` in
   `/etc/fitbot/whoop.toml`, and `sudo systemctl enable --now fitbot-whoop-webhook.service`.

`fitbot-whoop` is `/opt/fitbot/bin/fitbot-whoop`.

## Move an existing WHOOP history in

From a database that kept WHOOP's records verbatim in `whoop_*` tables (`raw_json`):

    sudo -u fitbot_whoop /opt/fitbot/bin/fitbot-whoop import /path/to/old.db

The old database is opened read-only. Running it again writes nothing new.

**Tokens move; they are never copied.** WHOOP rotates the refresh token on every
refresh, so two syncs holding the same tokens break each other. Stop the old sync and
its webhook first, then move its `whoop.env` and token file into `/srv/fitbot/whoop/`
(owned by `fitbot_whoop`, mode `0600`, the tokens as `whoop_tokens.json`), then enable
the units above.

## Not yet

Nightly backups of the health database, signing in to WHOOP from chat, and the history
of the agent's own changes are planned (docs/plan.md) but not built yet.
