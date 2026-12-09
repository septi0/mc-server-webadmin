# Contributing

Bug reports and ideas are welcome as [GitHub issues](https://github.com/septi0/mc-server-webadmin/issues). Small fixes can go straight to a pull request. For anything bigger, open an issue first to agree on the approach.

To report a security problem, see [SECURITY.md](SECURITY.md).

The rest of this guide describes how the project is built, for anyone reading the code or working on a fork.

## Overview

Mc-Server-Webadmin is a web panel for running one Minecraft server, Vanilla or Forge. One Python process runs the web server (pages, a JSON API and websockets) and the Minecraft server itself, as a child process. Users keep several instances (worlds with their server version, mods, datapacks and backups) and switch which one is active. State lives in one SQLite database and one data folder. It's meant to run as the Docker image, which ships every Java version a server needs.

## Principles

These rules apply to every change:

- **Useful.** Every feature solves a real problem for someone running a Minecraft server for friends, family or a small community. One whose value isn't clear isn't added.
- **Intuitive.** The web UI is the main interface, and a feature is clear from it without the docs. It works out of the box: one `docker run`, sensible defaults, a few env vars. Errors say what went wrong and what to do next.
- **Secure by default.** The panel faces the internet. Every route declares who may use it, every input is validated, least privilege everywhere. Passwords, the RCON password and OIDC client secrets never appear in a log or an API response.
- **Worlds are precious.** A world is the one thing a user can't get back. Anything that changes or replaces world data stops the server first. Upgrading an instance takes a backup first. A failed action leaves the instance as it was.
- **The database and the disk agree.** Every instance, backup, mod and datapack is a row and a folder or file. Both change together or not at all (see [How an action works](#how-an-action-works)).
- **Self-contained.** The Docker image holds everything: the app and every Java version a server needs. Nothing on the host but Docker. No external service is required, OIDC is optional.
- **Fast and light.** One process, SQLite, no background work that isn't needed. The Minecraft server gets the machine's resources, not the panel.
- **Not over-engineered.** The simplest correct design. No options, layers or guards for needs or cases a single small server won't have.
- **Reuse first.** Find the existing helper or pattern before writing one. One rule lives in one place.
- **Tidy and readable.** Clear names, small functions, no dead code, and fix the cause of a problem, not the symptom. Remove what a change leaves unused in the same change.
- **Respect the layers.** Endpoints call services, services call the Minecraft libraries. Libraries never know the database or aiohttp (see [How the code is organised](#how-the-code-is-organised)).
- **Servers in production.** Existing installs upgrade in place: the data folder, the database (through migrations), config keys and env var names keep working. Migrations only go forward, and refactors keep behaviour identical. A breaking change is discussed first and called out in the release.
- **Match the surrounding code.** Same naming, idiom and formatting. Code clear enough to need few comments. Where one helps, a single short line.
- **Test your changes.** Test by hand on a scratch data folder (see [Testing](#testing)), never on a real server's data. Check UI changes in a browser at desktop and phone widths.

## Getting started

No build step. From a checkout:

```
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.sample.yml test.yml
venv/bin/python run.py --config test.yml --data ~/mcadmin-scratch --log-level DEBUG
```

Open http://localhost:8000. While no user exists, the panel shows a setup page where you create the admin account. Without `--data`, the data folder inside a virtualenv is `venv/var/`.

Outside Docker, the Java binary is picked by server version (`java-8`, `java-17`, `java-21`, `java-25`), which only exist in the image. Set `java_bin` in `test.yml` to use your own `java` for every version, or build and run the image:

```
docker build -t mc-server-webadmin:dev .
docker run --rm -p 8000:8000 -p 25565:25565 -v ~/mcadmin-scratch:/data mc-server-webadmin:dev
```

User administration from the command line: `venv/bin/python run.py --config test.yml users --help`.

## Testing

`tests/` holds unit tests (pytest) for the parts that don't need a running server: validation, URL and property checks, the login limiter, log parsing, addon files, the error middleware. Run them after every change:

```
venv/bin/pip install -r requirements-dev.txt
venv/bin/python -m pytest tests
```

If your Python can't install the pinned dependencies, run them in a container instead:

```
docker run --rm -v "$PWD":/src:ro -w /src python:3.11-slim sh -c 'pip install -q -r requirements-dev.txt && python -m pytest -q -p no:cacheprovider tests'
```

A new pure function or validation rule gets a test. Everything else is tested by hand on a scratch data folder, never against a real server's data or database.

- Use a throwaway `--data` folder and check the result on disk (`mc/instances/<id>/`, `server.properties`, the `current` link) as well as in the UI.
- Create a small vanilla instance for most changes, and a Forge one when the change touches mods, start scripts or the catalog.
- Test as each role that can reach the change: a guest (logged out), a `user` and an `admin`.
- Test the failure that matters for the change: a download failing, the server crashing or refusing to stop, the panel killed mid-action, a bad upload.
- For OIDC, run a local provider (Keycloak or Authentik in a container) and a scratch client.

## Process model

`main()` parses the command line and builds `McServerWebadminManager`: config (a config error is printed and stops the app), logging, the data folder and the DI container. Then it either runs a one-off command or starts the app.

One-off commands (`cli.py`) open and migrate the database, do their work and exit. They never start the web server or the Minecraft server:

- `users list | create | update | delete`: manage accounts without the UI.
- `dev generate-migrations`: write a migration for model changes.

Starting the app writes the PID file, creates the data folder, opens and migrates the database, and creates the RCON password if it's missing.

Before migrating (in both cases), the app refuses a database that a newer version has migrated, and the message names the backup to restore. When migrations are pending, it first copies the database to `app.db.before-X.Y.Z.bak` in the data folder and keeps the last 3 copies.

Then the app runs two tasks: the web server and the Minecraft runner. If either one ends, the other is cancelled and the app exits.

`SIGTERM`, `SIGINT`, `SIGQUIT` and `SIGHUP` all stop the app. The runner stops the Minecraft server, but remembers it was running, so it starts again with the app. Anything to undo at exit (the PID file, the web server, the database connection) is pushed on the cleanup queue, which runs on shutdown and after an error.

## How the code is organised

| Path | What's there |
|---|---|
| `mcadmin/__init__.py` | command line parsing |
| `mcadmin/manager.py` | config and data folder, logging, the event loop, startup (database, RCON password) and shutdown |
| `mcadmin/cli.py` | `users` and `dev` commands |
| `mcadmin/setup_di.py` | builds every shared object once, into the DI container |
| `mcadmin/setup_web_server.py` | aiohttp app: templates, sessions, middlewares, routes |
| `mcadmin/schemas/` | pydantic models: the config (with its env vars) and every request's validation |
| `mcadmin/models/` | Tortoise ORM models, one file per table |
| `mcadmin/migrations/` | aerich migrations, run at every start |
| `mcadmin/middlewares/` | real client IP behind proxies, auth and roles |
| `mcadmin/endpoints/` | one file per area: its page routes, `/api/` routes and `/ws/` websockets |
| `mcadmin/services/` | the app's logic: instances, server control, users, sessions, auth config, OIDC |
| `mcadmin/libraries/mc_server/` | everything that touches Minecraft files and processes: the runner, the instances manager, backups, mods, datapacks, `server.properties`, the catalog of server types |
| `mcadmin/libraries/` | shared helpers: DI container, cleanup queue, event queue dispatcher, RCON client, SQLite session storage |
| `mcadmin/utils/` | small pure helpers: validation decorators, `get_di`, URL sanitising |
| `mcadmin/templates/` | Jinja pages, `layout.html` for logged-in pages, `layout_auth.html` for login |
| `mcadmin/static/js/` | `app.js` (Vue app factory), `modules/` (API client, websockets, toasts, confirm), `pages/` (one script per page) |

The layers only call downwards: endpoints → services → `libraries/mc_server`. An endpoint never touches a model or a Minecraft file directly, it asks a service. A service owns the database and its transactions. The Minecraft libraries only know paths, processes and the config: no models, no requests, no sessions. Every shared object is created once in `setup_di.py` and reached with `get_di(request)`. The container refuses to set the same name twice.

## How an action works

A request reaches an endpoint through four middlewares: `real_ip` sets `request["real_ip"]` and `request["proto"]` (trusting `X-Forwarded-*` only from `trusted_proxies`); `errors` turns raised errors into answers; `csrf` refuses `/api/` writes without the `X-McAdmin` header and websockets whose `Origin` isn't the panel's own host; and `auth` loads the session's user from the database on every request (a deleted user is a guest) and checks its role against the handler's `@require_roles`. A route without `@require_roles` is public. Roles are `guest` (not logged in), `user` and `admin`. Guests can't send a body over 64 KB.

Sessions are a cookie holding a random token, backed by a row in the `sessions` table (`libraries/aiohttp_sess_sqlite.py`), with the session data, IP and device. They last 14 days, and users can list and end their own sessions from their profile. Every login starts a new session, and a password change ends the user's other sessions. Failed logins are limited to 5 per client IP per 15 minutes.

The endpoint validates the input with a schema (`@validate_request(Schema)` for forms, which passes the validated model to the handler as its second argument; `validate_data()` elsewhere), checks the thing it acts on exists and belongs where it should (`get_instance_or_404`, `require_capability` in `utils/web.py`), then calls one service method. API routes answer JSON as `{"status": "success" | "error", "message": ...}`: 400 invalid input, 401 not logged in, 403 not allowed, 404 not found, 409 conflicts with the current state, 500 unexpected. `static/js/modules/api.js` turns any non-OK answer into an exception.

A service creates or changes the row first, inside `in_transaction()`, then asks `McServerInstMgr` to change the disk in the same block. If the disk step raises, the row is rolled back. On disk, everything is named by its database id (`mc/instances/<instance id>/`, `backups/<backup id>/`, `mods/<mod id>.jar`), never by a name the user typed or a file name from an upload. User-given names live only in the database.

Data folder layout:

- `app.db`: the database.
- `mc/versions/<type>-<version>/`: downloaded server files, shared by every instance of that version. A download goes to `<type>-<version>.download/` and is checked against its published size and SHA-1, then moved in place, so a version folder always holds a whole server. One missing its server files is downloaded again.
- `mc/instances/<id>/`: one instance: its world (datapacks live in `world/datapacks/`), mods, backups, `server_info.json`, the generated `server.properties` and `mcadmin-start.sh`. Restoring a backup rebuilds the mod and datapack rows from the restored files. Only the last 5 automatic backups are kept; manual ones stay until deleted.
- `mc/current`: a link to the active instance. Only one instance is active at a time.
- `mc/*.json`: ops, whitelist, bans and user cache, shared by all instances through links.

Activating an instance downloads its server version if needed (`McServerCatalog`), writes `server.properties` from the global properties merged with the instance's, links the shared files, writes `mcadmin-start.sh` with the right Java and JVM arguments, and points `current` at it. Settings changes regenerate `server.properties` the same way, so edits on disk are overwritten.

`McServerRunner` is the only thing that runs the Minecraft process, always from `current`. It runs as its own task and takes `start`, `stop` and `restart` as events on a queue, one at a time, each with a reply. Stop sends `stop` on stdin; after 30 seconds it sends SIGTERM to the server's process group, and SIGKILL 10 seconds later. The generated `mcadmin-start.sh` `exec`s java, so java is the runner's own child. The runner reads the server's output to know when it's ready and how many players are online, and keeps this in `current/server_stats.json`, so a server that was running is started again when the panel restarts. Its log lines and stats are published on an event queue, and `QueueDispatcher` fans them out to the `/ws/logs` and `/ws/server/stats` websockets, with a short scrollback for new subscribers. The terminal talks to the server over RCON on loopback, with the password generated on first start. A backup of the running server pauses world saving over RCON (`save-off`, `save-all flush`, then `save-on`), and fails if RCON can't be reached.

A server type is an entry in `McServerCatalog.server_types` with a `McServerSpecializedCatalog` subclass in `libraries/mc_server/catalog/`. It downloads or installs the server, gives its JVM arguments, lists folders to link from the version into the instance (Forge's `libraries`), and declares its `capabilities` (`datapacks`, `mods`). Endpoints, pages and the UI check capabilities, never the type name. `McServerPatcher` adds what every type needs for a given version (the Log4j fixes).

## Frontend

Jinja renders each page, and Vue 3 makes it interactive. Bootstrap 5 and Bootstrap Icons give the look, luxon formats dates, xterm.js draws the terminal. They're bundled in `static/vendor/`, one folder per package and version, with its license. To update one, take the files from the package's npm tarball, check it against the `integrity` hash npm publishes, and change the folder name and the links.

- A page is a route with `@aiohttp_jinja2.template`, a template extending `layout.html` (logged in) or `layout_auth.html` (login), and a script in `static/js/pages/` that calls `McServerWebadmin.createApp()`. The app mounts on `#progressive-app`.
- Values the scripts need from the server (`base_url`, the user and role) come from the `#app-data` JSON in `app_data.html`.
- API calls go through a method in `modules/api.js`, which adds the `X-McAdmin` header the server requires on writes. Live data comes over websockets through `modules/ws.js`, which reconnects on its own. Messages go through `notify` and `confirm`.
- Static files are linked as `{{ base_url }}static/...?v={{ build_version }}`, so a new version is never served from an old cache. Files in `static/vendor/` carry their version in the path instead. Every link or redirect starts with `base_url` (the template global, `get_di(request).base_url`, or `app_config.base_url` in JavaScript).
- Below Bootstrap's `lg` breakpoint, the sidebar becomes a drawer. Shared styles live in `app.css`: look for an existing class before adding one.

Traps:

- Jinja and Vue both use `{{ }}`, and Jinja renders first. In Vue parts of a template, bind with `v-text`, `v-text-ng` or attributes, never mustaches. Never `v-html` for anything a user or a server can write.
- The theme is applied twice: inline in `base.html`, before first paint, to avoid a flash, and in `base.js` for the switcher. Keep both on the same `localStorage` key (`theme`).
- Elements that show Vue data before the app mounts need `v-cloak`, or they flash raw template text.

## Conventions

- Validate config in `schemas/config.py`, request data in a schema in `schemas/`. A new config key gets its env var (from the schema's prefix), a line in `config.sample.yml` and, if users will need it, the README.
- `@require_roles` goes directly under the route decorator, on every route that isn't public by design (login pages use `["guest"]`, the OIDC backchannel logout and `/health` have none; `/health` also skips the session). Admin-only areas use `["admin"]`, the rest `["user", "admin"]`.
- State changes only through `POST` or `DELETE`, never `GET`. The session cookie is `SameSite=Lax`; `/api/` writes need the `X-McAdmin` header instead of CSRF tokens. Ids in routes use `{name:\d+}`.
- A model change needs a migration: `venv/bin/python run.py --config test.yml dev generate-migrations`, then commit the new file in `migrations/models/`. Never edit a migration that was released, and keep aerich's `NUMBER_TIMESTAMP_name.py` file names: the startup check compares the timestamps.
- Blocking work (copying trees, unzipping, removing folders) runs in `asyncio.to_thread`. Files are written with `aiofiles`, HTTP goes through `httpx`.
- Endpoints don't catch errors. Raise `InvalidError`, `NotFoundError`, `ForbiddenError` or `ConflictError` (`exceptions.py`) with a message for the user; a library raises its own error class (`McServerInstMgrError`, `McServerBackupError`, ...). The `errors` middleware maps both to a status in one table (`ERROR_STATUSES`) and logs them. Anything else is logged with its traceback and answered as a 500 without details.
- Log through the module's `logger`. Never log a password, token, secret or session id.

## Things that bite

- `@validate_request` wraps the handler. Put above `@require_roles`, it hides the roles from the middleware and the route becomes public.
- A user's input reaches files the server reads: `server.properties` values, the start script, the world archive. Properties are checked against the list in `McServerPropertiesGenerator` and can't contain line breaks. Users can only set the keys the UI offers (`GLOBAL_PROPERTIES`, `INSTANCE_PROPERTIES`); the rest, like `rcon.password`, are set by the panel. Anything put in a file or a command is validated first.
- In Docker (`APP_ENV=docker`), `setup_di` resets the listen IPs, ports and `java_bin` to their defaults: ports are mapped by Docker and Java comes from the image.
- Routes are registered at the root. `base_url` only prefixes links and redirects, so a reverse proxy that serves the panel under a path must strip that prefix.
- The Java version picked by `_get_java_bin` must exist in the image. A new Java version is a stage and a `java-N` link in the `Dockerfile` and a range in `_get_java_bin`.
- Server state comes from parsing the server's output (`Done (...)!`, `joined the game`). A server version or type that prints differently shows wrong status or player counts.
- Mods and datapacks are disabled by renaming them to `.disabled`. The row and the file must agree, or the toggle fails.
- The OIDC redirect URI is built from `request["proto"]` and the `Host` header. Behind a proxy that isn't in `trusted_proxies`, it comes out as `http` and the provider refuses it.
- The client's address is `request["real_ip"]`, resolved once by the `real_ip` middleware. Never read `request.remote` or `X-Forwarded-For` yourself.
- `trusted_proxies` only protects you if the reverse proxy appends to `X-Forwarded-For` (nginx's `$proxy_add_x_forwarded_for`) instead of passing on what the client sent.

## Deliberate limits

These are design decisions, not missing features. Open an issue before changing them:

- One panel runs one Minecraft server, and one instance is active at a time.
- Two roles: `user` runs the server and its instances, `admin` also manages accounts and authentication. Nothing finer-grained.
- One process and SQLite: no separate worker, queue or database server.

## Releases

The version lives only in `mcadmin/info.py`. A release bumps it and is tagged `vX.Y.Z`. Pushing the tag checks that the tag matches `info.py`, then builds the Docker image and publishes it as `X.Y.Z`, `X.Y` and `latest`. The README installs `latest`.

Every change people running the panel will notice gets a line in `CHANGELOG.md` under the coming version, `## vX.Y.Z (unreleased)`, newest first. Add an **Upgrade notes** entry when something must be done before or after upgrading. The release commit replaces `unreleased` with the date.
