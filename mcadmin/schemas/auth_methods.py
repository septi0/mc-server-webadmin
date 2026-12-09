from pydantic import BaseModel, field_validator, Field, Json
from typing import Literal, List

class UpdateAuthMethodsSchema(BaseModel):
    auth_methods: Json[List[Literal["local", "oidc"]]] = Field(title="Authentication Methods")

    @field_validator("auth_methods")
    @classmethod
    def at_least_one(cls, v):
        if not v:
            raise ValueError("At least one auth method is required")
        return v
