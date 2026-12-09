import base64
import json
import pytest
from authlib.jose import JsonWebKey, KeySet
from authlib.jose.errors import JoseError
from mcadmin.services.oidc import jwt

CLAIMS = {"iss": "https://idp.example/", "sub": "alice"}


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def test_signed_token_accepted():
    key = JsonWebKey.generate_key("RSA", 2048, is_private=True)
    token = jwt.encode({"alg": "RS256"}, CLAIMS, key)

    assert jwt.decode(token, KeySet([key]))["sub"] == "alice"


def test_unsigned_token_rejected():
    key = JsonWebKey.generate_key("RSA", 2048, is_private=True)
    token = f"{_b64({'alg': 'none'})}.{_b64(CLAIMS)}."

    with pytest.raises(JoseError):
        jwt.decode(token, KeySet([key]))
