from pydantic import BaseModel, Field, Json, field_validator
from typing import Optional

class OIDCProviderConfig(BaseModel):
    issuer_url: str = Field(title="Issuer URL", min_length=5, max_length=300)
    client_id: str = Field(title="Client ID", min_length=2, max_length=200)
    client_secret: str = Field(title="Client Secret", min_length=2, max_length=200)
    scope: str = Field(title="Scope", max_length=500)

    @field_validator("scope")
    def validate_scope(cls, v):
        if "openid" not in v:
            raise ValueError("Scope must contain 'openid'")
        return v

class UpdateOIDCProviderConfig(OIDCProviderConfig):
    client_secret: str = Field(title="Client Secret", default="", max_length=200)

class CreateOIDCProviderSchema(BaseModel):
    name: str = Field(title="Name", min_length=2, max_length=100)
    default: bool = Field(title="Default", default=False)
    allow_registration: bool = Field(title="Auto Register", default=False)
    auto_launch: bool = Field(title="Auto Launch", default=False)
    user_claim: Optional[str] = Field(title="User Claim", max_length=100, default=None)
    config: Json[OIDCProviderConfig] = Field(title="Config")

class UpdateOIDCProviderSchema(CreateOIDCProviderSchema):
    config: Json[UpdateOIDCProviderConfig] = Field(title="Config")
