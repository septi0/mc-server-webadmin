import asyncio
import json
import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from mcadmin.exceptions import NotFoundError, InvalidError, ConflictError
from mcadmin.libraries.mc_server.properties_generator import McServerPropertyError
from mcadmin.middlewares.errors import errors_middleware


def _call(path, exc):
    async def handler(request):
        raise exc

    async def run():
        return await errors_middleware(make_mocked_request("POST", path), handler)

    return asyncio.run(run())


@pytest.mark.parametrize("exc,status", [
    (InvalidError("bad"), 400),
    (McServerPropertyError("bad"), 400),
    (NotFoundError("missing"), 404),
    (ConflictError("busy"), 409),
])
def test_known_errors_map_to_status(exc, status):
    response = _call("/api/x", exc)

    assert response.status == status
    assert json.loads(response.body) == {"status": "error", "message": str(exc)}


def test_unexpected_error_hides_details():
    response = _call("/api/x", RuntimeError("secret internals"))

    assert response.status == 500
    assert "secret internals" not in response.body.decode()


def test_http_exceptions_pass_through():
    with pytest.raises(web.HTTPFound):
        _call("/api/x", web.HTTPFound("/login"))


def test_unexpected_error_on_pages_is_raised():
    with pytest.raises(RuntimeError):
        _call("/dashboard", RuntimeError("boom"))
