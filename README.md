# ScoutOS

Self-hosted software that finds video creators for whatever you promote, checks that they are real, and helps you email them, agree a price and measure what the video brought in. It works for game servers, indie games, SaaS, online shops, agencies and solo creators.

Everything runs on your machine, in one container with one SQLite database.

- **Finds** channels on YouTube, Twitch, Kick and TikTok, within the free YouTube quota.
- **Checks** the spoken language, engagement and audience, and scores each channel with three AI roles: a Scout, an Auditor who argues against it, and a Closer.
- **Learns** from every approval and rejection. Repeated reasons become filters, and good search terms run more often.
- **Shows its work**: watch the browser open channel pages and find contact details, and take over at any time.
- **Reaches out** with drafts you approve, follow-ups that stop on a reply, A/B-tested templates and price advice.
- **Proves results**: sponsored videos are checked for your link after 1 hour, 1 day, 7 days and 30 days, and you see the cost per user who stayed.

## Start

```sh
git clone https://github.com/<owner>/<repository>.git scoutos && cd scoutos
docker compose up -d --build
```

Open <http://localhost:8088>, create the admin account and choose **Explore the demo** or set up your own workspace. No API key is needed to start.

To use a published image instead, put `SCOUTOS_IMAGE=ghcr.io/<owner>/scoutos:latest` in `.env` and run `docker compose up -d`.

**ZimaOS and CasaOS:** choose *Install a customized app*, import [`docker-compose.yml`](docker-compose.yml), and set the image to the published one and the data folder to something like `/DATA/AppData/scoutos`.

## Go live

ScoutOS starts in a **dry run**: it can read, but nothing it would send leaves the server. When you are ready:

1. In **Integrations**, add a YouTube Data API key. Each service has a setup guide next to its form.
2. Optionally add an AI provider (Anthropic, OpenAI, Gemini, OpenRouter, or a local Ollama). Without one, scoring uses fixed rules.
3. Connect Gmail, Outlook or any SMTP/IMAP mailbox, then turn on **Email outreach** in Settings, Features.
4. Set `DRY_RUN=false` in `.env` and run `docker compose up -d`.

Every first email still needs a person to approve it. Emails go out between 10 AM and 6 PM in the creator's time, a few minutes apart, up to 30 a day. Anyone who answers STOP is never emailed again. You are responsible for following the email and advertising rules where you and your creators live.

## Settings

Copy [`.env.example`](.env.example) to `.env`. Every value is optional.

| Variable | Default | What it does |
| --- | --- | --- |
| `DRY_RUN` | `true` | Blocks every email, alert, CRM record and webhook |
| `OUTREACH_ENABLED` | `false` | Turns email outreach on for all workspaces. It can also be turned on per workspace. |
| `ENCRYPTION_KEY` | created for you | Encrypts saved credentials. **Keep a copy.** Otherwise it lives in `/data/.encryption_key`. |
| `PUBLIC_BASE_URL` | `http://localhost:8088` | Needed for Gmail and Outlook sign-in, and for links in alerts |
| `LLM_PROVIDER` | `none` | `anthropic`, `openai`, `gemini`, `openrouter` or `ollama` |
| `BACKUP_RETENTION_DAYS` | `14` | How long daily backups are kept |

Use HTTPS or a VPN if anyone outside your network can reach it. Browsers also need HTTPS to install ScoutOS as a phone app. See [SECURITY.md](SECURITY.md).

## Measure results

Send events from your game server, shop or app. The key is under **Settings, Tracking**.

```sh
curl -X POST http://localhost:8088/api/telemetry/event \
  -H "X-ScoutOS-Key: YOUR_KEY" -H "Content-Type: application/json" \
  -d '{"event": "signup", "code": "ALEX", "user_id": "42"}'
```

| Event | Send it when | Needs |
| --- | --- | --- |
| `signup` | someone joins, installs or signs up | `user_id` |
| `retained_d1` | they are active a day later | `user_id` |
| `retained_d7` | they are active a week later | `user_id` |
| `revenue` | they pay | `event_id`, `value`, `currency` |

`code` is the creator's tracking code, or the address they used: `alex.play.example.com` counts for `ALEX`. Send up to 500 events at once as a list. Repeats are ignored, so retries are safe.

## Back up and restore

A backup is written every day to `/data/backups`. `make backup` or **Settings, Backups** makes one now.

To restore: stop ScoutOS, delete `scoutos.db-wal` and `scoutos.db-shm` in the data folder, copy a backup over `scoutos.db`, and start it again. Use the same `ENCRYPTION_KEY`, or saved credentials can't be read.

`make update` backs up, gets the newest version and restarts.

## Good to know

- **Quota:** ScoutOS stops at 100 YouTube searches and 10,000 other units a day by default. Change the limits in `.env` if Google gives you more.
- **The browser** is ordinary headless Chromium with no disguise, and it does not bypass CAPTCHAs. When one appears, it pauses and asks you to take over.
- **TikTok** works only if TikTok approves you for its Research API.
- **Discord** uses an official bot or webhook. ScoutOS never automates a personal account.
- **Slurs and hate speech** are flagged by the AI provider and by phrases you add. The code ships without a word list, so without an AI provider only your phrases are checked.
- **Commands:** `docker compose exec scoutos python -m scoutos.cli --help` lists tools such as `reset-password`.

## Develop

`make setup`, then `make dev`. The API reference is at `/docs`. See [CONTRIBUTING.md](CONTRIBUTING.md).

Built with Python 3.12, FastAPI, SQLAlchemy, SQLite, React, Tailwind CSS and Playwright. [MIT licence](LICENSE).
