import logging
from aiohttp import web
from mcadmin.utils.web import get_di, stream_events
from mcadmin.services.server import ServerService
from mcadmin.utils.validate import require_roles

server_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)


@server_routes.get("/api/server/status")
@require_roles(["user", "admin"])
async def status_get(request: web.Request):
    server_service: ServerService = get_di(request).server_service

    return web.json_response(server_service.get_server_status())


@server_routes.get("/api/server/info")
@require_roles(["user", "admin"])
async def info_get(request: web.Request):
    server_service: ServerService = get_di(request).server_service

    info = await server_service.get_server_connect_info()
    return web.json_response(info)


@server_routes.post("/api/server/start")
@require_roles(["user", "admin"])
async def start_post(request: web.Request):
    server_service: ServerService = get_di(request).server_service

    await server_service.start_server()

    logger.info("Server started successfully")
    return web.json_response({"status": "success", "message": "Server started successfully"})


@server_routes.post("/api/server/stop")
@require_roles(["user", "admin"])
async def stop_post(request: web.Request):
    server_service: ServerService = get_di(request).server_service

    await server_service.stop_server()

    logger.info("Server stopped successfully")
    return web.json_response({"status": "success", "message": "Server stopped successfully"})


@server_routes.post("/api/server/restart")
@require_roles(["user", "admin"])
async def restart_post(request: web.Request):
    server_service: ServerService = get_di(request).server_service

    await server_service.restart_server()

    logger.info("Server restarted successfully")
    return web.json_response({"status": "success", "message": "Server restarted successfully"})


@server_routes.get("/ws/server/stats")
@require_roles(["user", "admin"])
async def stats_ws(request: web.Request) -> web.WebSocketResponse:
    return await stream_events(request, "stats", scrollback=1)
