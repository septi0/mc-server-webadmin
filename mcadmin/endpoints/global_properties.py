from aiohttp import web
from mcadmin.utils.web import get_di
from mcadmin.services.instances import InstancesService
from mcadmin.utils.validate import require_roles
from mcadmin.exceptions import InvalidError

global_properties_routes = web.RouteTableDef()

# properties users may set for all instances, white-list mirrors enforce-whitelist
GLOBAL_PROPERTIES = ["allow-flight", "difficulty", "gamemode", "max-players", "motd", "enforce-whitelist"]


@global_properties_routes.get("/api/global-properties")
@require_roles(["user", "admin"])
async def global_properties_get(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    global_properties = await instances_service.get_properties()
    global_properties_dict = {}

    for prop in global_properties:
        if prop.key in GLOBAL_PROPERTIES:
            global_properties_dict[prop.key] = prop.value

    return web.json_response(global_properties_dict)


@global_properties_routes.post("/api/global-properties")
@require_roles(["user", "admin"])
async def global_properties_update(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    post_data = await request.post()

    properties = {key: value for key, value in post_data.items()}

    for key in properties:
        if key not in GLOBAL_PROPERTIES:
            raise InvalidError(f"Property '{key}' can't be set here")

    whitelist = properties.get("enforce-whitelist", None)

    if whitelist:
        properties["white-list"] = whitelist

    instances_service.validate_properties(properties)

    await instances_service.set_properties(properties)

    return web.json_response({"status": "success", "message": "Global properties updated successfully"})
