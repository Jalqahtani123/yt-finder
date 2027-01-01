#!/usr/bin/env bash
# Updates ScoutOS. Only the program changes: the data folder, .env, plugins and the encryption key are left alone.
set -euo pipefail

say() { printf '%s\n' "$*"; }
stop() { printf '\nNothing was updated. %s\n' "$*" >&2; exit 1; }

image_setting() {
  if [ -n "${SCOUTOS_IMAGE:-}" ]; then printf '%s' "$SCOUTOS_IMAGE"
  elif [ -f .env ]; then sed -n 's/^[[:space:]]*SCOUTOS_IMAGE=//p' .env | tail -n 1 | tr -d "\r\"' "
  fi
}

get_newest_source() {
  command -v git >/dev/null || stop "Git is not installed."
  git rev-parse --git-dir >/dev/null || stop "This folder was not made with git clone, so it cannot be updated here."
  git rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1 || stop "This branch does not follow one on GitHub. Try: git checkout main"
  say "Getting the newest version"
  git fetch --quiet || stop "GitHub could not be reached."
  # Like git pull --ff-only, but also refuses to replace files that Git ignores, such as .env or anything in data.
  git -c merge.autoStash=false merge --ff-only --no-overwrite-ignore '@{u}' ||
    stop "You have changed files that the update also changes. Your files are as they were. Save your changes elsewhere, or see them with: git status"
}

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")"
  command -v docker >/dev/null || stop "Docker is not installed."
  docker compose version >/dev/null 2>&1 || stop "Docker Compose is missing."
  docker info >/dev/null 2>&1 || stop "Docker is not running, or you may not use it. Try: sudo $0"

  if [ -n "$(image_setting)" ]; then
    docker compose pull || stop "The new image could not be downloaded."
  else
    get_newest_source
    docker compose build --pull || stop "The new version could not be built. The old one is still running."
  fi

  if [ -n "$(docker compose ps --quiet --status running scoutos 2>/dev/null)" ]; then
    say "Backing up the database"
    docker compose exec -T scoutos /entrypoint.sh python -m scoutos.cli backup ||
      stop "The backup failed, so the old version keeps running. Is the disk full?"
  fi
  exec ./install.sh
}

main "$@"
