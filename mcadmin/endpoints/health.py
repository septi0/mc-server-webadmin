import logging
from aiohttp import web
from tortoise import Tortoise

health_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)


# public, for container health checks: reports only whether the panel and its database answer
@health_routes.get("/health")
async def health_get(request: web.Request):
    try:
        await Tortoise.get_connection("default").execute_query("SELECT 1")
    except Exception as e:
        logger.warning(f"Health check failed: {e}")
        return web.json_response({"status": "error"}, status=503)

    return web.json_response({"status": "ok"})
