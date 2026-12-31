"""The photos of the deliveries: kept here for as long as their parcel is listed, and shown to signed-in users only."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from http import HTTPStatus
import logging
from pathlib import Path
import shutil

import aiohttp
from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.storage import STORAGE_DIR

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = aiohttp.ClientTimeout(total=30)


def image_type(content: bytes) -> str:
    """What it is, from its first bytes. Empty: nothing that we show."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return "image/webp" if content[:4] == b"RIFF" and content[8:12] == b"WEBP" else ""


async def async_download(session: aiohttp.ClientSession, url: str, *, only_there: bool = False) -> bytes | None:
    """The photo at this address, which is signed: no cookie goes with it. A failure only means no photo.

    `only_there`: do not follow it to another address, for one that comes from a mail.
    """
    try:
        async with session.get(url, timeout=TIMEOUT, allow_redirects=not only_there) as response:
            if response.status != HTTPStatus.OK or int(response.headers.get("Content-Length") or 0) > MAX_BYTES:
                return None
            content = b""
            async for part in response.content.iter_chunked(64 * 1024):
                content += part
                if len(content) > MAX_BYTES:
                    return None  # its length was not given
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.info("The photo of a delivery could not be read: %s", type(err).__name__)
        return None
    return content if image_type(content) else None


class Photos:
    """One file per parcel, named by its identifier here."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._folder = Path(hass.config.path(STORAGE_DIR, f"{DOMAIN}.{entry_id}.photos"))
        self._kept: set[str] | None = None

    async def async_save(self, parcel: str, content: bytes) -> None:
        def save() -> None:
            self._folder.mkdir(parents=True, exist_ok=True)
            (self._folder / parcel).write_bytes(content)

        await asyncio.to_thread(save)
        if self._kept is not None:
            self._kept.add(parcel)

    async def async_move(self, parcel: str, other: str) -> None:
        """Two parcels were the same one: the photo of the first becomes that of `other`."""
        if self._kept is not None:
            # At once, or `async_tidy` could delete it in between.
            self._kept.discard(parcel)
            self._kept.add(other)

        def move() -> None:
            try:
                (self._folder / parcel).replace(self._folder / other)
            except OSError as err:
                _LOGGER.info("The photo of a delivery was lost: %s", type(err).__name__)

        await asyncio.to_thread(move)

    async def async_read(self, parcel: str) -> bytes | None:
        try:
            return await asyncio.to_thread((self._folder / parcel).read_bytes)
        except OSError:
            return None

    async def async_tidy(self, wanted: Iterable[str]) -> None:
        """Delete the photos of the parcels that are no longer listed."""
        if self._kept is None:
            self._kept = await asyncio.to_thread(self._list)
        for parcel in self._kept - set(wanted):
            await asyncio.to_thread((self._folder / parcel).unlink, True)
            self._kept.discard(parcel)

    def _list(self) -> set[str]:
        return {path.name for path in self._folder.iterdir()} if self._folder.is_dir() else set()

    async def async_remove(self) -> None:
        await asyncio.to_thread(shutil.rmtree, self._folder, True)


class PhotoView(HomeAssistantView):
    """The photo of one parcel, for the card."""

    url = f"/api/{DOMAIN}/photo/{{parcel}}"
    name = f"api:{DOMAIN}:photo"

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(self, request: web.Request, parcel: str) -> web.Response:
        for entry in self._hass.config_entries.async_loaded_entries(DOMAIN):
            try:
                found = entry.runtime_data.get(parcel)
            except ServiceValidationError:
                continue
            if photo := await entry.runtime_data.async_photo(found):
                return web.Response(body=photo, content_type=image_type(photo), headers={"Cache-Control": "private, no-store"})
        return web.Response(status=HTTPStatus.NOT_FOUND)
