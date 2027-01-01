#!/usr/bin/env bash
# Installs ScoutOS with Docker and starts it. Safe to run again: your data and settings are never changed.
set -euo pipefail

say() { printf '%s\n' "$*"; }
stop() { printf '\nScoutOS was not started. %s\n' "$*" >&2; exit 1; }

# A value from the environment, or from .env, or the default. The same order Docker Compose uses.
setting() {
  local value="${!1:-}"
  if [ -z "$value" ] && [ -f .env ]; then
    value="$(sed -n "s/^[[:space:]]*$1=//p" .env | tail -n 1 | tr -d '\r' | sed 's/[[:space:]]#.*$//; s/[[:space:]]*$//; s/^"\(.*\)"$/\1/')"
    value="${value#\'}"; value="${value%\'}"
  fi
  printf '%s' "${value:-${2:-}}"
}

check_docker() {
  command -v docker >/dev/null || stop "Docker is not installed. Get it at https://docs.docker.com/get-docker/"
  docker compose version >/dev/null 2>&1 || stop "Docker Compose is missing. See https://docs.docker.com/compose/install/"
  docker info >/dev/null 2>&1 || stop "Docker is not running, or you may not use it. Start Docker, or try: sudo $0"
}

wait_until_ready() {
  say "Waiting for ScoutOS to be ready"
  for _ in $(seq 120); do
    if docker compose exec -T scoutos python -c \
      'import urllib.request as r; r.urlopen("http://127.0.0.1:8088/api/health", timeout=4)' >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  docker compose logs --tail 30 scoutos >&2 || true
  stop "It did not answer in time. The last lines of its log are above."
}

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")"
  check_docker
  local data port image
  data="$(setting SCOUTOS_DATA ./data)"
  port="$(setting SCOUTOS_PORT 8088)"
  image="$(setting SCOUTOS_IMAGE)"
  case "$data" in */*) mkdir -p "$data" ;; esac # a plain name is a Docker volume, which Docker creates

  if [ -n "$image" ]; then
    say "Getting $image"
    docker compose pull
    docker compose up -d
  else
    say "Building ScoutOS. The first time takes a few minutes"
    docker compose up -d --build
  fi
  wait_until_ready

  say ""
  say "ScoutOS is running: http://localhost:$port"
  say ""
  if [ -z "$(setting ENCRYPTION_KEY)" ]; then
    say "Keep a copy of $data/.encryption_key somewhere safe. Without it, saved API keys and"
    say "passwords cannot be read again, not even from a backup."
  fi
  say "To update later, run ./update.sh"
}

main "$@"
