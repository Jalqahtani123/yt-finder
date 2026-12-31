# Plugin SDK

A plugin is a folder with two files. It can find things, add details, score results, act on them, or export them. ScoutOS builds its settings form, its run form and its results from the manifest, so you never write interface code.

- [Five-minute start](#five-minute-start)
- [Manifest](#manifest)
- [Python API](#python-api)
- [What a plugin can and cannot do](#what-a-plugin-can-and-cannot-do)
- [Publishing](#publishing)

## Five-minute start

Copy [`examples/plugins/repo-finder`](../examples/plugins/repo-finder), change it, then open **Plugins, Install plugin, Server folder** and enter its full path. To try a change, install the folder again.

`scoutos-plugin.json`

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
  "entity_schema": {
    "entity_type": "business",
    "fields": [{ "key": "category", "label": "Category", "badge": true, "filter": true }]
  }
}
```

`plugin.py`

```python
from scoutos_sdk import Entity, Plugin


class ShopFinder(Plugin):
    def search(self, query):
        for shop in self.http.get("https://api.example.com/shops", params=query).json():
            yield Entity(
                "business", shop["id"], shop["name"],
                url=shop["website"], city=shop["city"],
                contacts={"email": shop["email"]},
                attributes={"category": shop["kind"]},
            )
```

ScoutOS cleans, de-duplicates, filters and scores what you yield. Results appear while your plugin runs.

## Manifest

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Lower-case words joined by hyphens. It never changes. |
| `name`, `version`, `description` | yes | `version` is like `1.2.0` |
| `category` | yes | `source`, `map_layer`, `enricher`, `scorer`, `action` or `exporter`. Decides where it is listed. |
| `capabilities` | yes | What it implements. See the next table. |
| `permissions` | | What it needs. The admin sees these before installing. |
| `network_hosts` | | Hosts it connects to, such as `api.example.com` or `*.example.com`. The default is `["*"]`, shown as "any public website", so list them if you can. |
| `config_schema` | | Settings, once per workspace |
| `input_schema` | | Input for each search. Also the input of its MCP tool. |
| `entity_schema` | for search | What it finds and which fields it adds |
| `guide` | | Setup steps shown beside the settings |
| `notice`, `notice_url` | | Terms of a service you use, shown before every run |
| `timeout_seconds` | | 5 to 900. The default is 180. |
| `entry` | | The Python file. The default is `plugin.py`. |
| `author`, `license`, `homepage`, `sdk` | | `sdk` is 1 |

### Capabilities

| Capability | Method | Gives you |
| --- | --- | --- |
| `search` | `search(query)` | A Run button, a palette command and an MCP tool |
| `geo_plot` | `search(query)` | A place in the map's area search. `input_schema` must have `lat`, `lng` and `radius_m`. |
| `enrich` | `enrich(entity)` | An Enrich button on every result |
| `score` | `score(entities, goal)` | Scores new results of its type, in place of the built-in scoring |
| `action` | `action(action_id, entity)` | A button for each action in `entity_schema.actions` |
| `export` | `export(entities)` | A download |
| `stream_browser` | | Marks that it uses the live browser |

### Forms

`config_schema` and `input_schema` are JSON Schema objects. Each property is a `string`, `number`, `integer`, `boolean`, or an `array` of strings. `title`, `description`, `default`, `enum`, `examples`, `minimum`, `maximum`, `maxLength`, `pattern` and `required` all work. ScoutOS adds:

- `"secret": true` makes a password field. The value is encrypted, never shown again, and removed from your plugin's messages. It needs the `secrets` permission.
- `"format": "uri"` in `config_schema` lets the plugin connect to the address the admin enters, even on the local network.
- `"format": "file"` in `input_schema` makes a file picker. You receive the text, up to 3 MB.

### Entities

`entity_type` is `business`, `place`, `domain`, `product`, `person`, `job`, `event`, `creator` or `custom`. For `custom`, add `"label": {"one": "Podcast", "many": "Podcasts"}`.

Each item in `fields` has a `key`, a `label`, and a `type`: `text`, `number`, `url`, `rating`, `boolean`, `tags` or `date`. `badge` shows it beside the title, and `filter` offers it in the queue and in Learning Lab.

Results of type `creator` join the creator queue with its full review. Put `platform`, `subscribers` and `handle` in `attributes`.

`actions` add buttons: `{"id": "invite", "label": "Send invite", "confirm": "Send an invite to this shop?"}`.

## Python API

Define one subclass of `Plugin`. Python's standard library is available. For anything else, put pure-Python code in your folder.

| You call | You get |
| --- | --- |
| `self.config`, `self.dry_run` | Your settings, and whether changes are blocked |
| `self.http.get(url, params=, headers=, cache=, timeout=, retries=)` | A response with `.status`, `.ok`, `.text`, `.json()`, `.headers`, `.raise_for_status()`. `cache=3600` keeps the answer for an hour. |
| `self.http.post(url, json_body=, data=)` | The same. Refused during a dry run. |
| `self.contacts(text)` | `email`, `phone`, `discord` and `socials` found in any text |
| `parse_html(text, url)` | A page's `title`, `description`, `language`, `text`, `links`, `emails`, `phones` and JSON-LD `data` |
| `self.browser.read(url)` | Contacts found by the live browser |
| `self.files.names()`, `self.files.read(name)` | Files in the server's `plugin-files` folder |
| `self.progress(text)`, `self.log(text)` | A live status line, and a line in the server log |
| `raise PluginError("Check your key")` | That sentence, shown to the user |

`enrich` returns the parts to add, such as `{"contacts": {"email": "…"}, "attributes": {"rating": 4.5}}`. Contacts already on file are kept. `score` returns one `{"score": 0-100, "reason": "…"}` per entity, in order. `export` returns `ExportFile(name, content, mime)`.

Write `test()` so that it makes one cheap request and returns a short message. It runs when someone presses *Save and test*.

## What a plugin can and cannot do

Each operation runs in a new process with no environment variables. It ends when the operation does.

- **Web requests** go through ScoutOS. It allows only declared hosts, refuses private addresses, follows redirects one checked step at a time, limits answers to 6 MB, and waits a second between requests to one site.
- **Dry run:** only `GET` and `HEAD` are let through.
- **Files:** a plugin can read its own folder and Python's. It cannot write.
- **Other programs, sockets and native libraries** are refused.

On Linux 5.13 and newer the kernel enforces the file and program rules through Landlock, and the network rule from 6.7. The Plugins page says whether that is active. Elsewhere only Python's own checks apply, and a determined author could get around those.

None of this judges what a plugin does with the data and permissions it is given. Read the code, or install from people you trust.

## Publishing

Put the folder in a public Git repository, tag a version, and share its `https://` address. People can also upload the ZIP that GitHub makes.

A registry is a JSON file that lists plugins: see [`registry.example.json`](registry.example.json). Each entry has a `git` address with an optional `ref`, or a `zip` address with a `sha256`. Host the file anywhere on `https://`.

An update that asks for a new permission does not run until an admin installs it and agrees.

Please include a licence, name the hosts you use, respect the terms and `robots.txt` of the sites you read, and never bypass a CAPTCHA.
