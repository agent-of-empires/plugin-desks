#!/bin/sh
# The end-to-end rig: a real `aoe serve` with this checkout's plugin installed, a fake gh and
# a scripted fake claude. Nothing reaches GitHub or a model.
#
#   scripts/e2e/rig.sh up     fresh home, fixture, daemon, plugin; prints the dashboard URL
#   scripts/e2e/rig.sh down   stop the daemon and the fake agents
#   scripts/e2e/rig.sh env    print the environment the rig's aoe runs with (for debugging:
#                             eval "$(scripts/e2e/rig.sh env)"; aoe plugin logs ...)
#
# E2E_RIG (default /tmp/bdesk-e2e) holds the isolated home and the state the fakes read and
# write (state/gh-writes.jsonl is the log of every GitHub write). E2E_PORT (default 18480).
# AOE_BIN uses a local aoe binary; otherwise the AOE_VERSION release (default 1.29.0) is downloaded
# once into e2e-artifacts/cache and checked against its published sha256. up() first checks the host
# against aoe-plugin.toml's aoe_version and stops with what the plugin needs if the host is too old.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RIG=${E2E_RIG:-${TMPDIR:-/tmp}/bdesk-e2e}
PORT=${E2E_PORT:-18480}
AOE_VERSION=${AOE_VERSION:-1.29.0}
STATE=$RIG/state
PASSPHRASE=${E2E_PASSPHRASE:-desks-e2e-local}
# aoe puts unix sockets at $XDG_CONFIG_HOME/agent-of-empires/acp-workers/<16 hex>.control.sock;
# a path past the 108-byte socket limit makes every session fail with "runner control attach failed"
if [ $(( ${#RIG} + 75 )) -gt 107 ]; then
  echo "E2E_RIG is too long for aoe's unix sockets (${#RIG} chars; keep it under 32): $RIG" >&2
  exit 2
fi

# tmux and python3 where they are (Homebrew on macOS), taken before rig_env narrows PATH
TOOLS="$(dirname "$(command -v tmux || echo /usr/bin/tmux)"):$(dirname "$(command -v python3 || echo /usr/bin/python3)")"

rig_env() {
  # Everything aoe and its children see: a home of their own, its own tmux server (never the
  # caller's: TMUX would point tmux at it), and the fakes first on PATH.
  # GitHub credentials are dropped so even a stray real gh could not write anywhere.
  unset TMUX TMUX_PANE
  export AOE_TMUX_SOCKET="$RIG/tmux/aoe.sock" HOME="$RIG/home" XDG_CONFIG_HOME="$RIG/home/.config" XDG_DATA_HOME="$RIG/home/.local/share" \
    XDG_STATE_HOME="$RIG/home/.local/state" XDG_CACHE_HOME="$RIG/home/.cache" TMUX_TMPDIR="$RIG/tmux" \
    GH_CONFIG_DIR="$RIG/home/.config/gh" PATH="$RIG/bin:$TOOLS:/usr/local/bin:/usr/bin:/bin" \
    E2E_STATE="$STATE" DESK_GH="$RIG/bin/gh" DESK_E2E_NO_SANDBOX=1 AOE_BIN="$RIG/bin/aoe" \
    DESK_TICK="${DESK_TICK:-5}" DESK_NUDGE_GAP="${DESK_NUDGE_GAP:-3}" DESK_BATCH="${DESK_BATCH:-5}" DESK_WAIT="${DESK_WAIT:-5}" AOE_SERVE_PORT="$PORT" \
    DESK_DISK_FLOOR_GB="${DESK_DISK_FLOOR_GB:-0}" DESK_SANDBOX_DISK_FLOOR_GB="${DESK_SANDBOX_DISK_FLOOR_GB:-0}"
  unset GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN AOE_DAEMON_URL AOE_DAEMON_TOKEN || true
}

fetch_aoe() {
  if [ -n "${AOE_BIN:-}" ]; then echo "$AOE_BIN"; return; fi
  case $(uname -m) in aarch64|arm64) arch=arm64 ;; x86_64|amd64) arch=amd64 ;; *) echo "unsupported arch" >&2; exit 1 ;; esac
  cache="$ROOT/e2e-artifacts/cache"
  bin="$cache/aoe-$AOE_VERSION-linux-$arch"
  if [ ! -x "$bin" ]; then
    mkdir -p "$cache/dl"
    url="https://github.com/agent-of-empires/agent-of-empires/releases/download/v$AOE_VERSION/aoe-linux-$arch.tar.gz"
    curl -fsSL "$url" -o "$cache/dl/aoe.tar.gz"
    want=$(curl -fsSL "$url.sha256" | cut -d' ' -f1)
    got=$(sha256sum "$cache/dl/aoe.tar.gz" | cut -d' ' -f1)
    [ "$want" = "$got" ] || { echo "aoe download: sha256 mismatch" >&2; exit 1; }
    tar -xzf "$cache/dl/aoe.tar.gz" -C "$cache/dl"
    mv "$cache/dl/aoe-linux-$arch" "$bin"
    rm -rf "$cache/dl"
  fi
  echo "$bin"
}

down() {
  [ -d "$RIG/home" ] || return 0
  # the fakes first: an aoe call from one after the daemon stops starts a core-only daemon of its
  # own, which outlives the stop and would run a second worker in the next rig
  pkill -f "fake_claude.py $STATE" 2>/dev/null || true
  pkill -f "fake_review.py $STATE" 2>/dev/null || true
  ( rig_env; aoe serve --stop >/dev/null 2>&1 || true )
  [ -S "$RIG/tmux/aoe.sock" ] && ( rig_env; tmux -S "$AOE_TMUX_SOCKET" kill-server 2>/dev/null || true )
  # anything still running in the rig's environment (such a daemon, its worker, a pane), by the
  # tmux socket only the rig's processes carry, except this script and its caller (a shell that
  # ran `eval "$(rig.sh env)"`); Linux only
  [ -d /proc/self ] || return 0
  for _ in 1 2 3; do
    left=$(for p in /proc/[0-9]*; do
      n=${p#/proc/}
      if [ "$n" = $$ ] || [ "$n" = "$PPID" ]; then continue; fi
      if grep -qzx "AOE_TMUX_SOCKET=$RIG/tmux/aoe.sock" "$p/environ" 2>/dev/null; then echo "$n"; fi
    done)
    [ -n "$left" ] || return 0
    kill -9 $left 2>/dev/null || true
    sleep 1
  done
  return 0
}

# True when $1 is at least $2, comparing major.minor.patch as numbers (a pre-release suffix is not).
aoe_at_least() {
  i=1
  while [ "$i" -le 3 ]; do
    a=$(printf '%s' "$1" | cut -d. -f"$i" | cut -d- -f1); a=${a:-0}
    b=$(printf '%s' "$2" | cut -d. -f"$i" | cut -d- -f1); b=${b:-0}
    if [ "$a" -ne "$b" ]; then [ "$a" -gt "$b" ]; return; fi
    i=$((i + 1))
  done
}

# The host has to satisfy aoe-plugin.toml's aoe_version: aoe refuses a host below it (and an unknown
# capability, which is why the bound travels with the API the manifest asks for), and the CLI only
# repeats the daemon's generic "plugin preview failed" — say what is missing before starting.
check_pin() {
  need=$(sed -n 's/^aoe_version[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$ROOT/aoe-plugin.toml")
  floor=$(printf '%s' "$need" | sed -n 's/.*>=\([0-9][0-9.]*\).*/\1/p')
  [ -n "$floor" ] || return 0
  have=$AOE_VERSION
  if [ -n "${AOE_BIN:-}" ]; then
    have=$("$AOE_BIN" --version 2>/dev/null | awk '{print $2}')
    case $have in *[!0-9.]* | '') return 0 ;; esac # an odd binary: let the install answer
  fi
  aoe_at_least "$have" "$floor" && return 0
  cat >&2 <<EOF
e2e: aoe-plugin.toml requires aoe $need; this run has aoe $have.
Bump AOE_VERSION to the first release that satisfies it — the plugin API it asks
for ships with agent-of-empires/agent-of-empires#7766, not released yet — or point
AOE_BIN at a build of it.
EOF
  exit 1
}

up() {
  check_pin
  down
  AOE=$(fetch_aoe)
  rm -rf "$RIG/home" "$STATE" "$RIG/bin" "$RIG/tmux" "$RIG/projects"
  mkdir -p "$RIG/home" "$STATE" "$RIG/bin" "$RIG/tmux" "$RIG/projects"
  chmod 700 "$RIG/tmux"
  ln -s "$AOE" "$RIG/bin/aoe"
  # wrappers bake in the state path and the checkout
  cat > "$RIG/bin/gh" <<EOF
#!/bin/sh
E2E_STATE="$STATE" exec python3 "$ROOT/scripts/e2e/fake_gh.py" "\$@"
EOF
  # each orchestrator runs in its desk's own folder; a work or review session's agent only waits
  # for input (the fake orchestrators write the result files the session would)
  cat > "$RIG/bin/claude" <<EOF
#!/bin/sh
case "\$PWD" in
  */build/"Build desk") exec python3 "$ROOT/scripts/e2e/fake_claude.py" "$STATE" "$ROOT" "\$@" ;;
  */review/"Review desk") exec python3 "$ROOT/scripts/e2e/fake_review.py" "$STATE" "$ROOT" "\$@" ;;
esac
printf "> "
exec cat
EOF
  chmod +x "$RIG/bin/gh" "$RIG/bin/claude"
  python3 "$ROOT/scripts/e2e/fixture.py" "$STATE"

  # the registered project: its remote names the fixture repository (never fetched)
  git -C "$RIG/projects" init -q -b main widgets
  git -C "$RIG/projects/widgets" -c user.name=e2e -c user.email=e2e@example.invalid commit -q --allow-empty -m init
  git -C "$RIG/projects/widgets" remote add origin https://github.com/acme/widgets.git

  rig_env
  # the plugin's settings, as the settings page saved them when it had a switch per desk: the Review
  # desk off, which the first start takes over, so the rig runs the Build desk alone and shows a
  # desk that is off; the Review specs turn it on on its page, with a session for each open PR
  mkdir -p "$XDG_CONFIG_HOME/agent-of-empires"
  printf '[plugins."agent-of-empires.desks".settings]\ndesk_review = false\n' > "$XDG_CONFIG_HOME/agent-of-empires/config.toml"
  # passphrase auth: only a signed-in browser login makes a click's origin "dashboard", which
  # the worker requires before it posts (the token URL is a token holder, refused like a script)
  echo "$PASSPHRASE" > "$RIG/passphrase"
  AOE_SERVE_PASSPHRASE="$PASSPHRASE" $(command -v setsid || echo nohup) aoe serve --port "$PORT" --auth passphrase > "$RIG/serve.log" 2>&1 < /dev/null &
  i=0
  until aoe url >/dev/null 2>&1; do
    i=$((i + 1)); [ $i -lt 60 ] || { cat "$RIG/serve.log" >&2; echo "aoe serve did not come up" >&2; exit 1; }
    sleep 0.5
  done
  # a fresh home has not let aoe write agent hooks, and every session create is refused until it has
  aoe hooks approve < /dev/null > /dev/null
  aoe project add "$RIG/projects/widgets" > /dev/null
  sh "$ROOT/tools/stage.sh"
  aoe plugin install --dev "$ROOT/dist" --yes > "$RIG/install.log" 2>&1 || {
    cat "$RIG/install.log" >&2
    # The CLI only repeats the client's generic "plugin preview failed"; the daemon logged the cause.
    grep -h 'WARN plugin.install' "$XDG_CONFIG_HOME/agent-of-empires/debug.log" 2>/dev/null | tail -1 >&2
    exit 1
  }
  aoe url | tail -1 > "$RIG/url"
  cat "$RIG/url"
}

case "${1:-}" in
  up) up ;;
  down) down ;;
  env) rig_env; env | grep -E '^(HOME|XDG_[A-Z_]+|TMUX_TMPDIR|AOE_TMUX_SOCKET|GH_CONFIG_DIR|PATH|E2E_STATE|DESK_[A-Z_]+|AOE_SERVE_PORT|AOE_BIN)=' | sed 's/^/export /' ;;
  *) echo "usage: $0 up|down|env" >&2; exit 2 ;;
esac
