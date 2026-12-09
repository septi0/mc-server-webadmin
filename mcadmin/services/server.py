import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator, Awaitable, Callable
from mcadmin.models.global_properties import GlobalProperties
from mcadmin.libraries.mc_server import McServerRunner, McServerInstMgr
from mcadmin.libraries.mc_rcon import MCRcon, MCRconError
from mcadmin.exceptions import ConflictError


class ServerService:
    def __init__(self, *, mc_server_runner: McServerRunner, mc_server_inst_mgr: McServerInstMgr):
        self._mc_server_runner: McServerRunner = mc_server_runner
        self._mc_server_inst_mgr: McServerInstMgr = mc_server_inst_mgr

    def get_server_status(self) -> str:
        return self._mc_server_runner.get_server_status()

    async def start_server(self) -> None:
        await self._mc_server_runner.start_server()

    async def stop_server(self) -> None:
        await self._mc_server_runner.stop_server()

    async def restart_server(self) -> None:
        await self._mc_server_runner.restart_server()

    @asynccontextmanager
    async def rcon_connect(self, *, io_timeout: int = 5) -> AsyncIterator[Callable[[str], Awaitable[str]]]:
        connect_info = self._mc_server_inst_mgr.get_rcon_connect_info()
        prop = await GlobalProperties.get(key="rcon.password")

        conn = MCRcon(connect_info["ip"], prop.value, port=connect_info["port"], io_timeout=io_timeout)

        try:
            yield conn.command
        finally:
            await conn.disconnect()

    @asynccontextmanager
    async def saving_paused(self) -> AsyncIterator[None]:
        """Flush the world to disk and keep the server from writing it until the block ends"""
        try:
            # flushing a big world can take minutes
            async with self.rcon_connect(io_timeout=120) as command:
                await command("save-off")

                try:
                    await command("save-all flush")
                    yield
                finally:
                    await command("save-on")
        except (MCRconError, TimeoutError) as e:
            raise ConflictError(f"Can't pause world saving over RCON, so the world can't be copied safely ({str(e) or 'timed out'})") from e

    async def get_server_connect_info(self) -> dict:
        # DNS and the outbound address lookup can block, keep them off the event loop
        return await asyncio.to_thread(self._mc_server_inst_mgr.get_server_connect_info)
