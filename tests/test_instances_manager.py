import asyncio
import io
import zipfile
import pytest
from mcadmin.libraries.mc_server.instances_manager import McServerInstMgr, McServerInstMgrError


def _zip(files: dict) -> io.BytesIO:
    data = io.BytesIO()

    with zipfile.ZipFile(data, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)

    data.seek(0)
    return data


def _import(tmp_path, archive):
    instance_dir = tmp_path / "instance"
    instance_dir.mkdir()
    asyncio.run(McServerInstMgr(str(tmp_path), {})._import_world(str(instance_dir), archive))

    return instance_dir / "world"


def test_import_world_at_top(tmp_path):
    world = _import(tmp_path, _zip({"level.dat": "x", "region/r.0.0.mca": "r"}))

    assert (world / "level.dat").is_file() and (world / "region" / "r.0.0.mca").is_file()


def test_import_world_in_a_folder(tmp_path):
    world = _import(tmp_path, _zip({"MyWorld/level.dat": "x", "MyWorld/region/r.0.0.mca": "r", "__MACOSX/MyWorld/._level.dat": "m"}))

    assert sorted(p.name for p in world.iterdir()) == ["level.dat", "region"]


@pytest.mark.parametrize("files", [{"readme.txt": "x"}, {"a/level.dat": "x", "b/level.dat": "x"}])
def test_import_world_without_level_dat(tmp_path, files):
    with pytest.raises(McServerInstMgrError, match="level.dat"):
        _import(tmp_path, _zip(files))


def test_failed_create_leaves_no_folder(tmp_path):
    mgr = McServerInstMgr(str(tmp_path), {})

    with pytest.raises(McServerInstMgrError, match="not a valid zip"):
        asyncio.run(mgr.create_instance("1", server_type="vanilla", server_version="1.20.1", world_archive=io.BytesIO(b"PK\x03\x04broken")))

    assert not (tmp_path / "instances" / "1").exists()


@pytest.mark.parametrize("server_version,java", [("1.16.5", "java-8"), ("1.17", "java-17"), ("1.20.4", "java-17"), ("1.20.5", "java-21"), ("1.21.4", "java-21"), ("26.1", "java-25")])
def test_java_for_version(tmp_path, server_version, java):
    assert McServerInstMgr(str(tmp_path), {})._get_java_bin(server_version) == java
