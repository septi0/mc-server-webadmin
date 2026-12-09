import logging
import os
import re
import asyncio
import shutil
from typing import BinaryIO


__all__ = [
    "McServerAddonError",
    "McServerAddon",
]

logger = logging.getLogger(__name__)


class McServerAddonError(Exception):
    pass


class McServerAddon:
    """Low level manager for files added to a server (mods, datapacks), disabled by a .disabled suffix"""

    def __init__(self, addons_dir: str, extension: str) -> None:
        self._addons_dir: str = addons_dir
        self._extension: str = extension

    async def add(self, name: str, *, file: BinaryIO) -> None:
        """Add an addon from an uploaded file"""
        if not os.path.exists(self._addons_dir):
            logger.info(f"Creating directory {self._addons_dir}")
            os.makedirs(self._addons_dir)

        await asyncio.to_thread(self._copy, file, self._path(name))

        logger.info(f"Addon {name} added to {self._addons_dir}")

    async def enable(self, name: str) -> None:
        """Enable an addon by name"""
        if not os.path.exists(self._path(name, disabled=True)):
            raise McServerAddonError(f"Addon {name} is not disabled")

        await asyncio.to_thread(os.rename, self._path(name, disabled=True), self._path(name))

        logger.info(f"Addon {name} enabled")

    async def disable(self, name: str) -> None:
        """Disable an addon by name"""
        if not os.path.exists(self._path(name)):
            raise McServerAddonError(f"Addon {name} is not enabled")

        await asyncio.to_thread(os.rename, self._path(name), self._path(name, disabled=True))

        logger.info(f"Addon {name} disabled")

    async def delete(self, name: str) -> None:
        """Delete an addon by name"""
        # a disabled addon is stored with the .disabled suffix
        path = next((p for p in (self._path(name), self._path(name, disabled=True)) if os.path.exists(p)), None)

        if not path:
            raise McServerAddonError(f"Addon {name} does not exist")

        await asyncio.to_thread(os.remove, path)

        logger.info(f"Addon {name} removed")

    def list(self) -> list[tuple[int, bool]]:
        """Ids and enabled state of the addons on disk, read from their file names (<id><ext>[.disabled])"""
        if not os.path.isdir(self._addons_dir):
            return []

        pattern = re.compile(rf"^(\d+){re.escape(self._extension)}(\.disabled)?$")
        addons = []

        for filename in os.listdir(self._addons_dir):
            if match := pattern.match(filename):
                addons.append((int(match.group(1)), not match.group(2)))

        return sorted(addons)

    def _path(self, name: str, *, disabled: bool = False) -> str:
        return os.path.join(self._addons_dir, f"{name}{self._extension}" + (".disabled" if disabled else ""))

    @staticmethod
    def _copy(src: BinaryIO, dst: str) -> None:
        with open(dst, "wb") as f:
            shutil.copyfileobj(src, f)
