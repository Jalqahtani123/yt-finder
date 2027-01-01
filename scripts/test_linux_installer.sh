#!/usr/bin/env bash
# Opens the AppImage and the installed .deb on a virtual screen, checks the server, closes the window the way a person
# does, and checks that nothing is left running and the data is whole. Usage: test_linux_installer.sh <folder>
set -euo pipefail

fail() { echo "FAILED: $*" >&2; cat "$home"/scoutos/logs/scoutos.log >&2 2>/dev/null || true; exit 1; }

try() {
  home="$(mktemp -d)"
  echo "== $1"
  XDG_DATA_HOME="$home" XDG_CONFIG_HOME="$home/config" APPIMAGE_EXTRACT_AND_RUN=1 "$@" &
  local app=$! window="" url=""
  for _ in $(seq 120); do
    for port in $(seq 8088 8097); do
      case "$(curl -fs -m 2 "http://127.0.0.1:$port/api/health" || true)" in
        *'"status":"ok"'*) url="http://127.0.0.1:$port"; break 2 ;;
      esac
    done
    sleep 0.5
  done
  [ -n "$url" ] || fail "the server did not answer"
  for _ in $(seq 40); do
    window="$(wmctrl -l | awk '$NF == "ScoutOS" {print $1}')"
    [ -n "$window" ] && break
    sleep 0.25
  done
  [ -n "$window" ] || fail "there is no window"
  sleep 3
  if [ -n "${PICTURES:-}" ]; then import -window root "$PICTURES/$(basename "$1").png" || true; fi
  wmctrl -i -c "$window" # the same as clicking the cross
  for _ in $(seq 60); do kill -0 "$app" 2>/dev/null || break; sleep 0.5; done
  kill -0 "$app" 2>/dev/null && fail "the app did not close"
  for _ in $(seq 40); do pgrep -f scoutos-sidecar >/dev/null || break; sleep 0.5; done
  pgrep -af scoutos-sidecar && fail "the server is still running"
  [ -s "$home/scoutos/scoutos.db" ] && [ -f "$home/scoutos/.encryption_key" ] || fail "no data was saved"
  [ ! -e "$home/scoutos/scoutos.db-wal" ] || fail "the database was not closed properly"
  echo "ok: $url"
}

if [ -z "${DISPLAY:-}" ]; then exec xvfb-run -a -s "-screen 0 1360x900x24" "$0" "$@"; fi
openbox >/dev/null 2>&1 &
folder="$(cd "$1" && pwd)"
chmod +x "$folder"/*.AppImage
try "$folder"/*.AppImage
sudo apt-get install -y --no-install-recommends "$folder"/*.deb >/dev/null
try scoutos-desktop
