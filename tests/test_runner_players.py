import asyncio
from mcadmin.libraries.mc_server.runner import McServerRunner

PREFIX = "[12:00:00] [Server thread/INFO]: "
FORGE_PREFIX = "[12:00:00] [Server thread/INFO] [minecraft/MinecraftServer]: "


def _players_after(tmp_path, lines):
    runner = McServerRunner(str(tmp_path), {})

    async def feed():
        for line in lines:
            await runner._process_server_log(line)

    asyncio.run(feed())
    return runner._server_stats.get("players", 0)


def test_join_and_leave(tmp_path):
    lines = [PREFIX + "Steve joined the game", FORGE_PREFIX + "Alex joined the game", PREFIX + "Steve lost connection: Disconnected", PREFIX + "Steve left the game"]

    assert _players_after(tmp_path, lines) == 1


def test_failed_login_and_chat_ignored(tmp_path):
    lines = [
        PREFIX + "Steve joined the game",
        PREFIX + "Notch lost connection: You are not white-listed on this server!",
        PREFIX + "<Steve> Alex left the game",
        PREFIX + "<Steve> joined the game",
    ]

    assert _players_after(tmp_path, lines) == 1


def test_leave_of_unknown_player(tmp_path):
    assert _players_after(tmp_path, [PREFIX + "Steve left the game"]) == 0


def test_system_chat_join_and_leave(tmp_path):
    lines = [
        "[20:18:42] [Server thread/INFO]: System chat: Steve joined the game",
        "[20:18:50] [Server thread/INFO]: System chat: Alex joined the game",
        "[20:18:55] [Server thread/INFO]: <Alex> System chat: Bob joined the game",
        "[20:19:05] [Server thread/INFO]: System chat: Steve left the game",
    ]

    assert _players_after(tmp_path, lines) == 1
