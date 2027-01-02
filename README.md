# ScoutOS

Self-hosted software that finds things, scores them, learns from your decisions and helps you get in touch. Find video creators, cafes and venues on a map, local businesses, websites, products, or anything a plugin can look up.

Everything runs on your machine, with one SQLite database. Use it as a [desktop app](#desktop-app) or in [Docker](#docker).

- **Finds anything.** Creators on YouTube, Twitch, Kick and TikTok. Places anywhere in the world, from OpenStreetMap. Websites, spreadsheets, and whatever you add with a [plugin](#build-a-plugin-in-5-minutes).
- **Shows it on a live map.** Draw a circle, run a finder, and watch pins drop in as each result is scored.
- **Checks and learns.** AI or plain rules score each result and say why. Repeated rejections become filters.
- **Goes deeper on creators.** It listens to what they say, and an Auditor argues against every pick. Later it checks that your link stayed in the video.
- **Reaches out** with drafts you approve, follow-ups that stop on a reply, and price advice.
- **Works with AI agents.** Every finder is an [MCP](https://modelcontextprotocol.io) tool, and ScoutOS can use tools from other MCP servers.

## Download, install and update

| | Best for | Install | Update |
| --- | --- | --- | --- |
| **Windows app** | Windows 10 and 11 | Get the file ending in `-setup.exe` from [Releases](../../releases/latest) and open it. There is an `.msi` too. | **Settings, Health and updates** |
| **Linux app** | Ubuntu 22.04, Debian 12 or newer, and similar | Get the `.AppImage` from [Releases](../../releases/latest), allow it to run, and open it. Or install the `.deb`. | The same |
| **Docker** | Servers, macOS, sharing with a team | `./install.sh` or, on Windows, `.\install.ps1` | `./update.sh` or `.\update.ps1` |
| **ZimaOS, CasaOS** | Home servers | Import [`docker-compose.zimaos.yml`](docker-compose.zimaos.yml) | See [below](#zimaos-and-casaos) |

Then create the admin account and choose **Explore the demo**, or set up your own workspace. No API key is needed to start.

**Updates never touch your data.** They replace the program only. Your database, settings, `.env`, plugins, backups and encryption key stay where they are. The app and the update scripts make a backup first. Every version also makes one before it changes the database. ScoutOS looks for a new version on GitHub twice a day. Set `UPDATE_CHECK=false` to stop that.

| | Your data is in |
| --- | --- |
| Windows app | `%APPDATA%\ScoutOS` |
| Linux app | `~/.local/share/scoutos` |
| Docker | `./data`, or `SCOUTOS_DATA` from `.env` |
| ZimaOS, CasaOS | `/DATA/AppData/scoutos/data` |

> Keep this folder on a local disk. SQLite's log does not work reliably on a network share (NFS or SMB).

> **Copy `.encryption_key` from that folder to a safe place.** Without it, saved API keys and passwords cannot be read again, not even from a backup.

### Desktop app

Nothing else needs to be installed. ScoutOS answers only to your own computer, and stops when you close the window. To keep finders running, turn on **Keep running when the window is closed** in the tray icon's menu. The live browser uses your Chrome, Chromium or Edge, or downloads a small browser the first time.

To change a setting such as `DRY_RUN`, choose **Open data folder** in the tray menu, edit `.env` there, and start ScoutOS again.

The installers are not signed with a paid certificate, so Windows may warn about an unknown publisher. Choose **More info, Run anyway**, and check the file against `SHA256SUMS.txt` if you want to be sure. Updates inside the app are always checked against the project's own signature.

### Docker

```sh
git clone https://github.com/<owner>/<repository>.git scoutos && cd scoutos
./install.sh
```

It builds ScoutOS, starts it and prints the address, normally <http://localhost:8088>. `docker compose up -d --build` does the same without the checks.

To use the published image instead of building, put `SCOUTOS_IMAGE=ghcr.io/<owner>/scoutos:latest` in `.env`. Or run it with no files at all:

```sh
docker run -d --name scoutos --init --restart unless-stopped \
  -p 8088:8088 -v scoutos-data:/data ghcr.io/<owner>/scoutos:latest
```

`./update.sh` gets the new version, backs up the database and restarts. If you changed a file that the update changes too, it stops and leaves everything as it was.

### ZimaOS and CasaOS

Choose **Install a customized app, Import** and paste [`docker-compose.zimaos.yml`](docker-compose.zimaos.yml). Use that file, not the normal one: those screens do not fill in values like `${SCOUTOS_DATA:-./data}`.

It downloads a finished image, so that image has to exist first. Once, before the first install:

1. **Publish it.** The repository's owner opens **Actions, Publish Docker image, Run workflow** on GitHub and waits until it is done. Every release does this too.
2. **Make it public.** On GitHub, open your profile, **Packages, scoutos, Package settings, Change visibility, Public**.
3. **Check that your server can get it.** In a terminal on the server: `sudo docker pull ghcr.io/<owner>/scoutos:latest`. If that works, the import works.

**"Failure to download app resources" or `ghcr.1panel.live: no such host`** both mean that the image could not be downloaded. ZimaOS users [report](https://community.zimaspace.com/t/european-users-blocked-by-forced-chinese-docker-mirrors-on-zimaos/8073) that it tries such a mirror after the normal download fails, so check steps 1 and 2 first. If the image is public and step 3 still fails, either:

- **Use Docker Hub**, if the owner [publishes there too](docs/RELEASING.md#optional-docker-hub): change the `image:` line to `docker.io/<account>/scoutos:latest`.
- **Build it on the server.** This needs nothing from `ghcr.io`, and no published image:

  ```sh
  sudo docker build --build-arg BUILDKIT_CONTEXT_KEEP_GIT_DIR=1 -t ghcr.io/<owner>/scoutos:latest https://github.com/<owner>/<repository>.git
  curl -fsSL https://raw.githubusercontent.com/<owner>/<repository>/main/docker-compose.zimaos.yml | sudo docker compose -f - up -d
  ```

- **Remove the mirror.** `sudo grep -rn 1panel /etc/docker /etc/containerd` shows whether it is set there. Make a copy of that file, take the mirror out, and run `sudo systemctl restart docker`, which restarts your other apps too.

To update, open the app's settings and install it again with the same values, or use a terminal:

```sh
cd /var/lib/casaos/apps/scoutos && sudo docker compose pull && sudo docker compose up -d
```

If you built it on the server, run the two build commands again instead.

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
| `UPDATE_CHECK` | `true` | Looks for a new version on GitHub |
| `IMPORT_MAX_MB` | `2048` | The largest backup that may be imported, once it is unpacked |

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

## Move, back up and restore

**Move to another computer.** Under **Settings, Backups**, press **Export everything** and enter your password. You get one ZIP with the database, encryption key, settings, plugins and files. On the other computer, press **Import backup** there, or on the page that asks for the first account. It works between Docker, ZimaOS, Windows and Linux, and into a newer version, but not into an older one.

- Before anything changes, ScoutOS shows what is in the file: when it was made, how many records it holds, whether it fits this version and whether it includes the encryption key.
- Importing replaces everything, including accounts. What was there is saved first, as `backups/before-import-….zip` in the data folder. To undo an import, import that file. The newest three are kept.
- ScoutOS checks the whole file and updates its database before it changes anything, then restarts itself. If something goes wrong, the earlier data is put back.
- **Keep the ZIP as safe as a password.** Whoever has it can read your saved API keys.
- Dry run is not carried over: the new copy uses its own setting, so that two copies never write to the same people. Addresses and ports stay as they are too.
- Settings from `.env` arrive in a `.env` in the data folder. What you set for the container itself comes first. If that includes `ENCRYPTION_KEY`, the import asks you to remove it.

**Take a copy of part of the data.** **Export** in the review queue and in Outreach saves chosen columns of the selected rows, the current view or everything as CSV or JSON.

**Backups.** The database is copied every day to `backups` in the data folder. `make backup` or **Settings, Backups** makes a copy now. To restore one, stop ScoutOS, delete `scoutos.db-wal` and `scoutos.db-shm` in the data folder, copy the backup over `scoutos.db`, and start it again. Use the same encryption key, or saved credentials can't be read.

## Forgot your password

Press **Forgot password?** on the sign-in page. ScoutOS writes `password-reset.txt` into its [data folder](#download-install-and-update), with your username and a code that works once, for 15 minutes. Enter it with a new password. Old passwords cannot be shown, because ScoutOS never stores them.

## Good to know

- **Keyboard:** press `?` for every key. `Ctrl K` (`⌘ K` on a Mac) finds any command, and `G` followed by a letter goes to a page, such as `G` `Q` for the review queue.
- **Later:** `S` in the queue snoozes a lead until a better moment, at 10 in the morning where the lead is.
- **Themes:** choose between Graphite, Paper, Forest and Midnight Ink under **Settings, Appearance**. A shared brief has its own light and dark page.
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
| Desktop window, and the server packaged for it | `desktop`, `backend/scoutos_sidecar.py` |

Creators keep their own detailed table. A read-only database view lists them together with every other result.

## Develop

`make setup`, then `make dev`. The API reference is at `/docs`. See [CONTRIBUTING.md](CONTRIBUTING.md), and [RELEASING.md](docs/RELEASING.md) for the installers.

Built with Python 3.12, FastAPI, SQLAlchemy, SQLite, React, Tailwind CSS, Leaflet and Playwright. [MIT licence](LICENSE).
