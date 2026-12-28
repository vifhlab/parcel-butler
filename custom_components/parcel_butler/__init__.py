"""Parcel Butler: all your parcels in Home Assistant, tracked from home."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CONF_BROWSER, CONF_ENGINE_APP, CONF_ENGINE_WATCHDOG, CONF_POSTAL_UNION, CONF_TOKEN, DOMAIN
from .manager import Manager, ParcelButlerEntry
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.CALENDAR, Platform.EVENT, Platform.SENSOR]
CARD = "parcel-butler-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions and card, once and for all."""
    async_setup_services(hass)
    folder = Path(__file__).parent
    version = (await async_get_integration(hass, DOMAIN)).version
    url = f"/{DOMAIN}/{CARD}"
    await hass.http.async_register_static_paths([StaticPathConfig(url, str(folder / "www" / CARD), True)])
    add_extra_js_url(hass, f"{url}?v={version}")
    return True


def _settings(entry: ParcelButlerEntry) -> dict[str, Any]:
    """What requires a reload when it changes: not the tokens Microsoft renews, nor the note about the watchdog."""
    boxes = {
        key: {k: v for k, v in sub.data.items() if k != CONF_TOKEN} | {"_signed_in": sub.data.get("signed_in")}
        for key, sub in entry.subentries.items()
    }
    data = {k: v for k, v in entry.data.items() if k != CONF_ENGINE_WATCHDOG}
    return {"data": data, "options": dict(entry.options), "boxes": boxes}


async def async_setup_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    version = str((await async_get_integration(hass, DOMAIN)).version)
    manager = entry.runtime_data = Manager(hass, entry, version)
    await manager.async_load()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    before = _settings(entry)

    async def updated(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
        if _settings(entry) != before:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(updated))
    manager.async_start()
    if entry.data.get(CONF_ENGINE_APP):
        entry.async_create_background_task(hass, _async_ensure_engine(hass, entry), "parcel_butler_engine")
    return True


async def _async_ensure_engine(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
    """The engine is required: put it back if it was stopped or removed, and up to date."""
    from homeassistant.components.hassio import AddonError  # noqa: PLC0415

    from .engine_app import async_ensure  # noqa: PLC0415

    try:
        await async_ensure(
            hass, entry.options.get(CONF_POSTAL_UNION, True), watchdog=not entry.data.get(CONF_ENGINE_WATCHDOG),
            browser=entry.options.get(CONF_BROWSER, False),
        )
    except AddonError as err:
        _LOGGER.error("%s", err)
        return
    if not entry.data.get(CONF_ENGINE_WATCHDOG):
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_ENGINE_WATCHDOG: True})
    # The engine may have changed, or have its browser now: ask again for what failed, without waiting.
    await entry.runtime_data.async_retry()


async def async_unload_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
    """Delete the parcel list, the repair issues and the engine that was installed for us."""
    if entry.data.get(CONF_ENGINE_APP):
        from .engine_app import async_remove  # noqa: PLC0415

        await async_remove(hass)
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    for domain, issue in list(ir.async_get(hass).issues):
        if domain == DOMAIN:
            ir.async_delete_issue(hass, DOMAIN, issue)
