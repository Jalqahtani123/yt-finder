.DEFAULT_GOAL := help
PY := .venv/bin/python

help: ## Show this list
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-9s %s\n", $$1, $$2}'

setup: ## Install everything needed for development (uv and Node 22 required)
	cd backend && UV_PROJECT_ENVIRONMENT=../.venv uv sync --frozen
	cd frontend && npm ci
	$(PY) -m playwright install chromium

dev: ## Run the API on :8088 and the web app on :5173, both reloading
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && ../.venv/bin/python -m scoutos.cli serve --reload) & \
	(cd frontend && npm run dev) & wait

test: ## Run the linters, tests and web build
	cd frontend && npm run lint && npm test && npm run build
	cd backend && ../.venv/bin/ruff check . && ../.venv/bin/ruff format --check . && ../.venv/bin/pytest
	$(PY) scripts/check_contrast.py
	$(PY) scripts/check_secrets.py

build: ## Build the Docker image
	docker compose build

backup: ## Back up the database, in Docker if it is running there
	@if [ -n "$$(docker compose ps -q scoutos 2>/dev/null)" ]; then \
	  docker compose exec scoutos /entrypoint.sh python -m scoutos.cli backup; \
	else cd backend && ../.venv/bin/python -m scoutos.cli backup; fi

update: ## Get the newest version, back up and restart
	./update.sh

desktop: ## Build the desktop installers for this computer's system
	cd frontend && npm ci && npm run build
	cd backend && UV_PROJECT_ENVIRONMENT=../.venv uv run --frozen --group desktop pyinstaller --noconfirm \
	  --distpath ../desktop/src-tauri/binaries scoutos_sidecar.spec
	cd desktop && npm ci && npx tauri build

hooks: ## Check for secrets before every commit
	@printf '#!/bin/sh\nexec python3 scripts/check_secrets.py --staged\n' > .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit && echo "Pre-commit check installed."

.PHONY: help setup dev test build backup update desktop hooks
