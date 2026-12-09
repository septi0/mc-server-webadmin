import hashlib
import logging
import aiofiles
import httpx
from .error import McServerCatalogError

__all__ = ["download_file"]

logger = logging.getLogger(__name__)


async def download_file(url: str, dest: str, *, sha1: str | None = None, size: int | None = None) -> None:
    """Stream url into dest, checking its size and sha1 when they are known"""
    logger.info(f"Downloading {url}")

    digest = hashlib.sha1()
    written = 0

    async with httpx.AsyncClient(follow_redirects=True) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()

            async with aiofiles.open(dest, "wb") as f:
                async for chunk in response.aiter_bytes():
                    digest.update(chunk)
                    written += len(chunk)
                    await f.write(chunk)

    if size is not None and written != size:
        raise McServerCatalogError(f"Download of {url} is incomplete ({written} of {size} bytes)")

    if sha1 and digest.hexdigest() != sha1.lower():
        raise McServerCatalogError(f"Download of {url} doesn't match its checksum")
