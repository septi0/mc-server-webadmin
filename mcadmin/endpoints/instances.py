import logging
from aiohttp import web
from packaging import version
from mcadmin.utils.web import get_di, get_instance_or_404
from mcadmin.exceptions import InvalidError, ConflictError
from mcadmin.utils.validate import validate_request, require_roles
from mcadmin.services.instances import InstancesService
from mcadmin.schemas.instances import CreateInstanceSchema, UpdateInstanceSchema

instances_routes = web.RouteTableDef()
logger = logging.getLogger(__name__)

# properties users may set when creating an instance
INSTANCE_PROPERTIES = ["hardcore", "level-seed", "level-type"]


@instances_routes.get("/api/instances")
@require_roles(["user", "admin"])
async def instances_get(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instances = await instances_service.list_instances()

    instances_list = []
    server_types = instances_service.get_server_types()

    for instance in instances:
        instances_list.append(
            {
                "id": instance.id,
                "name": instance.name,
                "server_version": instance.server_version,
                "server_type": instance.server_type,
                "active": instance.active,
                "created_at": str(instance.created_at),
                "updated_at": str(instance.updated_at),
                "server_capabilities": server_types.get(instance.server_type, {}).get("capabilities", []),
            }
        )

    return web.json_response(instances_list)


@instances_routes.get("/api/instances/active")
@require_roles(["user", "admin"])
async def active_instance_get(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    active_instance = await instances_service.get_active_instance()

    if not active_instance:
        return web.json_response({})

    active_instance_dict = {
        "id": active_instance.id,
        "name": active_instance.name,
        "server_version": active_instance.server_version,
        "server_type": active_instance.server_type,
        "created_at": str(active_instance.created_at),
        "updated_at": str(active_instance.updated_at),
    }

    return web.json_response(active_instance_dict)


@instances_routes.post("/api/instances")
@require_roles(["user", "admin"])
@validate_request(CreateInstanceSchema)
async def instance_create(request: web.Request, body: CreateInstanceSchema):
    instances_service: InstancesService = get_di(request).instances_service

    name = body.name
    server_version = body.server_version
    server_type = body.server_type
    world_archive = body.world_archive

    min_version = instances_service.get_min_server_version()

    if version.parse(server_version) < version.parse(min_version):
        raise InvalidError(f"Server version must be {min_version} or greater")

    if not world_archive or not isinstance(world_archive, web.FileField):
        properties = body.properties
        world_archive = None

        for key in properties:
            if key not in INSTANCE_PROPERTIES:
                raise InvalidError(f"Property '{key}' can't be set here")
    else:
        properties = {}
        world_archive = world_archive.file

    instances_service.validate_properties(properties)

    instance = await instances_service.create_instance(
        name=name,
        server_version=server_version,
        server_type=server_type,
        properties=properties,
        world_archive=world_archive,
    )

    logger.info(f"Instance '{instance.id}' created successfully")
    return web.json_response({"status": "success", "message": "Instance created successfully"})


@instances_routes.post(r"/api/instances/{instance_id:\d+}")
@require_roles(["user", "admin"])
@validate_request(UpdateInstanceSchema)
async def instance_update(request: web.Request, body: UpdateInstanceSchema):
    instances_service: InstancesService = get_di(request).instances_service

    server_version = body.server_version

    instance = await get_instance_or_404(request)

    if version.parse(server_version) <= version.parse(instance.server_version):
        raise InvalidError("Server version must be greater than current version")

    await instances_service.update_instance(instance, server_version=server_version)

    return web.json_response({"status": "success", "message": "Instance updated successfully"})


@instances_routes.delete(r"/api/instances/{instance_id:\d+}")
@require_roles(["user", "admin"])
async def instance_delete(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)

    await instances_service.delete_instance(instance)

    logger.info(f"Instance '{instance.id}' deleted successfully")
    return web.json_response({"status": "success", "message": "Instance deleted successfully"})


@instances_routes.post(r"/api/instances/{instance_id:\d+}/activate")
@require_roles(["user", "admin"])
async def instance_activate(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)

    if instance.active:
        raise ConflictError("Instance is already active")

    await instances_service.activate_instance(instance)

    logger.info(f"Instance '{instance.id}' activated successfully")
    return web.json_response({"status": "success", "message": "Instance activated successfully"})
