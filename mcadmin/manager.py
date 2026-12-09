import os
import sys
import fcntl
import logging
import signal
import yaml
import glob
import asyncio
from aiohttp import web
from logging.handlers import TimedRotatingFileHandler
from tortoise import Tortoise
from tortoise.exceptions import OperationalError
from aerich import Command as AerichCommand
from aerich.migrate import Migrate
from aerich.models import Aerich
from mcadmin.cli import McServerWebadminCli
from mcadmin.utils.random import random_password
from mcadmin.libraries.cleanup_queue import CleanupQueue
from mcadmin.libraries.di_container import DiContainer
from mcadmin.services.users import UsersService
from mcadmin.services.instances import InstancesService
from mcadmin.setup_web_server import setup_web_server
from mcadmin.setup_di import setup_di
from mcadmin.exceptions import (
    McServerWebadminRuntimeError,
    ExitSignal,
    SIGHUPSignal,
)

__all__ = ["McServerWebadminManager"]
logger = logging.getLogger(__name__)

DB_BACKUPS_KEPT = 3


class McServerWebadminManager:
    def __init__(
        self,
        *,
        log_file: str = "",
        log_level: str = "",
        config_file: str = "",
        data_directory: str = "",
    ) -> None:
        self._init_logger(log_file, log_level)

        self._data_directory: str = data_directory if data_directory else self._gen_data_directory()
        self._cleanup: CleanupQueue = CleanupQueue()
        self._di: DiContainer = DiContainer()

        setup_di(self._di, config=self._load_config(file=config_file), data_directory=self._data_directory)

    def run(self, **kwargs) -> None:
        command = kwargs.get("command")
        subcommand = kwargs.get("subcommand")
        args = {k: v for k, v in kwargs.items() if k not in ["command", "subcommand"]}

        if not command:
            self._run_main(self._async_run)
        else:
            self._run_main(self._async_cmd_manager, command, subcommand, **args)

    def _load_config(self, *, file: str = "") -> dict:
        config_files = [
            "/etc/mc-server-webadmin/config.yml",
            "/etc/opt/mc-server-webadmin/config.yml",
            os.path.expanduser("~/.config/mc-server-webadmin/config.yml"),
        ]

        if file:
            config_files = [file]

        file_to_load = None

        for config_file in config_files:
            if os.path.isfile(config_file):
                file_to_load = config_file
                break

        if not file_to_load:
            return {}

        with open(file_to_load, "r") as f:
            try:
                config = yaml.safe_load(f)
            except yaml.YAMLError as e:
                raise McServerWebadminRuntimeError(f"Failed to parse config file: {e}")

        return config

    def _is_venv(self) -> bool:
        return sys.prefix != getattr(sys, "base_prefix", sys.prefix)

    def _get_pid_filepath(self) -> str:
        if os.getuid() == 0:
            return "/var/run/mc-server-webadmin.pid"
        elif os.environ.get("XDG_RUNTIME_DIR"):
            return f"{os.environ.get('XDG_RUNTIME_DIR')}/mc-server-webadmin.pid"
        else:
            return "/tmp/mc-server-webadmin.pid"

    def _acquire_pid_file(self) -> int | None:
        pid_file = os.open(self._get_pid_filepath(), os.O_RDWR | os.O_CREAT, 0o644)

        # the kernel releases the lock when the process dies, so a stale pid file never blocks a new start
        try:
            fcntl.flock(pid_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(pid_file)
            return None

        os.ftruncate(pid_file, 0)
        os.write(pid_file, str(os.getpid()).encode("utf-8"))

        return pid_file

    def _release_pid_file(self, pid_file: int) -> None:
        try:
            os.unlink(self._get_pid_filepath())
        except OSError as e:
            logger.error(f"Failed to remove pid file: {e}")

        os.close(pid_file)

    def _gen_data_directory(self) -> str:
        if os.getenv("APP_ENV", "") == "docker":
            data_directory = "/data"
        elif self._is_venv():
            data_directory = os.path.join(sys.prefix, "var")
        elif os.getuid() == 0:
            data_directory = f"/var/lib/mc-server-webadmin/"
        else:
            data_directory = os.path.expanduser(f"~/.mc-server-webadmin/")

        return data_directory

    def _init_logger(self, log_file: str, log_level: str) -> None:
        levels = {
            "DEBUG": logging.DEBUG,
            "INFO": logging.INFO,
            "WARNING": logging.WARNING,
            "ERROR": logging.ERROR,
            "CRITICAL": logging.CRITICAL,
        }

        format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

        if not log_level in levels:
            log_level = "INFO"

        logger = logging.getLogger()
        logger.setLevel(levels[log_level])

        if log_file:
            directory = os.path.dirname(log_file)

            if directory and not os.path.exists(directory):
                os.makedirs(directory)

            handler = TimedRotatingFileHandler(log_file, when="midnight", backupCount=4)
        else:
            handler = logging.StreamHandler()

        handler.setLevel(levels[log_level])

        handler.setFormatter(logging.Formatter(format))

        logger.addHandler(handler)

    def _exit_signal_handler(self) -> None:
        raise ExitSignal

    def _sighup_signal_handler(self) -> None:
        raise SIGHUPSignal

    def _run_main(self, main_task, *args, **kwargs) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        loop.add_signal_handler(signal.SIGTERM, self._exit_signal_handler)
        loop.add_signal_handler(signal.SIGINT, self._exit_signal_handler)
        loop.add_signal_handler(signal.SIGQUIT, self._exit_signal_handler)
        loop.add_signal_handler(signal.SIGHUP, self._sighup_signal_handler)

        failed = False

        try:
            loop.run_until_complete(main_task(*args, **kwargs))
        except SIGHUPSignal as e:
            logger.info("Received SIGHUP signal")
        except ExitSignal as e:
            logger.info("Received termination signal")
        except McServerWebadminRuntimeError as e:
            logger.error(e)
            failed = True
        except Exception as e:
            logger.exception(e)
            failed = True
        finally:
            if self._cleanup.has_jobs:
                try:
                    logger.info("Running cleanup jobs")
                    loop.run_until_complete(self._cleanup.consume_all())
                except Exception as e:
                    logger.exception(f"Error during cleanup: {e}")

            try:
                self._cancel_tasks(loop)
                loop.run_until_complete(loop.shutdown_asyncgens())
            finally:

                asyncio.set_event_loop(None)
                loop.close()

        if failed:
            sys.exit(1)

    def _cancel_tasks(self, loop: asyncio.AbstractEventLoop) -> None:
        tasks = asyncio.all_tasks(loop=loop)

        if not tasks:
            return

        for task in tasks:
            task.cancel()

        loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))

        for task in tasks:
            if task.cancelled():
                continue

            if task.exception() is not None:
                loop.call_exception_handler(
                    {
                        "message": "Unhandled exception during task cancellation",
                        "exception": task.exception(),
                        "task": task,
                    }
                )

    async def _async_run(self):
        tasks = []

        pid_file = self._acquire_pid_file()

        if pid_file is None:
            logger.error("Service is already running")
            return

        self._cleanup.push('remove_service_pid', self._release_pid_file, pid_file)

        # ensure data directory exists
        if not os.path.exists(self._data_directory):
            logger.info(f"Creating data directory at '{self._data_directory}'")
            os.makedirs(self._data_directory)

        logger.info("Initializing database")

        await self._init_db()
        await self._check_users()
        await self._ensure_rcon_password()
        await self._di.instances_service.init_auto_backup_retention()

        logger.info("Starting MC Admin tasks")

        tasks.append(asyncio.create_task(self._async_run_webserver(), name="web_server"))
        tasks.append(asyncio.create_task(self._async_run_mc_server_runner(), name="mc_server_runner"))

        (done, pending) = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

        logger.info("Task(s) exited")

        for task in pending:
            logger.warning(f"Task {task.get_name()} is still pending. Cancelling it.")
            task.cancel()

        # re-raises a failed task's error, so it is logged with its traceback and the panel exits with 1
        for task in done:
            task.result()

    async def _async_run_webserver(self):
        logger.info("Starting webserver")

        server = web.Application(
            client_max_size=1024**3, # 1GB max upload size
        )

        server["di"] = self._di

        setup_web_server(server)

        runner = web.AppRunner(server, access_log=None)

        await runner.setup()

        self._cleanup.push("webserver_cleanup_runner", runner.cleanup)
        self._cleanup.push("webserver_log_shutdown", logger.info, "Webserver is shutting down")

        site = web.TCPSite(
            runner,
            str(self._di.web_server_config.get('ip')),
            self._di.web_server_config.get('port'),
        )

        await site.start()

        logger.info(f"Webserver listening on {self._di.web_server_config.get('ip')}:{self._di.web_server_config.get('port')}")

        while True:
            await asyncio.sleep(3600)

    async def _async_run_mc_server_runner(self):
        await self._di.mc_server_runner.run()

    async def _init_db(self):
        # SQLite can't create its files there and Tortoise then hangs instead of failing
        if not os.access(self._data_directory, os.W_OK):
            raise McServerWebadminRuntimeError(f"Data directory '{self._data_directory}' is missing or not writable")

        db_path = os.path.join(self._data_directory, "app.db")

        config = {
            "connections": {"default": f"sqlite://{db_path}"},
            "apps": {
                "models": {
                    "models": ["mcadmin.models", "aerich.models"],
                    "default_connection": "default",
                }
            },
        }

        migrations_location = os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations")

        await Tortoise.init(config=config)
        self._cleanup.push("db_close", Tortoise.close_connections)

        cmd = AerichCommand(tortoise_config=config, app="models", location=migrations_location)

        await cmd.init()
        await self._prepare_migrations(db_path)
        await cmd.upgrade()

        return cmd

    async def _prepare_migrations(self, db_path: str) -> None:
        shipped = Migrate.get_all_version_files()

        try:
            applied = await Aerich.filter(app="models").values_list("version", flat=True)
        except OperationalError:
            # new database
            applied = []

        # migration files are named NUMBER_TIMESTAMP_name.py; older squashed ones stay recorded, so compare timestamps
        newest_shipped = max(v.split("_")[1] for v in shipped)
        newer = [v for v in applied if v.split("_")[1] > newest_shipped]

        if newer:
            backups = self._list_db_backups(db_path)
            restore = f"stop the panel and replace app.db with {backups[-1]}" if backups else "restore app.db from your own backup"
            raise McServerWebadminRuntimeError(
                f"The database was upgraded by a newer version of mc-server-webadmin (migrations {', '.join(newer)}). Run that version, or {restore}"
            )

        if not applied or all(v in applied for v in shipped):
            return

        backup_path = f"{db_path}.before-{self._di.app_version}.bak"

        if os.path.exists(backup_path):
            logger.info(f"Database backup '{backup_path}' already exists, keeping it")
        else:
            logger.info(f"Backing up the database to '{backup_path}' before upgrading it")
            await Tortoise.get_connection("default").execute_query("VACUUM INTO ?", [backup_path])

        for old_backup in self._list_db_backups(db_path)[:-DB_BACKUPS_KEPT]:
            logger.info(f"Removing old database backup '{old_backup}'")
            os.remove(old_backup)

    def _list_db_backups(self, db_path: str) -> list[str]:
        return sorted(glob.glob(f"{glob.escape(db_path)}.before-*.bak"), key=os.path.getmtime)

    async def _async_cmd_manager(self, cmd: str, subcmd: str, **kwargs):
        aerich_cmd = await self._init_db()

        if cmd == "dev":
            kwargs["aerich_cmd"] = aerich_cmd

        cli = McServerWebadminCli(cmd, di=self._di)
        await cli.run(subcmd, **kwargs)

    async def _check_users(self):
        users_service: UsersService = self._di.users_service

        if not await users_service.has_users():
            logger.info("No users exist yet. Open the web panel to create the admin account")

    async def _ensure_rcon_password(self):
        instances_service: InstancesService = self._di.instances_service
        rcon_pass = await instances_service.get_property("rcon.password")

        if rcon_pass:
            return

        logger.info("RCON password is not set. Generating a new one")

        password = random_password(24)

        await instances_service.set_property("rcon.password", password)
