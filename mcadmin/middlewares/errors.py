import logging
from aiohttp import web
from tortoise.exceptions import IntegrityError
from mcadmin.exceptions import NotFoundError, InvalidError, ForbiddenError, ConflictError
from mcadmin.libraries.mc_rcon import MCRconError
from mcadmin.libraries.mc_server.addon import McServerAddonError
from mcadmin.libraries.mc_server.backup import McServerBackupError
from mcadmin.libraries.mc_server.catalog import McServerCatalogError
from mcadmin.libraries.mc_server.instances_manager import McServerInstMgrError
from mcadmin.libraries.mc_server.properties_generator import McServerPropertyError
from mcadmin.libraries.mc_server.runner import McServerRunnerError
from mcadmin.utils.web import json_error

__all__ = ["errors_middleware"]

logger = logging.getLogger(__name__)

# errors whose message is meant for the user, and the status they answer with
ERROR_STATUSES: list[tuple[type[Exception], int]] = [
    (InvalidError, 400),
    (McServerPropertyError, 400),
    (McServerCatalogError, 400),
    (ForbiddenError, 403),
    (NotFoundError, 404),
    (ConflictError, 409),
    (McServerRunnerError, 409),
    (MCRconError, 409),
    (McServerAddonError, 409),
    (McServerBackupError, 409),
    (McServerInstMgrError, 409),
]


@web.middleware
async def errors_middleware(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except IntegrityError:
        logger.warning(f"{request.method} {request.path} refused: a unique value is already taken")
        return _error_response(request, "That name is already taken", 409)
    except Exception as e:
        status = next((s for cls, s in ERROR_STATUSES if isinstance(e, cls)), None)

        if status is None:
            if not request.path.startswith("/api/"):
                raise

            logger.exception(f"{request.method} {request.path} failed")
            return json_error("Unexpected error, see the panel's log for details", 500)

        logger.warning(f"{request.method} {request.path} refused: {e}")
        return _error_response(request, str(e), status)


def _error_response(request: web.Request, message: str, status: int) -> web.Response:
    if request.path.startswith("/api/"):
        return json_error(message, status)

    return web.Response(text=message, status=status)
