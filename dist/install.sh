#!/usr/bin/env bash
# Install or upgrade fitbot. Run as root from the dist/ directory of a checkout:
#
#   sudo ./install.sh --agent-user NAME [--hermes /usr/local/bin/hermes]
#                     [--hermes-home DIR] [--hermes-runtime-dir DIR]
#                     [--deliver PLATFORM:CHAT_ID] [--web [HOST:PORT]] [--web-url URL]
#                     [--session-webhook [PORT]] [--webhook-profile NAME]
#
# --deliver is where the check-ins send their messages. It is kept in
# /etc/fitbot/agent.conf and applied after every profile update, because an update
# replaces the shipped check-ins' definitions, delivery target included.
#
# --web installs the optional web app, fitbot-web, as the OS user fitbot_web, listening on
# HOST:PORT (127.0.0.1:8793 unless given). The choice is kept in /etc/fitbot/web.conf, so
# an upgrade without the flag keeps the web app and its address. Put it behind the host's
# reverse proxy, on a private network: it has no accounts of its own.
#
# --web-url is where the person opens it (https://host[:port]), kept in the same file;
# with it, the agent's tools give the link to a session. It installs the web app too.
#
# --session-webhook makes the web app tell the agent when a session is started from a
# workout, so it plans the day's sets, and when one is finished, so it debriefs it: it
# enables the Hermes webhook of the profile that talks to the person (--webhook-profile,
# `fitbot` unless given) on 127.0.0.1:PORT (8644 unless given), adds a route there for
# each that starts the agent with the session's id and delivers its reply to --deliver
# (which it therefore needs), and gives the web app the routes' secrets, which Hermes
# generates, in /etc/fitbot/web-webhook.conf (root only). Kept across upgrades: an
# upgrade adds a route that is missing. Restart that profile's gateway afterwards.
#
# Safe to run again: that is the upgrade. It installs the core root-owned in /opt/fitbot,
# creates the OS users and directories, starts the data service, and installs (or
# updates) the agent's Hermes profile `fitbot` for the agent user. It never enables the
# WHOOP integration or starts the agent's gateway: those are deliberate steps
# (see data/README.md).
set -euo pipefail

PREFIX=/opt/fitbot
DATA=/srv/fitbot
AGENT_USER=""
HERMES=/usr/local/bin/hermes
HERMES_HOME_OPT=""
RUNTIME_DIR=""
DELIVER=""
WEB=""
WEB_URL=""
HOOK_PORT=""
HOOK_PROFILE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --agent-user) AGENT_USER="$2"; shift 2 ;;
    --hermes) HERMES="$2"; shift 2 ;;
    --hermes-home) HERMES_HOME_OPT="$2"; shift 2 ;;
    --hermes-runtime-dir) RUNTIME_DIR="$2"; shift 2 ;;
    --deliver) DELIVER="$2"; shift 2 ;;
    --web)
      if [ $# -gt 1 ] && [[ "$2" != --* ]]; then WEB="$2"; shift 2; else WEB=127.0.0.1:8793; shift; fi ;;
    --web-url) WEB_URL="${2%/}"; shift 2 ;;
    --session-webhook)
      if [ $# -gt 1 ] && [[ "$2" != --* ]]; then HOOK_PORT="$2"; shift 2; else HOOK_PORT=8644; shift; fi ;;
    --webhook-profile) HOOK_PROFILE="$2"; shift 2 ;;
    -h|--help) sed -n '2,33p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

die() { echo "install.sh: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run as root"
[ -n "$AGENT_USER" ] || die "--agent-user is required (the OS user the agent runs as)"
id "$AGENT_USER" >/dev/null 2>&1 || die "no such user: $AGENT_USER"
# The agent must not be able to get root: root and admins could change the core.
[ "$(id -u "$AGENT_USER")" -ne 0 ] || die "the agent user must not be root"
for g in sudo wheel admin docker lxd libvirt; do
  if id -nG "$AGENT_USER" | tr ' ' '\n' | grep -qx "$g"; then
    die "the agent user is in the group $g, which can get root; use another user"
  fi
done
command -v systemctl >/dev/null || die "systemd is required"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Python 3.11 or newer is required"
[ -x "$HERMES" ] || die "Hermes not found at $HERMES (pass --hermes)"
command -v sqlite3 >/dev/null || die "the sqlite3 command is required (the skills read the data with it)"
SRC="$(cd "$(dirname "$0")" && pwd)"
[ -f "$SRC/lib/fitbot/__init__.py" ] || [ -d "$SRC/lib/fitbot" ] || die "run from fitbot's dist/ directory"

AGENT_HOME="$(getent passwd "$AGENT_USER" | cut -d: -f6)"
AGENT_GROUP="$(id -gn "$AGENT_USER")"
HERMES_HOME="${HERMES_HOME_OPT:-$AGENT_HOME/.hermes}"

echo "== groups and users"
for g in fitbot_ingest fitbot_read; do
  getent group "$g" >/dev/null || groupadd --system "$g"
done
ensure_user() {  # name home groups
  if ! id "$1" >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$2" --no-create-home --shell /usr/sbin/nologin "$1"
  fi
  [ -n "$3" ] && usermod -a -G "$3" "$1"
  return 0
}
ensure_user fitbot_data "$DATA/data" ""
ensure_user fitbot_whoop "$DATA/whoop" "fitbot_ingest,fitbot_read"
usermod -a -G fitbot_ingest,fitbot_read "$AGENT_USER"

echo "== the core, root-owned, in $PREFIX"
mkdir -p "$PREFIX"
rsync -a --delete --exclude '__pycache__' --exclude 'tests' \
  "$SRC/" "$PREFIX/"
chown -R root:root "$PREFIX"
chmod -R go-w "$PREFIX"
for tool in health-ingest fitbot-watch fitbot-whoop fitbot-mcp fitbot-web; do
  ln -sfn "$PREFIX/bin/$tool" "/usr/local/bin/$tool"
done

echo "== data directories"
mkdir -p "$DATA"
chown root:root "$DATA"; chmod 0755 "$DATA"
install -d -o fitbot_data -g fitbot_read -m 2750 "$DATA/data"
install -d -o fitbot_whoop -g fitbot_whoop -m 0700 "$DATA/whoop"
install -d -o fitbot_whoop -g fitbot_whoop -m 0700 "$DATA/whoop/queue"
# The database is readable by fitbot_read only, never writable but by the data service.
if [ -f "$DATA/data/health.db" ]; then
  chown fitbot_data:fitbot_read "$DATA/data/health.db"; chmod 0640 "$DATA/data/health.db"
fi

echo "== settings an admin may change, outside the core so upgrades keep them"
install -d -m 0755 /etc/fitbot
[ -f /etc/fitbot/whoop.toml ] || install -m 0644 "$PREFIX/config/whoop.toml" /etc/fitbot/whoop.toml

echo "== systemd units"
for unit in fitbot-data.socket fitbot-data.service fitbot-whoop-sync.service \
            fitbot-whoop-sync.timer fitbot-whoop-sync.path fitbot-whoop-webhook.service; do
  install -m 0644 "$PREFIX/system/$unit" "/etc/systemd/system/$unit"
done
sed -e "s|@AGENT_USER@|$AGENT_USER|g" -e "s|@AGENT_GROUP@|$AGENT_GROUP|g" \
    -e "s|@AGENT_HOME@|$AGENT_HOME|g" -e "s|@HERMES_HOME@|$HERMES_HOME|g" \
    -e "s|@HERMES@|$HERMES|g" "$PREFIX/system/fitbot-agent.service.in" \
    > /etc/systemd/system/fitbot-agent.service
if [ -n "$RUNTIME_DIR" ]; then
  sed -i "/^Environment=PATH=/a Environment=HERMES_RUNTIME_DIR=$RUNTIME_DIR" \
    /etc/systemd/system/fitbot-agent.service
fi
TZ_NAME="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
if [ -n "$TZ_NAME" ]; then
  sed -i "/^Environment=PATH=/a Environment=TZ=$TZ_NAME" /etc/systemd/system/fitbot-agent.service
fi
systemctl daemon-reload
systemctl enable --now fitbot-data.socket
# A running service keeps old code until restarted; restart it so an upgrade takes effect.
systemctl try-restart fitbot-data.service fitbot-whoop-webhook.service || true

echo "== the web app (optional)"
if [ -n "$WEB" ] || [ -n "$WEB_URL" ]; then
  # What is not given now stays as it was set before.
  old_listen="$(sed -n 's/^FITBOT_WEB_LISTEN=//p' /etc/fitbot/web.conf 2>/dev/null || true)"
  old_url="$(sed -n 's/^FITBOT_WEB_URL=//p' /etc/fitbot/web.conf 2>/dev/null || true)"
  WEB="${WEB:-${old_listen:-127.0.0.1:8793}}"
  WEB_URL="${WEB_URL:-$old_url}"
  [[ "$WEB" =~ ^[^:]+:[0-9]+$ ]] || die "--web takes HOST:PORT, not $WEB"
  [ -z "$WEB_URL" ] || [[ "$WEB_URL" =~ ^https?://[^/[:space:]]+(/[^[:space:]]*)?$ ]] \
    || die "--web-url takes https://host[:port], not $WEB_URL"
  { printf 'FITBOT_WEB_LISTEN=%s\n' "$WEB"
    [ -z "$WEB_URL" ] || printf 'FITBOT_WEB_URL=%s\n' "$WEB_URL"; } > /etc/fitbot/web.conf
  chmod 0644 /etc/fitbot/web.conf  # the agent's tools read the address
fi
if [ -f /etc/fitbot/web.conf ]; then
  ensure_user fitbot_web /nonexistent "fitbot_ingest,fitbot_read"
  install -m 0644 "$PREFIX/system/fitbot-web.service" /etc/systemd/system/fitbot-web.service
  systemctl daemon-reload
  systemctl enable fitbot-web.service >/dev/null 2>&1
  systemctl restart fitbot-web.service
  echo "fitbot-web listens on $(sed -n 's/^FITBOT_WEB_LISTEN=//p' /etc/fitbot/web.conf)"
  url="$(sed -n 's/^FITBOT_WEB_URL=//p' /etc/fitbot/web.conf)"
  echo "the agent links sessions to: ${url:-nothing (pass --web-url to give the address)}"
else
  echo "not installed (pass --web to install it)"
fi

echo "== the source whoop, registered for the WHOOP integration before anyone else can"
reply="$(printf '{"op":"register_source","source":"whoop"}\n' \
  | runuser -u fitbot_whoop -- /usr/bin/python3 "$PREFIX/bin/health-ingest" || true)"
case "$reply" in
  *'"ok": true'*|*'"ok":true'*) ;;
  *) die "could not register the source whoop for fitbot_whoop: $reply" ;;
esac

echo "== the agent's Hermes profile, for $AGENT_USER"
as_agent() {
  runuser -u "$AGENT_USER" -- env HOME="$AGENT_HOME" HERMES_HOME="$HERMES_HOME" \
    ${RUNTIME_DIR:+HERMES_RUNTIME_DIR="$RUNTIME_DIR"} PATH=/usr/local/bin:/usr/bin:/bin "$@"
}
PROFILE_DIR="$HERMES_HOME/profiles/fitbot"
if [ -d "$PROFILE_DIR" ]; then
  as_agent "$HERMES" profile update fitbot --yes
else
  as_agent "$HERMES" profile install "$PREFIX/profile" --name fitbot --yes
fi
# Where the check-ins deliver: given now, or kept from an earlier install.
if [ -n "$DELIVER" ]; then
  printf 'DELIVER=%s\n' "$DELIVER" > /etc/fitbot/agent.conf
elif [ -f /etc/fitbot/agent.conf ]; then
  DELIVER="$(sed -n 's/^DELIVER=//p' /etc/fitbot/agent.conf)"
fi
if [ -n "$DELIVER" ]; then
  for job in fitbot-morning fitbot-workout fitbot-nap fitbot-sources; do
    as_agent "$HERMES" -p fitbot cron edit "$job" --deliver "$DELIVER" >/dev/null
  done
  echo "check-ins deliver to $DELIVER"
fi
# Scheduled messages arrive as the agent wrote them, without Hermes's "Cronjob Response"
# header and footer: the check-ins say so themselves, and this makes it the default for
# any job scheduled later. Set on every run, so an upgrade restores it.
as_agent "$HERMES" -p fitbot config set cron.wrap_response false >/dev/null
echo "scheduled messages are delivered plain (cron.wrap_response false)"
if [ ! -f "$PROFILE_DIR/SOUL.md" ]; then
  install -o "$AGENT_USER" -g "$AGENT_GROUP" -m 0600 "$PREFIX/profile/SOUL.md" "$PROFILE_DIR/SOUL.md"
fi

echo "== telling the agent about started and finished sessions (optional)"
HOOK_CONF=/etc/fitbot/web-webhook.conf
kept() { sed -n "s/^$1=//p" "$HOOK_CONF" 2>/dev/null || true; }
if [ -n "$HOOK_PORT$HOOK_PROFILE" ] || [ -f "$HOOK_CONF" ]; then
  [ -f /etc/fitbot/web.conf ] || die "--session-webhook needs the web app (pass --web)"
  old_port="$(kept FITBOT_SESSION_WEBHOOK_URL | sed -n 's|^http://127\.0\.0\.1:\([0-9]*\)/.*|\1|p')"
  HOOK_PORT="${HOOK_PORT:-${old_port:-8644}}"
  HOOK_PROFILE="${HOOK_PROFILE:-$(kept FITBOT_SESSION_WEBHOOK_PROFILE)}"
  HOOK_PROFILE="${HOOK_PROFILE:-fitbot}"
  [[ "$HOOK_PORT" =~ ^[0-9]+$ ]] || die "--session-webhook takes a port, not $HOOK_PORT"
  [[ "$HOOK_PROFILE" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || die "not a profile name: $HOOK_PROFILE"
  if [ "$HOOK_PROFILE" = default ]; then hook_home="$HERMES_HOME"
  else hook_home="$HERMES_HOME/profiles/$HOOK_PROFILE"; fi
  [ -d "$hook_home" ] || die "no such Hermes profile: $HOOK_PROFILE"
  [[ "$DELIVER" =~ ^[a-z0-9_]+:.+$ ]] \
    || die "--session-webhook needs --deliver PLATFORM:CHAT_ID, where the debrief goes"
  hook() { as_agent "$HERMES" -p "$HOOK_PROFILE" "$@"; }
  hook config set platforms.webhook.enabled true >/dev/null
  hook config set platforms.webhook.extra.host 127.0.0.1 >/dev/null  # this machine only
  hook config set platforms.webhook.extra.port "$HOOK_PORT" >/dev/null
  # The profile that talks to the person schedules reminders too: plain, as the check-ins.
  hook config set cron.wrap_response false >/dev/null
  # Each route starts an agent run of its own, in the gateway, so the session's id reaches
  # it in the prompt. It has the profile's MCP servers, fitbot's tools among them.
  route() {  # NAME PROMPT: subscribes the route and prints its secret
    hook webhook subscribe "$1" --skills training,strength-training \
      --deliver "${DELIVER%%:*}" --deliver-chat-id "${DELIVER#*:}" --prompt "$2" >/dev/null
    local secret
    secret="$(as_agent /usr/bin/python3 -I -c 'import json, sys
print(json.load(open(sys.argv[1]))[sys.argv[2]]["secret"])' "$hook_home/webhook_subscriptions.json" "$1")"
    [[ "$secret" =~ ^[A-Za-z0-9_-]{20,}$ ]] || die "Hermes gave no usable webhook secret for $1"
    printf '%s' "$secret"
  }
  finished="$(route fitbot-session 'The person has just finished training session {session_id} in the web app, at {end_time}. Follow "After a session" in the strength-training skill (references/session.md): read it with get_session, compare it with its plan and with exercise_history, and coach them on it briefly. Say what is missing rather than guessing.')"
  started="$(route fitbot-session-start 'The person has just started training session {session_id} in the web app, from a saved workout, at {start_time}. Follow "A session started in the app" in the strength-training skill (references/next-workout.md): plan the day for this session and change its plan with update_session; the app shows the change as it is saved. Then tell them briefly what you changed and why.')"
  ( umask 077
    printf 'FITBOT_SESSION_WEBHOOK_URL=http://127.0.0.1:%s/webhooks/fitbot-session\n' "$HOOK_PORT"
    printf 'FITBOT_SESSION_WEBHOOK_SECRET=%s\n' "$finished"
    printf 'FITBOT_SESSION_START_WEBHOOK_URL=http://127.0.0.1:%s/webhooks/fitbot-session-start\n' "$HOOK_PORT"
    printf 'FITBOT_SESSION_START_WEBHOOK_SECRET=%s\n' "$started"
    printf 'FITBOT_SESSION_WEBHOOK_PROFILE=%s\n' "$HOOK_PROFILE" ) > "$HOOK_CONF"
  chmod 0600 "$HOOK_CONF"
  systemctl restart fitbot-web.service
  echo "started and finished sessions go to the profile $HOOK_PROFILE; restart its gateway to start its webhook"
else
  echo "not set up (pass --session-webhook to set it up)"
fi

echo
echo "fitbot is installed. Not done by this script, on purpose:"
echo "  - enable WHOOP:     see $PREFIX/data/README.md (keys, sign-in, units)"
echo "  - start the agent:  systemctl enable --now fitbot-agent.service"
echo "  - review check-ins: runuser -u $AGENT_USER -- $HERMES -p fitbot cron list (they arrive paused)"
