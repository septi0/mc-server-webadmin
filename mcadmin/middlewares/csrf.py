import logging
import urllib.parse
from aiohttp import web
from mcadmin.utils.web import get_di, json_error
from mcadmin.middlewares.real_ip import is_ip_trusted

__all__ = ["csrf_middleware"]

logger = logging.getLogger(__name__)

# browsers only send custom headers from same-origin scripts
API_HEADER = "X-McAdmin"


@web.middleware
async def csrf_middleware(request, handler):
    if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS") and not request.headers.get(API_HEADER):
        logger.warning(f"Refused {request.method} {request.path} without the {API_HEADER} header (ip: {request['real_ip']})")
        return json_error(f"Missing {API_HEADER} header", 403)

    if request.path.startswith("/ws/") and not _same_origin(request):
        logger.warning(f"Refused websocket {request.path} from origin '{request.headers.get('Origin')}' (host: {request.host}, ip: {request['real_ip']})")
        return json_error("Origin not allowed", 403)

    return await handler(request)


def _same_origin(request: web.Request) -> bool:
    origin = request.headers.get("Origin")

    # clients without an Origin header are not browsers, so they carry no ambient cookies
    if not origin:
        return True

    allowed_hosts = {request.host.lower()}
    forwarded_host = request.headers.get("X-Forwarded-Host", "")
    trusted_proxies = get_di(request).web_server_config["trusted_proxies"]

    if forwarded_host and request.remote and is_ip_trusted(request.remote, trusted_proxies):
        allowed_hosts.add(forwarded_host.split(",")[0].strip().lower())

    return urllib.parse.urlsplit(origin).netloc.lower() in allowed_hosts
