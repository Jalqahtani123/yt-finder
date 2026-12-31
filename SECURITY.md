# Security

## Report a problem

Use the repository's **Security** tab, then **Report a vulnerability**. Please don't open a public issue. Include the version, the steps and the impact. Fixes go to the latest release only.

## How ScoutOS protects your data

- Credentials are encrypted in the database with your `ENCRYPTION_KEY`. The interface and logs show them masked.
- Passwords are hashed. Sessions are signed, HTTP-only cookies. Changing a password or role ends that person's sessions.
- Three roles (Admin, Reviewer, Read only) are enforced by the server, and changes are written to an audit log.
- User IDs sent to the tracking webhook are stored only as keyed hashes.
- The live browser opens only channel pages and known link-in-bio sites, and refuses private network addresses.
- `DRY_RUN=true` blocks everything ScoutOS would send to an outside service.

## What you need to do

- Put ScoutOS behind HTTPS, or a VPN, before you open it to the internet. Set `PUBLIC_BASE_URL` to the `https://` address.
- Create the first account right after you start it. Until then, whoever opens the page can.
- Keep a copy of `ENCRYPTION_KEY` (or `/data/.encryption_key`) apart from your backups. Backups contain personal data, so protect them.
- Treat a brief's link like a password: anyone who has it can read that brief.
