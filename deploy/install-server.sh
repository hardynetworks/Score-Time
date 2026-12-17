#!/usr/bin/env bash
# Score Time cloud server - one-command install / update for a Docker VPS.
#
#   curl -fsSL https://raw.githubusercontent.com/hardynetworks/Score-Time/main/deploy/install-server.sh | sudo bash
#
# (Private repo? Clone it first, then: sudo bash deploy/install-server.sh)
#
# Asks for the port, the address to listen on (your NetBird IP) and the public
# URL, then builds and starts the container. Run it again any time to update;
# it keeps your answers in $DIR/.env. Add --reconfigure to be asked again.
set -euo pipefail
# The whole script sits in { ... } so bash reads it all before running: the
# update step below rewrites this very file, and bash otherwise keeps reading
# the old file at an offset into the new one.
{

REPO="${SCORETIME_REPO:-https://github.com/hardynetworks/Score-Time.git}"
BRANCH="${SCORETIME_BRANCH:-main}"
DIR="${SCORETIME_DIR:-/opt/scoretime-server}"
RECONF=0; [ "${1:-}" = "--reconfigure" ] && RECONF=1
trap 'printf "\nCancelled.\n" >&2; exit 130' INT TERM

say()  { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }
# Prompts go to and come from the terminal even when this script is piped into
# bash (curl ... | sudo bash), where stdin is the script itself. With no
# terminal at all (cron, CI) the default is used.
if (: </dev/tty) 2>/dev/null; then HAVE_TTY=1; else HAVE_TTY=0; fi
ask() {
  local q="$1" def="$2" a=""
  if [ "$HAVE_TTY" = 1 ]; then
    printf '%s [%s]: ' "$q" "$def" >/dev/tty
    IFS= read -r a </dev/tty || exit 130     # Ctrl+C / Ctrl+D cancels the install
  fi
  echo "${a:-$def}"
}

[ "$(id -u)" -eq 0 ] || die "Run with sudo."
command -v docker >/dev/null || die "Docker isn't installed. See https://docs.docker.com/engine/install/"
docker compose version >/dev/null 2>&1 || die "The Docker Compose plugin is missing (docker compose)."
command -v git >/dev/null || { say "Installing git"; (apt-get update -qq && apt-get install -y -qq git) || die "Install git first."; }

# ---- code --------------------------------------------------------------------
if [ -d "$DIR/.git" ]; then
  say "Updating $DIR"
  git -C "$DIR" fetch -q origin "$BRANCH" && git -C "$DIR" checkout -q "$BRANCH" && git -C "$DIR" reset -q --hard "origin/$BRANCH"
else
  say "Downloading Score Time to $DIR"
  git clone -q --branch "$BRANCH" "$REPO" "$DIR"
fi
cd "$DIR"

# ---- settings ----------------------------------------------------------------
# Every outside command gets a time limit and no stdin: when this script is
# piped into bash, stdin is the script itself, and a stuck docker or netbird
# call must not freeze the prompts.
t() { timeout "$@" </dev/null 2>/dev/null; }
port_in_use() { t 5 ss -ltnH "( sport = :$1 )" | grep -q . ; }
# True when the thing on the port is our own Score Time container (a rerun),
# or when Docker doesn't answer in time (then we can't tell, so don't block).
port_is_ours() {
  local out rc=0
  out=$(t 10 docker ps --filter "publish=$1" --format '{{.Names}} {{.Image}}') || rc=$?
  if [ "$rc" = 124 ]; then warn "Docker didn't answer in 10s; skipping the port check."; return 0; fi
  grep -qi scoretime <<<"$out"
}
if [ ! -f .env ] || [ "$RECONF" = 1 ]; then
  # shellcheck disable=SC1091
  [ -f .env ] && . ./.env
  NB_IP=$(t 5 ip -4 -o addr show dev wt0 | awk '{print $4}' | cut -d/ -f1 | head -1 || true)
  [ -z "$NB_IP" ] && command -v netbird >/dev/null && NB_IP=$(t 10 netbird status | awk -F'[: /]+' '/NetBird IP/{print $3}' || true)
  echo
  echo "Score Time setup"
  echo "----------------"
  tries=0
  while :; do
    tries=$((tries + 1)); [ "$tries" -le 5 ] || die "No usable port chosen. Set SCORETIME_PORT in $DIR/.env or rerun with --reconfigure."
    PORT=$(ask "Port for Score Time on this server" "${SCORETIME_PORT:-8000}")
    [[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || { warn "Pick a number from 1024 to 65535."; continue; }
    echo "   checking port $PORT..."
    if port_in_use "$PORT" && ! port_is_ours "$PORT"; then warn "Port $PORT is already used by something else."; continue; fi
    break
  done
  if [ -n "$NB_IP" ]; then
    echo "Found this server's NetBird IP: $NB_IP (recommended, so only the NetBird proxy can reach the app)."
  elif t 10 docker ps --format '{{.Image}}' | grep -q '^netbirdio/'; then
    warn "This server runs NetBird itself (management/proxy containers) but isn't a NetBird peer yet."
    echo "   NetBird's reverse proxy reaches services through peers, so make this server a peer first:"
    echo "     curl -fsSL https://pkgs.netbird.io/install.sh | sh"
    echo "     netbird up --management-url https://<your NetBird domain> --setup-key <setup key>"
    echo "   then rerun this installer with --reconfigure; it will offer the new wt0 address."
    echo "   (Press Enter below to finish now with 127.0.0.1.)"
  else
    warn "No NetBird interface found. 127.0.0.1 only works with a proxy running on this same server."
  fi
  BIND=$(ask "Address to listen on" "${SCORETIME_BIND:-${NB_IP:-127.0.0.1}}")
  [ "$BIND" = "0.0.0.0" ] && warn "0.0.0.0 publishes the app on every interface, including your public IP (Docker bypasses ufw)."
  URL=$(ask "Public URL" "${SCORETIME_PUBLIC_URL:-https://scores.hardynetworks.net}")
  cat > .env <<ENV
SCORETIME_BIND=$BIND
SCORETIME_PORT=$PORT
SCORETIME_PUBLIC_URL=${URL%/}
ENV
  chmod 600 .env
  say "Saved settings to $DIR/.env"

  # Docker must start after NetBird, or binding to the NetBird IP fails at boot.
  if [ "$BIND" = "$NB_IP" ] && t 10 systemctl list-unit-files netbird.service >/dev/null \
     && [ ! -f /etc/systemd/system/docker.service.d/after-netbird.conf ]; then
    if [ "$(ask "Start Docker after NetBird at boot? (y/n)" "y")" = "y" ]; then
      mkdir -p /etc/systemd/system/docker.service.d
      printf '[Unit]\nAfter=netbird.service\nWants=netbird.service\n' > /etc/systemd/system/docker.service.d/after-netbird.conf
      systemctl daemon-reload
      say "Docker now waits for NetBird at boot (doesn't restart your other containers now)."
    fi
  fi
fi
# shellcheck disable=SC1091
. ./.env

# ---- build & start -----------------------------------------------------------
say "Building and starting the container"
docker compose up -d --build </dev/null
say "Waiting for it to answer"
for _ in $(seq 1 30); do
  if curl -fsS --max-time 5 "http://$SCORETIME_BIND:$SCORETIME_PORT/healthz" >/dev/null 2>&1; then OK=1; break; fi
  sleep 2
done
[ "${OK:-0}" = 1 ] || { docker compose logs --tail 40 </dev/null; die "It didn't start. Logs are above."; }

cat <<DONE

  Score Time is running on http://$SCORETIME_BIND:$SCORETIME_PORT

  Next, in NetBird (Networking > Reverse Proxy > Services > Add Service):
    Domain  ${SCORETIME_PUBLIC_URL#https://}
    Target  this server (peer), HTTP, port $SCORETIME_PORT
    Auth    off (the boards can't log in through SSO)
  Cloudflare: keep the DNS record grey-cloud (DNS only).

  Then open $SCORETIME_PUBLIC_URL        (phone app)
            $SCORETIME_PUBLIC_URL/demo   (virtual LED board)

  Update later:   sudo bash $DIR/deploy/install-server.sh
  Change port:    sudo bash $DIR/deploy/install-server.sh --reconfigure
  Logs:           cd $DIR && docker compose logs -f
DONE
exit 0
}
