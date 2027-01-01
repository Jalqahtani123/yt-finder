# Releasing

## Once: the key that signs updates

The desktop app installs an update only if it is signed with the project's own key. Make one on your computer:

```sh
cd desktop && npm ci && npx tauri signer generate -w ~/scoutos-updater.key
```

Then open the repository's **Settings, Secrets and variables, Actions** and add:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `TAURI_SIGNING_PRIVATE_KEY` | everything in `scoutos-updater.key` |
| Secret | `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | the password you chose |
| Variable | `TAURI_UPDATER_PUBLIC_KEY` | everything in `scoutos-updater.key.pub` |

**Keep a copy of the key and its password.** Installed apps accept nothing signed with another key, so losing it means everyone has to download the next version by hand. Never commit it.

Without these, the installers still work. Settings then links to the download page instead of updating in place.

## Every release

1. Change the version in `backend/pyproject.toml`, `backend/scoutos/__init__.py`, `frontend/package.json` and `desktop/src-tauri/Cargo.toml`. Run `uv lock` in `backend`, `npm install` in `frontend` and `cargo check` in `desktop/src-tauri`. A test checks that all four match.
2. Merge to `main` and wait for CI.
3. Push a tag with the same version: `git tag v1.2.0 && git push origin v1.2.0`.

Two workflows run. One publishes the Docker image for amd64 and arm64. The other builds the Windows and Linux installers, installs and opens them, and publishes the release with `latest.json` once every file is in place. A tag such as `v1.2.0-beta1` becomes a pre-release, which installed apps are not offered.

The first time, open the package on GitHub and make it public, or nobody else can get the Docker image.

## Building the desktop app yourself

You need [uv](https://docs.astral.sh/uv/), Node 22, Rust and the [Tauri prerequisites](https://tauri.app/start/prerequisites/). Installers can only be built on the system they are for. `make desktop` builds them for yours, in `desktop/src-tauri/target/release/bundle`.

The window starts `scoutos-sidecar`, which is the normal server packed with PyInstaller, and shows its page. The two talk over standard input and output. When the window goes away, for any reason, the server finishes and closes the database.
