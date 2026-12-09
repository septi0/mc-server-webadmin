import logging
import aiohttp_jinja2
from aiohttp import web
from aiohttp_session import get_session
from mcadmin.utils.web import get_di
from mcadmin.exceptions import NotFoundError, ForbiddenError
from mcadmin.utils.validate import require_roles, validate_request
from mcadmin.services.users import UsersService
from mcadmin.services.sessions import SessionsService
from mcadmin.schemas.users import CreateUserSchema, UpdateUserSchema

admin_users_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)

CLI_HINT = "mc-server-webadmin users --help"


@admin_users_routes.get("/admin/users")
@require_roles(["admin"])
@aiohttp_jinja2.template("users.html")
async def users_template(request: web.Request):
    data = {}

    data["roles"] = ["admin", "user"]

    return data


@admin_users_routes.get("/api/admin/users")
@require_roles(["admin"])
async def admin_users_get(request: web.Request):
    users_service: UsersService = get_di(request).users_service

    users = await users_service.list_users()
    user_id = request["auth_user_id"]

    users_list = []

    for s in users:
        users_list.append(
            {
                "id": s.id,
                "username": s.username,
                "role": s.role,
                "created_at": str(s.created_at),
                "current": (s.id == user_id),
            }
        )

    return web.json_response(users_list)


@admin_users_routes.post("/api/admin/users")
@require_roles(["admin"])
@validate_request(CreateUserSchema)
async def admin_user_create(request: web.Request, body: CreateUserSchema):
    users_service: UsersService = get_di(request).users_service

    username = body.username
    password = body.password
    role = body.role

    await users_service.create_user(username=username, password=password, role=role)

    logger.info(f"User '{username}' created successfully")
    return web.json_response({"status": "success", "message": "User created successfully"})


@admin_users_routes.post(r"/api/admin/users/{user_id:\d+}")
@require_roles(["admin"])
@validate_request(UpdateUserSchema)
async def admin_user_update(request: web.Request, body: UpdateUserSchema):
    users_service: UsersService = get_di(request).users_service
    sessions_service: SessionsService = get_di(request).sessions_service

    user_id = int(request.match_info.get("user_id", 0))
    password = body.password
    role = body.role

    user = await users_service.get_user(id=user_id)

    if not user:
        raise NotFoundError("User not found")

    if user.id == request["auth_user_id"] and role != user.role:
        raise ForbiddenError(f"You can't change your own role here. Use the CLI: {CLI_HINT}")

    update = {"role": role}

    if password:
        update["password"] = password

    await users_service.update_user(user, **update)

    if password:
        session = await get_session(request)
        await sessions_service.delete_all_user_sessions(user.id, except_token=session.identity)

    logger.info(f"User '{user_id}' updated successfully")
    return web.json_response({"status": "success", "message": "User updated successfully"})


@admin_users_routes.delete(r"/api/admin/users/{user_id:\d+}")
@require_roles(["admin"])
async def admin_user_delete(request: web.Request):
    users_service: UsersService = get_di(request).users_service

    user_id = int(request.match_info.get("user_id", 0))

    user = await users_service.get_user(id=user_id)

    if not user:
        raise NotFoundError("User not found")

    if user.id == request["auth_user_id"]:
        raise ForbiddenError(f"You can't delete your own account here. Use the CLI: {CLI_HINT}")

    await users_service.delete_user(user)

    logger.info(f"User '{user_id}' deleted successfully")
    return web.json_response({"status": "success", "message": "User deleted successfully"})