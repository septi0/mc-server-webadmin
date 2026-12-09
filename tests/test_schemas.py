import json
import pytest
from pydantic import ValidationError
from mcadmin.schemas.oidc_providers import CreateOIDCProviderSchema, UpdateOIDCProviderSchema
from mcadmin.schemas.auth_methods import UpdateAuthMethodsSchema
from mcadmin.schemas.instances import CreateInstanceSchema
from mcadmin.schemas.users import SetupSchema
from mcadmin.schemas.config import ConfigSchema

OIDC_CONFIG = json.dumps({"issuer_url": "https://idp.example/", "client_id": "cid", "client_secret": "secret", "scope": "openid profile"})


@pytest.mark.parametrize("schema", [CreateOIDCProviderSchema, UpdateOIDCProviderSchema])
def test_oidc_form_booleans(schema):
    form = {"name": "idp", "default": "false", "allow_registration": "true", "auto_launch": "false", "config": OIDC_CONFIG}
    body = schema.model_validate(form)

    assert body.default is False
    assert body.allow_registration is True
    assert body.auto_launch is False


def test_oidc_form_rejects_bad_boolean():
    with pytest.raises(ValidationError):
        CreateOIDCProviderSchema.model_validate({"name": "idp", "auto_launch": "maybe", "config": OIDC_CONFIG})


def test_oidc_update_keeps_blank_secret():
    config = json.dumps({"issuer_url": "https://idp.example/", "client_id": "cid", "client_secret": "", "scope": "openid"})

    assert UpdateOIDCProviderSchema.model_validate({"name": "idp", "config": config}).config.client_secret == ""

    with pytest.raises(ValidationError):
        CreateOIDCProviderSchema.model_validate({"name": "idp", "config": config})


def test_oidc_config_rejects_bad_json():
    with pytest.raises(ValidationError):
        CreateOIDCProviderSchema.model_validate({"name": "idp", "config": "{not json"})


def test_auth_methods():
    assert UpdateAuthMethodsSchema.model_validate({"auth_methods": '["local", "oidc"]'}).auth_methods == ["local", "oidc"]

    for value in ("[]", '["ldap"]'):
        with pytest.raises(ValidationError):
            UpdateAuthMethodsSchema.model_validate({"auth_methods": value})


def test_create_instance_properties_parsed():
    body = CreateInstanceSchema.model_validate({"name": "w", "server_version": "1.20.1", "server_type": "forge", "properties": '{"hardcore": true, "max-players": 20}'})

    assert body.server_type == "forge"
    assert body.properties == {"hardcore": "true", "max-players": "20"}


@pytest.mark.parametrize("server_version,valid", [("1.20.1", True), ("1.21", True), ("1.20-rc1", True), ("1.21-pre2", True), ("26.1", True), ("24w05a", False), ("1.20.1a", False)])
def test_create_instance_server_version(server_version, valid):
    data = {"name": "w", "server_version": server_version}

    if valid:
        assert CreateInstanceSchema.model_validate(data).server_version == server_version
    else:
        with pytest.raises(ValidationError):
            CreateInstanceSchema.model_validate(data)


def test_create_instance_defaults():
    body = CreateInstanceSchema.model_validate({"name": "w", "server_version": "1.20.1"})

    assert body.server_type == "vanilla"
    assert body.properties == {}


def test_setup_passwords_must_match():
    with pytest.raises(ValidationError):
        SetupSchema.model_validate({"username": "admin", "password": "secret123", "password_confirm": "secret124"})

    assert SetupSchema.model_validate({"username": "admin", "password": "secret123", "password_confirm": "secret123"})


def test_config_rejects_unknown_section():
    with pytest.raises(ValidationError):
        ConfigSchema.model_validate({"webserver": {"port": 8080}})

    assert ConfigSchema.model_validate({"web_server": {"port": 8080}}).web_server.port == 8080
