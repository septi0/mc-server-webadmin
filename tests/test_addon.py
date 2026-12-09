import asyncio
import io
from mcadmin.libraries.mc_server.addon import McServerAddon


def test_add_toggle_and_list(tmp_path):
    addon = McServerAddon(str(tmp_path / "mods"), ".jar")

    async def run():
        await addon.add("7", file=io.BytesIO(b"jar-7"))
        await addon.add("12", file=io.BytesIO(b"jar-12"))
        await addon.disable("7")

    asyncio.run(run())

    assert (tmp_path / "mods" / "7.jar.disabled").read_bytes() == b"jar-7"
    assert addon.list() == [(7, False), (12, True)]


def test_list_ignores_other_files(tmp_path):
    folder = tmp_path / "datapacks"
    folder.mkdir()

    for name in ["3.zip", "4.zip.disabled", "vanilla", "custom.zip", "5.jar", "6.zip.bak"]:
        (folder / name).write_bytes(b"")

    assert McServerAddon(str(folder), ".zip").list() == [(3, True), (4, False)]


def test_list_missing_folder(tmp_path):
    assert McServerAddon(str(tmp_path / "nope"), ".zip").list() == []


def test_delete_disabled(tmp_path):
    addon = McServerAddon(str(tmp_path / "mods"), ".jar")

    async def run():
        await addon.add("7", file=io.BytesIO(b"jar-7"))
        await addon.disable("7")
        await addon.delete("7")

    asyncio.run(run())

    assert addon.list() == []
