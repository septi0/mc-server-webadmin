import re
from pydantic import AfterValidator, BaseModel, Field, Json, field_validator
from aiohttp import web
from typing import Annotated, Any, Optional

server_version_pattern = r"^\d+\.\d+(?:\.\d+)?(?:-(?:pre|rc)\d+)?$"
zip_signatures = [b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08']


def _check_server_version(v: str) -> str:
    if not re.match(server_version_pattern, v):
        raise ValueError("Version must have the format '1.2.3'")
    return v


def _check_zip_upload(v: Any, label: str) -> web.FileField:
    if not isinstance(v, web.FileField):
        raise ValueError(f"{label} must be a file")
    elif not v.filename.endswith(".zip"):
        raise ValueError(f"{label} must be a .zip file")
    elif v.file.read(4) not in zip_signatures:
        raise ValueError(f"{label} is not a valid zip file")
    v.file.seek(0)

    return v


ServerVersion = Annotated[str, AfterValidator(_check_server_version)]


class CreateInstanceSchema(BaseModel):
    name: str = Field(title="Instance Name", max_length=30)
    server_version: ServerVersion = Field(title="Server Version")
    server_type: str = Field(title="Server Type", default="vanilla", max_length=30)
    properties: Json[dict[str, Any]] = Field(title="Properties", default={})
    world_archive: Optional[Any] = None

    @field_validator("properties")
    @classmethod
    def stringify_properties(cls, properties):
        # checkboxes send JSON booleans, server.properties values are strings
        return {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in properties.items()}

    @field_validator("world_archive")
    @classmethod
    def check_world_archive(cls, v):
        if not v:
            return v

        return _check_zip_upload(v, "World archive")

class UpdateInstanceSchema(BaseModel):
    id: str = Field(title="Instance ID")
    server_version: ServerVersion = Field(title="Server Version")


class AddInstanceDatapackSchema(BaseModel):
    datapack_archive: Any

    @field_validator("datapack_archive")
    @classmethod
    def check_datapack_archive(cls, v):
        return _check_zip_upload(v, "Datapack archive")

class AddInstanceModSchema(BaseModel):
    mod_jar: Any

    @field_validator("mod_jar")
    @classmethod
    def check_mod_jar(cls, v):
        if not isinstance(v, web.FileField):
            raise ValueError("Mod jar must be a file")
        elif not v.filename.endswith(".jar"):
            raise ValueError("Mod jar must be a .jar file")

        return v
