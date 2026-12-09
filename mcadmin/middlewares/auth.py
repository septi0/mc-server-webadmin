import urllib.parse
import logging
from datetime import datetime, timezone
from aiohttp import web
from aiohttp_session import get_session
from mcadmin.utils.web import get_di, json_error
from mcadmin.services.users import UsersService

__all__ = ["auth_middleware"]

logger = logging.getLogger(__name__)

# guests only send small forms (login, setup, OIDC logout), the 1 GB limit is for logged-in uploads
GUEST_MAX_BODY = 64 * 1024

@web.middleware
async def auth_middleware(request, handler):
    # public paths
    if request.path.startswith("/static/") or request.path == "/health":
        return await handler(request)

    base_url: str = get_di(request).base_url
    users_service: UsersService = get_di(request).users_service
    session = await get_session(request)

    user_id = session.get("user_id", 0)
    user = await users_service.get_user(id=user_id) if user_id else None

    if user_id and not user:
        # user was deleted
        session.invalidate()
        user_id = 0

    username = user.username if user else ""
    role = user.role if user else "guest"

    required_roles = getattr(handler, "required_roles", None)

    if required_roles and role not in required_roles:
        # APIs answer 401 to guests, 403 to users without the role
        if request.path.startswith("/api/"):
            if role == "guest":
                return json_error("Not logged in", 401)

            return json_error("Access denied", 403)

        if role == "guest":
            # pages redirect to login
            # the proxy strips base_url, so it's added back for the browser
            next_qs = urllib.parse.quote(base_url + str(request.rel_url).lstrip("/"))
            raise web.HTTPFound(f"{base_url}login?redirect={next_qs}")
        else:
            # other roles redirect to dashboard
            raise web.HTTPFound(f"{base_url}dashboard")

    if not user and request.body_exists and (request.content_length is None or request.content_length > GUEST_MAX_BODY):
        logger.warning(f"Refused {request.method} {request.path} with a large body from a guest (ip: {request['real_ip']})")
        return json_error("Request body too large", 413)

    now = datetime.now(timezone.utc).timestamp()

    # changing the session writes its row, so activity is recorded at most once a minute
    if user_id and now - session.get("last_activity", 0) > 60:
        session["last_activity"] = now

    # make username available to endpoints
    request["auth_user_id"] = user_id
    request["auth_username"] = username
    request["auth_role"] = role

    return await handler(request)
