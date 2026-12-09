import aiohttp_jinja2
from aiohttp import web
from mcadmin.utils.web import get_di, get_instance_or_404
from mcadmin.exceptions import NotFoundError
from mcadmin.services.instances import InstancesService
from mcadmin.utils.validate import require_roles

instance_backups_routes = web.RouteTableDef()


@instance_backups_routes.get(r"/instances/{instance_id:\d+}/backups")
@require_roles(["user", "admin"])
@aiohttp_jinja2.template("instance_backups.html")
async def instance_backups_template(request: web.Request):
    instance = await get_instance_or_404(request)

    return {"instance": instance}


@instance_backups_routes.get(r"/api/instances/{instance_id:\d+}/backups")
@require_roles(["user", "admin"])
async def instance_backups_get(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)
    backups = await instances_service.list_backups(instance)

    backups_list = []

    for b in backups:
        backups_list.append(
            {
                "id": b.id,
                "created_at": str(b.created_at),
                "type": b.type,
                "server_version": b.metadata.get("instance", {}).get("server_version", ""),
            }
        )

    return web.json_response(backups_list)


@instance_backups_routes.post(r"/api/instances/{instance_id:\d+}/backups")
@require_roles(["user", "admin"])
async def instance_backup_create(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)

    await instances_service.create_backup(instance, "user")

    return web.json_response({"status": "success", "message": "Backup successfully created"})


@instance_backups_routes.delete(r"/api/instances/{instance_id:\d+}/backups/{backup_id:\d+}")
@require_roles(["user", "admin"])
async def instance_backup_delete(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)
    backup = await _get_backup_or_404(request, instance)

    await instances_service.delete_backup(instance, backup)

    return web.json_response({"status": "success", "message": "Backup successfully deleted"})


@instance_backups_routes.post(r"/api/instances/{instance_id:\d+}/backups/{backup_id:\d+}/restore")
@require_roles(["user", "admin"])
async def instance_backup_restore(request: web.Request):
    instances_service: InstancesService = get_di(request).instances_service

    instance = await get_instance_or_404(request)
    backup = await _get_backup_or_404(request, instance)

    await instances_service.restore_backup(instance, backup)

    return web.json_response({"status": "success", "message": "Backup successfully restored"})


async def _get_backup_or_404(request: web.Request, instance):
    backup = await get_di(request).instances_service.get_backup(instance, int(request.match_info["backup_id"]))

    if not backup:
        raise NotFoundError("Backup not found")

    return backup
