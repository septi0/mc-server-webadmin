import aiohttp_jinja2
from aiohttp import web
from mcadmin.utils.web import stream_events
from mcadmin.utils.validate import require_roles

logs_routes = web.RouteTableDef()


@logs_routes.get("/logs")
@require_roles(["user", "admin"])
@aiohttp_jinja2.template("logs.html")
async def logs_template(request: web.Request):
    return {}


@logs_routes.get("/ws/logs")
@require_roles(["user", "admin"])
async def logs_ws(request: web.Request) -> web.WebSocketResponse:
    return await stream_events(request, "logs", scrollback=20)
