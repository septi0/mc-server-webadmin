import logging
import aiohttp_jinja2
from aiohttp import web
from aiohttp_session import get_session
from mcadmin.utils.web import get_di
from mcadmin.utils.validate import validate_request, require_roles
from mcadmin.services.users import UsersService
from mcadmin.services.sessions import SessionsService
from mcadmin.services.oidc import OIDCService
from mcadmin.schemas.users import UpdatePasswordSchema
from mcadmin.exceptions import NotFoundError, InvalidError, ConflictError

user_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)


@user_routes.get("/profile")
@user_routes.post("/profile")
@require_roles(["user", "admin"])
@aiohttp_jinja2.template("profile.html")
async def profile_template(request: web.Request):
    return {}


@user_routes.get("/api/self/sessions")
@require_roles(["user", "admin"])
async def user_sessions_get(request: web.Request):
    sessions_service: SessionsService = get_di(request).sessions_service

    session = await get_session(request)
    user_sessions = await sessions_service.get_user_sessions(request["auth_user_id"])
    user_sessions_list = []

    for s in user_sessions:
        user_sessions_list.append(
            {
                "id": s.id,
                "device": s.device,
                "ip": s.ip,
                "created_at": str(s.created_at),
                "updated_at": str(s.updated_at),
                "current": (s.token == session.identity),
            }
        )

    return web.json_response(user_sessions_list)


@user_routes.get("/api/self/identities")
@require_roles(["user", "admin"])
async def user_identities_get(request: web.Request):
    users_service: UsersService = get_di(request).users_service
    oidc_service: OIDCService = get_di(request).oidc_service

    identities = await users_service.get_user_identities(request["auth_user_id"])
    identities_list = []

    for identity in identities:
        provider = await oidc_service.get_oidc_provider(id=identity.provider_id)
        identities_list.append({
            "id": identity.id,
            "provider_name": provider.name if provider else "Unknown",
            "added_at": str(identity.added_at),
        })

    return web.json_response(identities_list)


@user_routes.delete(r"/api/self/sessions/{sess_id:\d+}")
@require_roles(["user", "admin"])
async def user_session_delete(request: web.Request):
    sessions_service: SessionsService = get_di(request).sessions_service

    session_id = int(request.match_info.get("sess_id", 0))
    user_id = request["auth_user_id"]

    session = await sessions_service.get_user_session(user_id, session_id)

    if not session:
        raise NotFoundError("Session not found")

    await sessions_service.delete_user_session(user_id, session_id)

    return web.json_response({"status": "success", "message": "Session deleted successfully"})


@user_routes.delete(r"/api/self/identities/{identity_id:\d+}")
@require_roles(["user", "admin"])
async def user_identity_delete(request: web.Request):
    users_service: UsersService = get_di(request).users_service

    identity_id = int(request.match_info.get("identity_id", 0))
    user_id = request["auth_user_id"]

    identity = await users_service.get_user_identity(id=identity_id, user_id=user_id)

    if not identity:
        raise NotFoundError("Identity not found")

    user = await users_service.get_user(id=user_id)

    # a passwordless user would have no way left to log in
    if not user.password and len(await users_service.get_user_identities(user_id)) == 1:
        raise ConflictError("Set a password before removing your only linked account")

    await users_service.delete_user_identity(identity)

    return web.json_response({"status": "success", "message": "Identity deleted successfully"})


@user_routes.post("/api/self/update")
@require_roles(["user", "admin"])
@validate_request(UpdatePasswordSchema)
async def user_update(request: web.Request, body: UpdatePasswordSchema):
    users_service: UsersService = get_di(request).users_service
    sessions_service: SessionsService = get_di(request).sessions_service

    user = await users_service.check_password(request["auth_username"], body.current_password, validate_passwordless=True)

    if not user:
        raise InvalidError("Current password is incorrect")

    await users_service.update_user(user, password=body.new_password)

    session = await get_session(request)
    await sessions_service.delete_all_user_sessions(user.id, except_token=session.identity)

    logger.info(f"User '{user.username}' updated their password")
    return web.json_response({"status": "success", "message": "Password updated successfully"})
