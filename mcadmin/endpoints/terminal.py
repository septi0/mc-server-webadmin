import logging
import aiohttp_jinja2
from aiohttp import web
from aiohttp_session import get_session
from mcadmin.utils.web import get_di
from mcadmin.services.server import ServerService
from mcadmin.services.sessions import SessionsService
from mcadmin.services.users import UsersService
from mcadmin.utils.validate import require_roles

terminal_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)

TERMINAL_ROLES = ["user", "admin"]


@terminal_routes.get("/terminal")
@require_roles(TERMINAL_ROLES)
@aiohttp_jinja2.template("terminal.html")
async def terminal_template(request: web.Request):
    return {}


@terminal_routes.get("/ws/terminal")
@require_roles(TERMINAL_ROLES)
async def terminal_ws(request: web.Request) -> web.WebSocketResponse:
    server_service: ServerService = get_di(request).server_service
    sessions_service: SessionsService = get_di(request).sessions_service
    users_service: UsersService = get_di(request).users_service
    token = (await get_session(request)).identity
    user_id = request["auth_user_id"]
    ws = web.WebSocketResponse(heartbeat=30, compress=True)

    await ws.prepare(request)

    request.app["websockets"].add(ws)

    try:
        async with server_service.rcon_connect() as command:
            async for msg in ws:
                if msg.type == web.WSMsgType.ERROR:
                    logger.error(f"WebSocket connection closed with exception {ws.exception()}")
                    break
                elif msg.type == web.WSMsgType.TEXT:
                    # the socket outlives logout, deletion and role changes, so access is checked per command
                    user = await users_service.get_user(id=user_id)

                    if not user or user.role not in TERMINAL_ROLES or not await sessions_service.session_exists(token):
                        break

                    data = msg.data.strip()

                    try:
                        response = await command(data)
                    except Exception as e:
                        logger.error(f"Error occurred while processing command '{data}': {e}")
                        await ws.send_str("RCON server unreachable")
                    else:
                        logger.debug(f"Terminal command received: {data} and responded with: {response}")
                        await ws.send_str(response)
    except Exception as e:
        logger.exception(f"Error in WebSocket logs stream: {e}")
    finally:
        request.app["websockets"].discard(ws)
        await ws.close() if not ws.closed else None

    return ws
