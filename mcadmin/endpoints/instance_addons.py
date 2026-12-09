import aiohttp_jinja2
from aiohttp import web
from mcadmin.utils.web import get_di, get_filename, get_instance_or_404, require_capability
from mcadmin.exceptions import InvalidError, NotFoundError
from mcadmin.services.instances import InstancesService
from mcadmin.utils.validate import validate_request, require_roles
from mcadmin.schemas.instances import AddInstanceModSchema, AddInstanceDatapackSchema

instance_addons_routes = web.RouteTableDef()

# addon kind (also the URL segment and the server capability) -> its page and upload form
ADDON_KINDS = {
    "mods": {"label": "Mod", "template": "instance_mods.html", "schema": AddInstanceModSchema, "file_field": "mod_jar"},
    "datapacks": {"label": "Datapack", "template": "instance_datapacks.html", "schema": AddInstanceDatapackSchema, "file_field": "datapack_archive"},
}


def _add_routes(kind: str, label: str, template: str, schema, file_field: str) -> None:
    not_supported = f"{label}s are not supported for this instance type"

    async def _get_addon_or_404(request: web.Request, instance):
        addon = await get_di(request).instances_service.get_addon(instance, kind, int(request.match_info["addon_id"]))

        if not addon:
            raise NotFoundError(f"{label} not found")

        return addon

    @instance_addons_routes.get(f"/instances/{{instance_id:\\d+}}/{kind}")
    @require_roles(["user", "admin"])
    @aiohttp_jinja2.template(template)
    async def addons_template(request: web.Request):
        instance = await get_instance_or_404(request)
        require_capability(request, instance, kind, not_supported)

        return {"instance": instance}

    @instance_addons_routes.get(f"/api/instances/{{instance_id:\\d+}}/{kind}")
    @require_roles(["user", "admin"])
    async def addons_get(request: web.Request):
        instances_service: InstancesService = get_di(request).instances_service

        instance = await get_instance_or_404(request)
        require_capability(request, instance, kind, not_supported)

        addons = await instances_service.list_addons(instance, kind)

        addons_list = []

        for b in addons:
            addons_list.append(
                {
                    "id": b.id,
                    "name": b.name,
                    "enabled": b.enabled,
                    "added_at": str(b.added_at),
                    "modified_at": str(b.modified_at),
                }
            )

        return web.json_response(addons_list)

    @instance_addons_routes.post(f"/api/instances/{{instance_id:\\d+}}/{kind}")
    @require_roles(["user", "admin"])
    @validate_request(schema)
    async def addon_add(request: web.Request, body):
        instances_service: InstancesService = get_di(request).instances_service

        upload = getattr(body, file_field)

        instance = await get_instance_or_404(request)
        require_capability(request, instance, kind, not_supported)

        await instances_service.add_addon(instance, kind, file=upload.file, name=get_filename(upload, strip_ext=True))

        return web.json_response({"status": "success", "message": f"{label} successfully added"})

    @instance_addons_routes.post(f"/api/instances/{{instance_id:\\d+}}/{kind}/{{addon_id:\\d+}}")
    @require_roles(["user", "admin"])
    async def addon_edit(request: web.Request):
        instances_service: InstancesService = get_di(request).instances_service

        post_data = await request.post()

        enabled = str(post_data.get("enabled", ""))

        instance = await get_instance_or_404(request)
        addon = await _get_addon_or_404(request, instance)

        if enabled not in ("0", "1"):
            raise InvalidError("Enabled must be 0 or 1")

        await instances_service.update_addon(instance, kind, addon, enabled=enabled == "1")

        return web.json_response({"status": "success", "message": f"{label} successfully updated"})

    @instance_addons_routes.delete(f"/api/instances/{{instance_id:\\d+}}/{kind}/{{addon_id:\\d+}}")
    @require_roles(["user", "admin"])
    async def addon_delete(request: web.Request):
        instances_service: InstancesService = get_di(request).instances_service

        instance = await get_instance_or_404(request)
        addon = await _get_addon_or_404(request, instance)

        await instances_service.delete_addon(instance, kind, addon)

        return web.json_response({"status": "success", "message": f"{label} successfully deleted"})


for _kind, _spec in ADDON_KINDS.items():
    _add_routes(_kind, **_spec)
