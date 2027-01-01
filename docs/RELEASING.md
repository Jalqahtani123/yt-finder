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

## Once: the Docker image

Installing by pasting into ZimaOS, and `docker run`, download the image from GitHub's registry. They work after these three steps:

1. **Publish it:** open **Actions, Publish Docker image, Run workflow**, choose `main`, and wait until it is done. This publishes only the Docker image, as `latest`. It needs no version tag and makes no release or desktop installers.
2. **Make the package public.** It starts private. Open your GitHub profile, **Packages, scoutos, Package settings, Change visibility, Public**. This cannot be undone for a package, and is needed only once.
3. **Try it from the server:** `sudo docker pull ghcr.io/<owner>/scoutos:latest`. If this fails although the package is public, for example with `ghcr.1panel.live: no such host`, the server cannot reach `ghcr.io`. Publish to Docker Hub as below, or see [ZimaOS and CasaOS](../README.md#zimaos-and-casaos) for building on the server and removing the mirror.

### Optional: Docker Hub

Some home servers reach Docker Hub but not `ghcr.io`. To publish there as well, create an access token with read and write access in your Docker Hub account, and add two secrets to the repository:

| Secret | Value |
| --- | --- |
| `DOCKERHUB_USERNAME` | your Docker Hub account name |
| `DOCKERHUB_TOKEN` | the access token |

Every release is then also at `docker.io/<account>/scoutos`. In `docker-compose.zimaos.yml`, change the `image:` line to that address. Without the secrets this step is skipped. If you add them after a release, open its *Publish Docker image* run and choose **Re-run all jobs**.

### Between releases

**Run workflow** can be used at any time to publish what is on `main` now. The version number stays the same, so Settings does not announce it. To get it, update the app or run `docker compose pull && docker compose up -d`. The next version tag publishes its own image and moves `latest` to it.

## Every release

1. Change the version in `backend/pyproject.toml`, `backend/scoutos/__init__.py`, `frontend/package.json` and `desktop/src-tauri/Cargo.toml`. Run `uv lock` in `backend`, `npm install` in `frontend` and `cargo check` in `desktop/src-tauri`. A test checks that all four match.
2. Merge to `main` and wait for CI.
3. Push a tag with the same version: `git tag v1.2.0 && git push origin v1.2.0`.

Two workflows run. One publishes the Docker image for amd64 and arm64. The other builds the Windows and Linux installers, installs and opens them, and publishes the release with `latest.json` once every file is in place. A tag such as `v1.2.0-beta1` becomes a pre-release, which installed apps are not offered.

Exports carry a format number (`FORMAT` in `backend/scoutos/ops/transfer.py`). Raise it only if an older ScoutOS could misread a new export. Database changes need nothing, because an import runs the migrations.

## Building the desktop app yourself

You need [uv](https://docs.astral.sh/uv/), Node 22, Rust and the [Tauri prerequisites](https://tauri.app/start/prerequisites/). Installers can only be built on the system they are for. `make desktop` builds them for yours, in `desktop/src-tauri/target/release/bundle`.

The window starts `scoutos-sidecar`, which is the normal server packed with PyInstaller, and shows its page. The two talk over standard input and output. When the window goes away, for any reason, the server finishes and closes the database.
