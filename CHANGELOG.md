# Changelog

Changes people running Mc-Server-Webadmin will notice, newest first. Upgrade notes call out anything to do before or after upgrading. Releases before v1.4.0 are listed as [git tags](https://github.com/septi0/mc-server-webadmin/tags).

## v1.5.0 (2026-12-09)

- **Data folder**: outside Docker, the data now lives in `/var/opt/mc-server-webadmin/` when the panel runs as root (`~/.mc-server-webadmin/` otherwise), instead of inside the venv. `--data` still overrides it.

**Upgrade notes:**

- venv installs: before updating, move `<venv>/var` (for example `/opt/mc-server-webadmin/var`) to `/var/opt/mc-server-webadmin`, or start the panel with `--data` and the old path.

## v1.4.0 (2026-12-08)

- **Setup page for the first admin**: on a fresh install, the panel asks you to create the admin account instead of printing a generated password in the log. An admin account that was deleted is no longer recreated on restart.
- **Logins that end when they should**: a deleted user is logged out at once, a role change applies on the next request, and changing a password (yours, an admin resetting someone's, or from the CLI) ends that user's other sessions. Every login starts a new session.
- **Login lockout**: after 5 failed logins from one address within 15 minutes, that address can't log in until 15 minutes after the last of them.
- **Safer web API**: requests that change data must carry the `X-McAdmin` header, which the web UI sends, and the terminal websocket only accepts the panel's own page and stops taking commands once its login ends or loses access. Another site can no longer act with your login. The session cookie is marked `Secure` when the panel is served over HTTPS.
- **Safer settings**: server properties can't contain line breaks, and the settings pages only change the properties they show. `rcon.password` and the rest are set by the panel.
- **OIDC providers**: the provider list no longer sends client secrets to the browser; leave the secret blank when editing to keep the current one. Unticked options are now saved as off.
- **Backups of a running server**: the panel pauses world saving while it copies the world, so the backup isn't taken mid-write.
- **Restore keeps mods and datapacks manageable**: after a restore, each mod and datapack keeps its state and can be enabled, disabled or deleted again.
- **Automatic backups are cleaned up**: the panel keeps the last 5 automatic backups per instance. Backups you make by hand are never removed.
- **Downloads are checked**: server jars and Forge installers are checked against their published SHA-1 and size, downloaded into a temporary folder, and a version folder with missing files is downloaded again. A failed Forge install shows the installer's last lines.
- **Server process**: stopping the server ends its whole process group, so no Java process is left behind. RCON always connects over loopback, and the online player count is correct after players leave.
- **Upgrading an instance's version** downloads the new version before switching to it, and a failed switch restarts the server on the instance that was active.
- **Health check**: `GET /health` answers `200` when the panel and its database work, `503` otherwise, without login. The Docker image uses it as its `HEALTHCHECK`.
- **Database safety**: before a release migrates the database, the panel copies it to `app.db.before-X.Y.Z.bak` in the data folder and keeps the last 3 copies. It refuses to start on a database a newer version has migrated, and names the copy to restore.
- **No CDN**: Bootstrap, Vue, luxon and xterm.js are bundled, so the panel works without internet access from the browser.
- **Clearer errors**: config files with several errors list all of them, and the panel exits with code 2.
- **OIDC fixes**: the account-link page only opens after a login at the provider, backchannel logout tokens must be signed by the provider, and the provider's **User Claim** setting is used for the suggested username.
- **Names are shown as text**: user and instance names in dialogs, notifications and page titles can't run code in another user's browser, and a username with a backslash no longer stops the page from loading.
- **Long copies don't block the panel**: backups, restores and world imports no longer hold the database, so other pages and `/health` keep answering. A failed instance or backup creation leaves no folder behind.
- **World import**: a zip with the world inside a folder is imported correctly, and a zip without `level.dat` is refused instead of starting a new world.
- **Server fixes**: actions on a server that is still starting stop it first, Minecraft 1.20.5 and 1.20.6 run on Java 21, the player count works on 26.3 and newer, Java startup errors show on the Logs page, and starting without an active instance says so. Two restarts in a row on a hung server no longer stop the panel.
- **Smaller fixes**: the Hardcore option works when creating an instance, disabled mods and datapacks can be deleted, clearing the world file before creating an instance works, logins from browsers with very long user agents work, and after logging in behind a `base_url` you land on the page you asked for.
- **CLI**: `users update` takes `--role` or `--password` alone, and `auth enable-local` turns username and password login back on when OIDC is the only method and the provider stops working.

**Upgrade notes:**

- Scripts that call the web API (`/api/...`) with POST or DELETE must add the header `X-McAdmin: 1`. API errors now answer `{"status": "error", "message": ...}` with 400, 401, 403, 404, 409 or 500.
- Check your OIDC providers' **Default**, **Allow registration** and **Auto launch** options: earlier versions could save them as on when they were unticked.
- The login lockout counts by client address. Behind a reverse proxy, list it in `trusted_proxies`, or all clients share the proxy's address and one lockout.
- A backup of the active instance while the server runs needs RCON. If RCON doesn't answer, the backup fails instead of copying a world that's being written.
- `MCADMIN_WEB_BASE_URL` now applies in Docker too. The reverse proxy must strip that path prefix before passing requests on.
- An unknown top-level section in the config file (a typo such as `webserver:`) now stops the panel with an error, instead of being ignored.
- Automatic backups made before this version are never removed by the cleanup. Delete old ones by hand if you don't need them.
- Snapshot versions such as `24w05a` are refused when creating or updating an instance. They never worked.
- Docker: give the container a stop timeout of 60 seconds (`--stop-timeout 60` or `stop_grace_period: 60s`, see the README), or Docker may kill it before the world is saved.
- If you restored a backup with mods or datapacks before this version and some of them can't be enabled, disabled or deleted, make a new backup and restore it. Those entries then show a number instead of their name.
