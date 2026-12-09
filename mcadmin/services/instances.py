import contextlib
import logging
from typing import BinaryIO
from tortoise.transactions import in_transaction
from mcadmin.models.instances import Instances
from mcadmin.models.global_properties import GlobalProperties
from mcadmin.models.instance_backups import InstanceBackups
from mcadmin.models.instance_datapacks import InstanceDatapacks
from mcadmin.models.instance_mods import InstanceMods
from mcadmin.models.app_config import AppConfig
from mcadmin.services.server import ServerService
from mcadmin.libraries.mc_server import McServerRunner, McServerInstMgr

ADDON_MODELS = {"mods": InstanceMods, "datapacks": InstanceDatapacks}

AUTO_BACKUPS_KEPT = 5
# automatic backups up to this backup id were made before retention existed and are never removed
AUTO_BACKUP_RETENTION_KEY = "auto_backup_retention_after_id"

logger = logging.getLogger(__name__)


class InstancesService:

    def __init__(
        self,
        *,
        server_service: ServerService,
        mc_server_runner: McServerRunner,
        mc_server_inst_mgr: McServerInstMgr,
    ) -> None:
        self._server_service: ServerService = server_service
        self._mc_server_runner: McServerRunner = mc_server_runner
        self._mc_server_inst_mgr: McServerInstMgr = mc_server_inst_mgr

    async def create_instance(self, *, world_archive: BinaryIO | None = None, **kwargs) -> Instances:
        await self._mc_server_inst_mgr.download_version(kwargs["server_type"], kwargs["server_version"])

        instance = await Instances.create(**kwargs)

        try:
            await self._mc_server_inst_mgr.create_instance(
                str(instance.id),
                world_archive=world_archive,
                server_type=instance.server_type,
                server_version=instance.server_version,
            )
        except Exception:
            await instance.delete()
            raise

        return instance

    async def activate_instance(self, instance: Instances) -> None:
        await self._mc_server_inst_mgr.download_version(instance.server_type, instance.server_version)

        await self._provision_and_activate(instance)

    async def get_instance(self, **kwargs) -> Instances | None:
        return await Instances.get_or_none(**kwargs)

    async def update_instance(self, instance: Instances, **kwargs) -> None:
        # fetch the new version first, so a failed download leaves the instance untouched
        await self._mc_server_inst_mgr.download_version(instance.server_type, kwargs.get("server_version", instance.server_version))
        await self.create_backup(instance, "auto")

        async with in_transaction():
            instance.update_from_dict(kwargs)
            await instance.save()

            instance_name = str(instance.id)

            await self._mc_server_inst_mgr.update_instance(
                instance_name,
                server_type=instance.server_type,
                server_version=instance.server_version,
            )

        if not instance.active:
            return

        await self._provision_and_activate(instance)

    async def delete_instance(self, instance: Instances) -> None:
        server_status = self._server_service.get_server_status()

        if instance.active and server_status != "stopped":
            await self._server_service.stop_server()

        async with in_transaction():
            await InstanceBackups.filter(instance_id=instance.id).delete()
            await InstanceDatapacks.filter(instance_id=instance.id).delete()
            await InstanceMods.filter(instance_id=instance.id).delete()
            await instance.delete()

        await self._mc_server_inst_mgr.delete_instance(str(instance.id))

    async def list_instances(self) -> list[Instances]:
        return await Instances.all().order_by("-id")

    async def get_active_instance(self) -> Instances | None:
        return await Instances.get_or_none(active=True)

    async def get_properties(self) -> list[GlobalProperties]:
        return await GlobalProperties.all()

    async def get_property(self, key: str) -> GlobalProperties | None:
        return await GlobalProperties.get_or_none(key=key)

    async def set_properties(self, properties: dict) -> None:
        server_status = self._server_service.get_server_status()
        active_instance = await Instances.get_or_none(active=True)

        if server_status != "stopped":
            await self._server_service.stop_server()

        async with in_transaction():
            for key, value in properties.items():
                await GlobalProperties.update_or_create(key=key, defaults={"value": value})

            if active_instance:
                instance = str(active_instance.id)
                properties = await self.get_joined_properties(active_instance)

                await self._mc_server_inst_mgr.gen_properties(instance, properties=properties)

        if server_status != "stopped":
            await self._server_service.start_server()

    async def set_property(self, key: str, value: str) -> None:
        await GlobalProperties.update_or_create(key=key, defaults={"value": value})

    async def get_joined_properties(self, instance: Instances) -> dict:
        global_properties = {p.key: p.value for p in await GlobalProperties.all()}
        instance_properties = instance.properties or {}

        return {**global_properties, **instance_properties}

    async def list_backups(self, instance: Instances) -> list[InstanceBackups]:
        return await InstanceBackups.filter(instance_id=instance.id).order_by("-created_at")

    async def create_backup(self, instance: Instances, backup_type: str) -> InstanceBackups:
        metadata = await self._gen_backup_metadata(instance)
        server_running = instance.active and self._server_service.get_server_status() != "stopped"

        # a running server writes the world while it's copied, so saving is paused meanwhile
        async with self._server_service.saving_paused() if server_running else contextlib.nullcontext():
            backup = await InstanceBackups.create(instance_id=instance.id, type=backup_type, metadata=metadata)

            try:
                await self._mc_server_inst_mgr.create_backup(str(instance.id), str(backup.id))
            except Exception:
                await backup.delete()
                raise

        if backup_type == "auto":
            await self._prune_auto_backups(instance)

        return backup

    async def init_auto_backup_retention(self) -> None:
        if await AppConfig.exists(key=AUTO_BACKUP_RETENTION_KEY):
            return

        last_backup = await InstanceBackups.all().order_by("-id").first()
        await AppConfig.create(key=AUTO_BACKUP_RETENTION_KEY, value=str(last_backup.id if last_backup else 0))

    async def restore_backup(self, instance: Instances, backup: InstanceBackups) -> None:
        server_status = self._server_service.get_server_status()

        if instance.active and server_status != "stopped":
            await self._server_service.stop_server()

        await self._mc_server_inst_mgr.restore_backup(str(instance.id), str(backup.id))

        # rows are rebuilt from the restored files, so they keep the ids the files are named by
        async with in_transaction():
            await self._restore_from_metadata(instance, backup)

        if not instance.active:
            return

        await self._provision_and_activate(instance)

        if server_status != "stopped":
            await self._server_service.start_server()

    async def get_backup(self, instance: Instances, backup_id: int) -> InstanceBackups | None:
        return await InstanceBackups.get_or_none(instance_id=instance.id, id=backup_id)

    async def delete_backup(self, instance: Instances, backup: InstanceBackups) -> None:
        await backup.delete()
        await self._mc_server_inst_mgr.delete_backup(str(instance.id), str(backup.id))

    async def list_addons(self, instance: Instances, kind: str) -> list[InstanceMods | InstanceDatapacks]:
        return await ADDON_MODELS[kind].filter(instance_id=instance.id).order_by("-added_at")

    async def get_addon(self, instance: Instances, kind: str, addon_id: int) -> InstanceMods | InstanceDatapacks | None:
        return await ADDON_MODELS[kind].get_or_none(instance_id=instance.id, id=addon_id)

    async def add_addon(self, instance: Instances, kind: str, *, file: BinaryIO, **kwargs) -> InstanceMods | InstanceDatapacks:
        addon = await ADDON_MODELS[kind].create(instance_id=instance.id, **kwargs)

        try:
            await self._mc_server_inst_mgr.add_addon(str(instance.id), kind, str(addon.id), file=file)
        except Exception:
            await addon.delete()
            raise

        return addon

    async def update_addon(self, instance: Instances, kind: str, addon: InstanceMods | InstanceDatapacks, **kwargs) -> None:
        async with in_transaction():
            previous_state = addon.enabled

            addon.update_from_dict(kwargs)
            await addon.save()

            if "enabled" in kwargs and previous_state != addon.enabled:
                await self._mc_server_inst_mgr.toggle_addon(str(instance.id), kind, str(addon.id), enable=addon.enabled)

    async def delete_addon(self, instance: Instances, kind: str, addon: InstanceMods | InstanceDatapacks) -> None:
        async with in_transaction():
            await addon.delete()

            await self._mc_server_inst_mgr.delete_addon(str(instance.id), kind, str(addon.id))

    def get_level_types(self) -> list[str]:
        return self._mc_server_inst_mgr.get_level_types()

    def get_min_server_version(self) -> str:
        return self._mc_server_inst_mgr.get_min_server_version()

    def validate_properties(self, properties: dict) -> None:
        self._mc_server_inst_mgr.validate_properties(properties)

    def get_server_types(self) -> dict:
        return self._mc_server_inst_mgr.get_server_types()

    def get_server_capabilities(self, server_type: str) -> list[str]:
        return self._mc_server_inst_mgr.get_server_capabilities(server_type)

    async def _provision_and_activate(self, instance: Instances) -> None:
        server_status = self._server_service.get_server_status()

        if server_status != "stopped":
            await self._server_service.stop_server()

        try:
            async with in_transaction():
                await Instances.filter(active=True).exclude(id=instance.id).update(active=False)

                instance.active = True
                await instance.save()

                instance_name = str(instance.id)
                properties = await self.get_joined_properties(instance)

                await self._mc_server_inst_mgr.gen_properties(instance_name, properties=properties)
                await self._mc_server_inst_mgr.activate_instance(instance_name)
        finally:
            # on failure 'current' still points at the previous instance
            if server_status != "stopped":
                await self._server_service.start_server()

    async def _prune_auto_backups(self, instance: Instances) -> None:
        retention = await AppConfig.get_or_none(key=AUTO_BACKUP_RETENTION_KEY)

        if not retention:
            return

        backups = await InstanceBackups.filter(instance_id=instance.id, type="auto", id__gt=int(retention.value)).order_by("-id")

        for backup in backups[AUTO_BACKUPS_KEPT:]:
            try:
                await self.delete_backup(instance, backup)
            except Exception as e:
                logger.warning(f"Failed to remove old automatic backup {backup.id} of instance {instance.id} ({e})")

    async def _gen_backup_metadata(self, instance: Instances) -> dict:
        metadata = {}
        datapacks_fields = ["id", "name", "added_at"]
        mods_fields = ["id", "name", "added_at"]

        metadata["instance"] = {"server_version": instance.server_version, "server_type": instance.server_type}
        metadata["datapacks"] = [{field: str(getattr(dp, field)) for field in datapacks_fields} for dp in await InstanceDatapacks.filter(instance_id=instance.id)]
        metadata["mods"] = [{field: str(getattr(mod, field)) for field in mods_fields} for mod in await InstanceMods.filter(instance_id=instance.id)]

        return metadata

    async def _restore_from_metadata(self, instance: Instances, backup: InstanceBackups) -> None:
        metadata = backup.metadata

        if not metadata:
            return

        if metadata.get("instance") is not None:
            instance.update_from_dict(metadata["instance"])
            await instance.save()

        for kind, model in ADDON_MODELS.items():
            entries = metadata.get(kind) or []
            # backups made before ids were stored list addons in id order
            by_id = {int(e["id"]): e for e in entries if "id" in e}
            legacy = [e for e in entries if "id" not in e]

            await model.filter(instance_id=instance.id).delete()

            for index, (addon_id, enabled) in enumerate(self._mc_server_inst_mgr.list_addons(str(instance.id), kind)):
                entry = by_id.get(addon_id) or (legacy[index] if index < len(legacy) else {})

                await model.create(id=addon_id, instance_id=instance.id, name=entry.get("name", str(addon_id)), enabled=enabled)