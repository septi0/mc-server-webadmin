# Contributing

Bug reports and ideas are welcome as [GitHub issues](https://github.com/septi0/mc-server-webadmin/issues). Small fixes can go straight to a pull request. For anything bigger, open an issue first to agree on the approach.

## Principles

- **Useful.** Every feature solves a real problem for someone running a Minecraft server for friends, family or a small community. One whose value isn't clear isn't added.
- **Intuitive.** The web UI is the main interface. It works out of the box: one `docker run`, sensible defaults, a few env vars. Errors say what went wrong and what to do next.
- **Secure by default.** The panel faces the internet. Every route declares who may use it, every input is validated, least privilege everywhere. Passwords, the RCON password and OIDC client secrets never appear in a log or an API response (the one exception is the admin password generated on first start).
- **Worlds are precious.** A world is the one thing a user can't get back. Anything that changes or replaces world data stops the server first. Upgrading an instance takes a backup first. A failed action leaves the instance as it was.
- **The database and the disk agree.** Every instance, backup, mod and datapack is a row and a folder or file. Both change together or not at all (see [How an action works](#how-an-action-works)).
- **Self-contained.** The Docker image holds everything: the app and every Java version a server needs. Nothing on the host but Docker. No external service is required, OIDC is optional.
- **No build step.** Plain Python on the server, plain JavaScript and Vue from a CDN in the browser. No bundler, no npm, no compiled assets.
- **Fast and light.** One process, SQLite, no background work that isn't needed. The Minecraft server gets the machine's resources, not the panel.
- **Not over-engineered.** The simplest correct design. No options, layers or guards for needs or cases a single small server won't have.
- **Reuse first.** Find the existing helper or pattern before writing one. One rule lives in one place.
- **Tidy and readable.** Clear names, small functions, no dead code, and fix the cause of a problem, not the symptom. Remove what a change leaves unused in the same change.
- **Respect the layers.** Endpoints call services, services call the Minecraft libraries. Libraries never know the database or aiohttp (see [How the code is organised](#how-the-code-is-organised)).
- **Servers in production.** Existing installs upgrade in place: the data folder, the database (through migrations), config keys and env var names keep working. A breaking change is discussed first and called out in the release.
- **Match the surrounding code.** Same naming, idiom and formatting. Code clear enough to need few comments. Where one helps, a single short line.
- **Test your changes.** Test by hand on a scratch data folder (see [Testing](#testing)), never on a real server's data.

## Getting started

No build step. From a checkout:

```
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp config.sample.yml test.yml
venv/bin/python run.py --config test.yml --data ~/mcadmin-scratch --log-level DEBUG
```

Open http://localhost:8000. The first start creates an `admin` user and prints its password in the log. Without `--data`, the data folder inside a virtualenv is `venv/var/`.

Outside Docker, the Java binary is picked by server version (`java-8`, `java-17`, `java-21`, `java-25`), which only exist in the image. Set `java_bin` in `test.yml` to use your own `java` for every version, or build and run the image:

```
docker build -t mc-server-webadmin:dev .
docker run --rm -p 8000:8000 -p 25565:25565 -v ~/mcadmin-scratch:/data mc-server-webadmin:dev
```

User administration from the command line: `venv/bin/python run.py --config test.yml users --help`.

## Testing

There's no test suite yet. Test by hand on a scratch data folder, never against a real server's data or database.

- Use a throwaway `--data` folder and check the result on disk (`mc/instances/<id>/`, `server.properties`, the `current` link) as well as in the UI.
- Create a small vanilla instance for most changes, and a Forge one when the change touches mods, start scripts or the catalog.
- Test as each role that can reach the change: a guest (logged out), a `user` and an `admin`.
- Test the failure that matters for the change: a download failing, the server crashing or refusing to stop, the panel killed mid-action, a bad upload.
- For OIDC, run a local provider (Keycloak or Authentik in a container) and a scratch client.

## How the code is organised

| Path | What's there |
|---|---|
| `mcadmin/__init__.py` | command line parsing |
| `mcadmin/manager.py` | config and data folder, logging, the event loop, startup (database, admin user, RCON password) and shutdown |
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

A request reaches an endpoint through two middlewares: `real_ip` sets `request["real_ip"]` and `request["proto"]` (trusting `X-Forwarded-*` only from `trusted_proxies`), and `auth` checks the session's role against the handler's `@require_roles`. A route without `@require_roles` is public. Roles are `guest` (not logged in), `user` and `admin`.

The endpoint validates the input with a schema (`@validate_request(Schema)` for forms, `validate_data()` elsewhere), checks the thing it acts on exists and belongs where it should, then calls one service method. API routes answer JSON as `{"status": "success" | "error", "message": ...}`, and `static/js/modules/api.js` turns an error into an exception.

A service creates or changes the row first, inside `in_transaction()`, then asks `McServerInstMgr` to change the disk in the same block. If the disk step raises, the row is rolled back. On disk, everything is named by its database id (`mc/instances/<instance id>/`, `backups/<backup id>/`, `mods/<mod id>.jar`), never by a name the user typed or a file name from an upload. User-given names live only in the database.

Data folder layout:

- `app.db`: the database.
- `mc/versions/<type>-<version>/`: downloaded server files, shared by every instance of that version.
- `mc/instances/<id>/`: one instance: its world, mods, backups, `server_info.json`, the generated `server.properties` and `mcadmin-start.sh`.
- `mc/current`: a link to the active instance. Only one instance is active at a time.
- `mc/*.json`: ops, whitelist, bans and user cache, shared by all instances through links.

Activating an instance downloads its server version if needed (`McServerCatalog`), writes `server.properties` from the global properties merged with the instance's, links the shared files, writes `mcadmin-start.sh` with the right Java and JVM arguments, and points `current` at it. Settings changes regenerate `server.properties` the same way, so edits on disk are overwritten.

`McServerRunner` is the only thing that runs the Minecraft process, always from `current`. It runs as its own task and takes `start`, `stop` and `restart` as events on a queue, one at a time, each with a reply. Stop sends `stop` on stdin and terminates the process after 30 seconds. The runner reads the server's output to know when it's ready and how many players are online, and keeps this in `current/server_stats.json`, so a server that was running is started again when the panel restarts. Its log lines and stats are published on an event queue, and `QueueDispatcher` fans them out to the `/ws/logs` and `/ws/server/stats` websockets, with a short scrollback for new subscribers. The terminal talks to the server over RCON, with the password generated on first start.

A server type is an entry in `McServerCatalog.server_types` with a `McServerSpecializedCatalog` subclass in `libraries/mc_server/catalog/`. It downloads or installs the server, gives its JVM arguments, lists folders to link from the version into the instance (Forge's `libraries`), and declares its `capabilities` (`datapacks`, `mods`). Endpoints, pages and the UI check capabilities, never the type name. `McServerPatcher` adds what every type needs for a given version (the Log4j fixes).

Anything to undo at exit (the PID file, the web server, the database connection) is pushed on the cleanup queue, which runs on shutdown and after an error.

## Conventions

- Validate config in `schemas/config.py`, request data in a schema in `schemas/`. A new config key gets its env var (from the schema's prefix), a line in `config.sample.yml` and, if users will need it, the README.
- `@require_roles` goes directly under the route decorator, on every route that isn't public by design (login pages use `["guest"]`, the OIDC backchannel logout has none). Admin-only areas use `["admin"]`, the rest `["user", "admin"]`.
- State changes only through `POST` or `DELETE`, never `GET`. The session cookie is `SameSite=Lax` and there are no CSRF tokens.
- A new page is a route with `@aiohttp_jinja2.template`, a template extending `layout.html`, and a script in `static/js/pages/` that calls `McServerWebadmin.createApp()`. API calls go through a method in `modules/api.js`, messages through `notify` and `confirm`.
- Static files are linked with `{{ base_url }}static/...?v={{ build_version }}`, and every link or redirect starts with `base_url` (the template global, `get_di(request).base_url`, or `app_config.base_url` in JavaScript).
- A model change needs a migration: `venv/bin/python run.py --config test.yml dev generate-migrations`, then commit the new file in `migrations/models/`. Never edit a migration that was released.
- Blocking work (copying trees, unzipping, removing folders) runs in `asyncio.to_thread`. Files are written with `aiofiles`, HTTP goes through `httpx`.
- A library raises its own error class (`McServerInstMgrError`, `McServerBackupError`, ...). An endpoint catches it, logs it and answers an error message.
- Log through the module's `logger`. Never log a password, token, secret or session id.

## Things that bite

- `@validate_request` wraps the handler. Put above `@require_roles`, it hides the roles from the middleware and the route becomes public.
- Jinja and Vue both use `{{ }}`, and Jinja renders first. In Vue parts of a template, bind with `v-text`, `v-text-ng` or attributes, never mustaches. Never `v-html` for anything a user or a server can write.
- A user's input reaches files the server reads: `server.properties` values, the start script, the world archive. Properties are checked against the list in `McServerPropertiesGenerator`, and anything put in a file or a command is validated first.
- In Docker (`APP_ENV=docker`), `setup_di` resets the listen IPs, ports and `java_bin` to their defaults: ports are mapped by Docker and Java comes from the image.
- The Java version picked by `_get_java_bin` must exist in the image. A new Java version is a stage and a `java-N` link in the `Dockerfile` and a range in `_get_java_bin`.
- Server state comes from parsing the server's output (`Done (...)!`, `joined the game`). A server version or type that prints differently shows wrong status or player counts.
- Mods and datapacks are disabled by renaming them to `.disabled`. The row and the file must agree, or the toggle fails.
- The OIDC redirect URI is built from `request["proto"]` and the `Host` header. Behind a proxy that isn't in `trusted_proxies`, it comes out as `http` and the provider refuses it.
- The PID file stays behind if the panel is killed, and the next start refuses to run until it's removed.

## Releases

The version is in `mcadmin/VERSION`. A release bumps it and is tagged `vX.Y.Z`. Pushing the tag builds the Docker image and publishes it as `X.Y.Z`, `X.Y` and `latest`. The README installs `latest`.
