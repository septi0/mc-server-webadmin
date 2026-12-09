import httpx
import os
import logging
import asyncio
import contextlib
from glob import glob
from .error import McServerCatalogError
from .abstract import McServerSpecializedCatalog
from .download import download_file

__all__ = ["ForgeServerCatalog"]

logger = logging.getLogger(__name__)


class ForgeServerCatalog(McServerSpecializedCatalog):
    capabilities: list[str] = ["datapacks", "mods"]
    link_paths: list[str] = ["libraries"]

    def __init__(self, version_dir: str, server_version: str, *, java_bin: str = "java") -> None:
        self._version_dir: str = version_dir
        self._server_version: str = server_version
        self._java_bin: str = java_bin

        self._versions_index_url = "https://files.minecraftforge.net/net/minecraftforge/forge/maven-metadata.json"
        self._version_download_url = "https://files.minecraftforge.net/maven/net/minecraftforge/forge/{version}/forge-{version}-installer.jar"

    async def download(self) -> None:
        url = await self._get_installer_download_url()
        installer_path = os.path.join(self._version_dir, "forge-installer.jar")

        if not os.path.exists(self._version_dir):
            os.makedirs(self._version_dir)

        await download_file(url, installer_path, sha1=await self._get_installer_sha1(url))

        try:
            await self._run_installer(installer_path)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.remove(installer_path)

    async def get_jvm_args(self) -> list[str]:
        # search for a forge-<version>*.jar file
        jar_path = None
        for f in os.listdir(self._version_dir):
            if f.startswith(f"forge-{self._server_version}") and f.endswith(".jar"):
                jar_path = os.path.join(self._version_dir, f)
                break

        if jar_path:
            return [f"-jar {jar_path}"]

        # fallback to unix_args.txt if exists
        glob_path = os.path.join(self._version_dir, "libraries", "net", "minecraftforge", "forge", f"{self._server_version}-*", "unix_args.txt")
        match = await asyncio.to_thread(glob, glob_path)

        if match:
            return [f"@{match[0]}"]

        raise McServerCatalogError("Could not find the Forge server jar after installation")

    async def is_installed(self) -> bool:
        try:
            await self.get_jvm_args()
        except (McServerCatalogError, FileNotFoundError):
            return False

        return True

    async def _get_installer_download_url(self) -> str:
        logger.info(f"Fetching Forge versions index from {self._versions_index_url}")

        async with httpx.AsyncClient(follow_redirects=True) as client:
            response = await client.get(self._versions_index_url)
            response.raise_for_status()
            versions = response.json()

        if not self._server_version in versions:
            raise McServerCatalogError(f"Forge version {self._server_version} not found")

        version_name = versions[self._server_version][-1]
        return self._version_download_url.format(version=version_name)

    async def _get_installer_sha1(self, url: str) -> str | None:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            response = await client.get(f"{url}.sha1")

        if response.status_code != 200:
            logger.warning(f"No checksum published for {url}, the installer can't be verified")
            return None

        return response.text.strip()[:40]

    async def _run_installer(self, installer_path: str) -> None:
        logger.info(f"Running Forge installer")

        process = await asyncio.create_subprocess_exec(
            self._java_bin,
            "-jar",
            installer_path,
            "--installServer",
            self._version_dir,
            cwd=self._version_dir,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )

        output, _ = await process.communicate()

        if process.returncode != 0:
            last_lines = "\n".join(output.decode("utf-8", errors="replace").strip().splitlines()[-10:])
            raise McServerCatalogError(f"Forge installer failed (code {process.returncode}):\n{last_lines}")

        logger.info(f"Forge installer completed successfully")
