import pytest
from mcadmin.libraries.mc_server.properties_generator import McServerPropertiesGenerator, McServerPropertyError


@pytest.mark.parametrize("value", ["hello\nenable-query=true", "hello\r\nx=y", "hello\r"])
def test_line_breaks_rejected(value):
    with pytest.raises(McServerPropertyError):
        McServerPropertiesGenerator.validate_properties({"motd": value})


def test_colour_codes_kept():
    McServerPropertiesGenerator.validate_properties({"motd": "\\u00a7aGreen server"})


@pytest.mark.parametrize("properties", [{"unknown-key": "1"}, {"pvp": "maybe"}, {"max-players": "ten"}, {"gamemode": "god"}])
def test_invalid_properties_rejected(properties):
    with pytest.raises(McServerPropertyError):
        McServerPropertiesGenerator.validate_properties(properties)
