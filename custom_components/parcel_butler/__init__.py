"""Parcel Butler: all your parcels in Home Assistant, tracked from home."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import CONF_TOKEN, DOMAIN
from .manager import Manager, ParcelButlerEntry
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.CALENDAR, Platform.EVENT, Platform.SENSOR]
CARD = "parcel-butler-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions and card, once and for all."""
    async_setup_services(hass)
    folder = Path(__file__).parent
    version = json.loads(await hass.async_add_executor_job((folder / "manifest.json").read_text))["version"]
    url = f"/{DOMAIN}/{CARD}"
    await hass.http.async_register_static_paths([StaticPathConfig(url, str(folder / "www" / CARD), True)])
    add_extra_js_url(hass, f"{url}?v={version}")
    return True


def _settings(entry: ParcelButlerEntry) -> dict[str, Any]:
    """What requires a reload when it changes: everything but the tokens Microsoft renews."""
    boxes = {
        key: {k: v for k, v in sub.data.items() if k != CONF_TOKEN} | {"_signed_in": sub.data.get("signed_in")}
        for key, sub in entry.subentries.items()
    }
    return {"data": dict(entry.data), "options": dict(entry.options), "boxes": boxes}


async def async_setup_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    manager = entry.runtime_data = Manager(hass, entry)
    await manager.async_load()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    before = _settings(entry)

    async def updated(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
        if _settings(entry) != before:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(updated))
    manager.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
    """Delete the parcel list and the repair issues."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    for domain, issue in list(ir.async_get(hass).issues):
        if domain == DOMAIN:
            ir.async_delete_issue(hass, DOMAIN, issue)
