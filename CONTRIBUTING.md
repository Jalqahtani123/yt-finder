# Contributing

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node 22 and `make`.

```sh
make setup   # dependencies and Chromium
make hooks   # check for secrets before every commit
make dev     # API on :8088, web app on http://localhost:5173
make test    # what CI runs
```

Choose "Explore the demo" on first start. It needs no keys and never contacts anyone.

## Where things are

| Path | What it holds |
| --- | --- |
| `backend/scoutos/api` | HTTP routes. They check roles, call a module and commit. |
| `backend/scoutos/discovery`, `agents`, `learning` | Finding, scoring and learning from decisions |
| `backend/scoutos/outreach`, `promo` | Pitches, replies, negotiation, briefs, tracking |
| `backend/scoutos/integrations`, `llm` | Outside services |
| `backend/scoutos/presets` | One JSON file per niche. Adding a niche needs no code. |
| `frontend/src/pages` | One file or folder per view |
| `frontend/src/locales` | All interface text |

## Rules that matter

- **Dry run is absolute.** Any code that writes to an outside service must check it, and a test must prove it.
- **No write transaction stays open during a network call.** SQLite has one writer.
- **Channel text is untrusted.** Clean it and keep it inside its marked block in prompts.
- **Nobody is contacted without a person's approval.** The do-not-contact list always wins.
- **No CAPTCHA solving, stealth plugins or automated user accounts.** Pull requests that add these are declined.
- **No real people** in tests, demos or screenshots. Use `.example` addresses.

## Common changes

**Database:** edit `backend/scoutos/db/models.py`, then in `backend` run `../.venv/bin/alembic revision --autogenerate -m "what changed"` and read the result. Migrations run on start.

**Language:** copy `frontend/src/locales/en`, translate the values and register the folder in `frontend/src/lib/i18n.ts`.

**Integration:** add its fields and guide to `backend/scoutos/integrations/registry.py`, then its connection test. The setup form is built from that.
