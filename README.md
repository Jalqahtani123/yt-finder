# ScoutOS

Self-hosted software that finds things, scores them, learns from your decisions and helps you get in touch. Find video creators, cafes and venues on a map, local businesses, websites, products, or anything a plugin can look up.

Everything runs on your machine, in one container with one SQLite database.

- **Finds anything.** Creators on YouTube, Twitch, Kick and TikTok. Places anywhere in the world, from OpenStreetMap. Websites, spreadsheets, and whatever you add with a [plugin](#build-a-plugin-in-5-minutes).
- **Shows it on a live map.** Draw a circle, run a finder, and watch pins drop in as each result is scored.
- **Checks and learns.** AI or plain rules score each result and say why. Repeated rejections become filters.
- **Goes deeper on creators.** It listens to what they say, and an Auditor argues against every pick. Later it checks that your link stayed in the video.
- **Reaches out** with drafts you approve, follow-ups that stop on a reply, and price advice.
- **Works with AI agents.** Every finder is an [MCP](https://modelcontextprotocol.io) tool, and ScoutOS can use tools from other MCP servers.

## Start

```sh
git clone https://github.com/<owner>/<repository>.git scoutos && cd scoutos
docker compose up -d --build
```

Open <http://localhost:8088>, create the admin account and choose **Explore the demo** or set up your own workspace. No API key is needed to start.

Or run the published image, with no files to download:

```sh
docker run -d --name scoutos --init --restart unless-stopped \
  -p 8088:8088 -v scoutos-data:/data ghcr.io/<owner>/scoutos:latest
```

To use the published image with Compose, put `SCOUTOS_IMAGE=ghcr.io/<owner>/scoutos:latest` in `.env`.

**ZimaOS and CasaOS:** choose *Install a customized app*, import [`docker-compose.yml`](docker-compose.yml), and set the image to the published one and the data folder to something like `/DATA/AppData/scoutos`.

## Find something

- **On the map:** open **Map, Search an area**, click a spot, set the distance, choose what to look for and press **Find here**.
- **From Command center or Plugins:** press a finder's name and fill in its form. *CSV Import* takes a spreadsheet and fills in missing contacts.
- **In your own words:** with an AI provider connected, type something like "independent bookshops in Porto that host events". The AI chooses which finders to run.

Results join the review queue. Approve one and you can draft an email to it.

> **Map services have rules.** Places come from volunteer-run servers with limited capacity. Read the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) and the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) before you rely on them. In short: only searches a person starts, at most one request a second for your whole installation, no bulk or scheduled lookups, no autocomplete, no reselling, and visible credit to OpenStreetMap. ScoutOS paces and remembers requests to help you keep to this, but you are responsible for your use. The two default Overpass servers are run by other volunteers, and the main one, `overpass-api.de`, is not for commercial use.
>
> For heavy or commercial use, run your own servers or pay a provider. Change the addresses in **Plugins, Map Places Scout, Settings** and in `MAP_TILE_URL`. No update is needed. Map data is © OpenStreetMap contributors, under the [ODbL](https://opendatacommons.org/licenses/odbl/).

## Build a plugin in 5 minutes

A plugin is a folder with two files. ScoutOS makes the forms, result cards, filters, map pins and MCP tool from them.

**1.** Create `shop-finder/scoutos-plugin.json`:

```json
{
  "id": "shop-finder",
  "name": "Shop Finder",
  "version": "1.0.0",
  "license": "MIT",
  "description": "Finds shops in the example directory.",
  "category": "source",
  "permissions": ["network"],
  "network_hosts": ["api.example.com"],
  "capabilities": ["search"],
  "input_schema": {
    "type": "object",
    "properties": { "query": { "type": "string", "title": "Search for" } }
  },
  "entity_schema": { "entity_type": "business", "fields": [{ "key": "category", "label": "Category", "filter": true }] }
}
```

**2.** Create `shop-finder/plugin.py`:

```python
from scoutos_sdk import Entity, Plugin

class ShopFinder(Plugin):
    def search(self, query):
        for shop in self.http.get("https://api.example.com/shops", params=query).json():
            yield Entity("business", shop["id"], shop["name"], url=shop["website"],
                         attributes={"category": shop["kind"]})
```

**3.** Open **Plugins, Install plugin** and upload the folder as a ZIP, or give its Git address. Review what it may do, install it, and press **Run**.

[`examples/plugins/repo-finder`](examples/plugins/repo-finder) is a complete one to copy. The [plugin guide](docs/PLUGIN_SDK.md) covers enriching, scoring, actions, exports, permissions and publishing.

Installed plugins run in a separate, locked-down process and reach the web only through ScoutOS. That limits the damage a bad one can do, but does not make it trustworthy: install from people you trust.

## Connect AI agents

**Let an agent use ScoutOS.** In **Integrations, AI agents**, create an access token. For Claude Code:

```sh
claude mcp add --transport http scoutos http://localhost:8088/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

Any client that speaks MCP over Streamable HTTP and can send a bearer token works, including front ends for local models. Tools appear and disappear with the switches on the Plugins page. An agent can search and enrich, but only you can approve results or send email. Some hosted assistants need a public HTTPS address or OAuth sign-in, which ScoutOS does not offer.

**Let ScoutOS use other tools.** Add an MCP server's address in the same place. Tools marked read-only are switched on; you choose the rest. In a dry run only read-only tools are called. Servers that must be started as a local program are not supported.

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
| `WEB_CONTACT` | | Added to plugin requests, so map services can reach you |
| `MAP_TILE_URL` | OpenStreetMap | Any tile server you may use |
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
- **Point and ask** lets you click a spot on the live page and tell the AI what to do there. It acts only on spots you point at, types only text you give it or details already found, stays on the allowlist, and leaves passwords, card details and CAPTCHAs to you. In dry-run mode it does not send forms. Your own mouse is never controlled.
- **TikTok** works only if TikTok approves you for its Research API.
- **Discord** uses an official bot or webhook. ScoutOS never automates a personal account.
- **Slurs and hate speech** are flagged by the AI provider and by phrases you add. The code ships without a word list, so without an AI provider only your phrases are checked.
- **Commands:** `docker compose exec scoutos python -m scoutos.cli --help` lists tools such as `reset-password`.

## How it fits together

```mermaid
flowchart LR
  subgraph Finders
    C["Creator pipeline<br>YouTube, Twitch, Kick, TikTok"]
    P["Plugins<br>map, web, CSV, yours"]
    M["Outside MCP tools"]
  end
  D["Discovery agent"] --> P & M
  A["AI agents"] -- "/mcp" --> P
  C --> F["Filter, de-duplicate, score"]
  P --> F
  M --> F
  F --> Q["Review queue and map"]
  Q -- "decisions" --> F
  Q --> O["Outreach and results"]
```

| Part | Where |
| --- | --- |
| Results of any type, their filters and review | `backend/scoutos/entities` |
| Plugin loader, sandbox and built-in plugins | `backend/scoutos/plugins` |
| MCP server and client | `backend/scoutos/mcp` |
| Creator search, checks and learning | `backend/scoutos/discovery`, `agents`, `learning` |
| Outreach, briefs and tracking | `backend/scoutos/outreach`, `promo` |
| Web app | `frontend/src` |

Creators keep their own detailed table. A read-only database view lists them together with every other result.

## Develop

`make setup`, then `make dev`. The API reference is at `/docs`. See [CONTRIBUTING.md](CONTRIBUTING.md).

Built with Python 3.12, FastAPI, SQLAlchemy, SQLite, React, Tailwind CSS, Leaflet and Playwright. [MIT licence](LICENSE).
