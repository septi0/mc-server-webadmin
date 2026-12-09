import asyncio
import logging
from types import SimpleNamespace
from aiohttp import web
from mcadmin.libraries.queue_dispatcher import EventQueue
from mcadmin.exceptions import NotFoundError, ForbiddenError

__all__ = ["get_di", "shutdown_websockets", "stream_events", "json_error", "get_instance_or_404", "require_capability"]

logger = logging.getLogger(__name__)


async def shutdown_websockets(app: web.Application) -> None:
    while app["websockets"]:
        ws = app["websockets"].pop()
        await ws.close()


async def drain_queue_into_websocket(q: EventQueue, ws: web.WebSocketResponse):
    while not ws.closed:
        try:
            msg = await q.get()

            if type(msg) is str:
                await ws.send_str(msg)
            elif type(msg) is dict:
                await ws.send_json(msg)
        except asyncio.CancelledError:
            break

        q.task_done()


async def stream_events(request: web.Request, event_type: str, *, scrollback: int) -> web.WebSocketResponse:
    """Stream the runner's events of one type to a websocket until the client leaves"""
    ev_dispatcher = get_di(request).mc_server_ev_dispatcher
    ws = web.WebSocketResponse(heartbeat=30, compress=True)

    await ws.prepare(request)

    request.app["websockets"].add(ws)

    q = ev_dispatcher.subscribe(event_type, scrollback=scrollback)
    listener_task = asyncio.create_task(drain_queue_into_websocket(q, ws))

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.ERROR:
                logger.error(f"WebSocket connection closed with exception {ws.exception()}")
                break
    except Exception as e:
        logger.exception(f"Error in WebSocket {request.path}: {e}")
    finally:
        request.app["websockets"].discard(ws)
        await ws.close() if not ws.closed else None

        listener_task.cancel()
        await asyncio.gather(listener_task, return_exceptions=True)
        ev_dispatcher.unsubscribe(q)

    return ws


def get_di(request: web.Request) -> SimpleNamespace:
    return request.app["di"]


def json_error(message: str, status: int) -> web.Response:
    return web.json_response({"status": "error", "message": message}, status=status)


async def get_instance_or_404(request: web.Request):
    instance = await get_di(request).instances_service.get_instance(id=int(request.match_info["instance_id"]))

    if not instance:
        raise NotFoundError("Instance not found")

    return instance


def require_capability(request: web.Request, instance, capability: str, message: str) -> None:
    if capability not in get_di(request).instances_service.get_server_capabilities(instance.server_type):
        raise ForbiddenError(message)


def get_filename(file_obj: web.FileField, *, strip_ext: bool = False) -> str:
    filename = getattr(file_obj, "filename", "unknown")

    if strip_ext:
        filename = filename.rsplit(".", 1)[0]
    return filename
