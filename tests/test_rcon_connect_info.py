import pytest
from mcadmin.libraries.mc_server.instances_manager import McServerInstMgr


@pytest.mark.parametrize("server_ip,expected", [("0.0.0.0", "127.0.0.1"), ("", "127.0.0.1"), ("::", "::1"), ("10.1.2.3", "10.1.2.3")])
def test_rcon_host(tmp_path, server_ip, expected):
    info = McServerInstMgr(str(tmp_path), {"server_ip": server_ip, "rcon_port": 25580}).get_rcon_connect_info()

    assert info == {"ip": expected, "port": 25580}
