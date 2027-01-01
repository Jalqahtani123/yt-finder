# Security

## Report a problem

Use the repository's **Security** tab, then **Report a vulnerability**. Please don't open a public issue. Include the version, the steps and the impact. Fixes go to the latest release only.

## How ScoutOS protects your data

- Credentials are encrypted in the database with your `ENCRYPTION_KEY`. The interface and logs show them masked.
- A forgotten password is replaced with a one-time code that ScoutOS writes into its data folder. Only a keyed hash of the code is stored, it expires after 15 minutes, and nobody on the network sees it. So whoever can read the data folder can get in.
- An export needs the password of a signed-in administrator. An import is checked completely before it changes anything.
- Passwords are hashed. Sessions are signed, HTTP-only cookies. Changing a password or role ends that person's sessions.
- Three roles (Admin, Reviewer, Read only) are enforced by the server, and changes are written to an audit log.
- User IDs sent to the tracking webhook are stored only as keyed hashes.
- The live browser opens only channel pages and known link-in-bio sites, and refuses private network addresses.
- Installed plugins run in their own process with no environment, no sockets and read access to their own folder only. On Linux 5.13 and newer the kernel enforces this through Landlock. Their web requests go through ScoutOS, which refuses undeclared hosts and private addresses.
- An AI agent needs an access token. Only a hash of it is stored. Agents cannot approve results or send email.
- `DRY_RUN=true` blocks everything ScoutOS would send to an outside service.

## What you need to do

- Put ScoutOS behind HTTPS, or a VPN, before you open it to the internet. Set `PUBLIC_BASE_URL` to the `https://` address.
- Create the first account right after you start it. Until then, whoever opens the page can.
- Keep a copy of `ENCRYPTION_KEY` (or `/data/.encryption_key`) apart from your backups. Backups contain personal data, so protect them. An export and `backups/before-import-….zip` also contain the key itself.
- Install plugins only from people you trust. The sandbox limits what a plugin can reach, not what it does with the data and keys you give it.
- Give each AI agent its own token, and revoke tokens you no longer use.
- Treat a brief's link like a password: anyone who has it can read that brief.
