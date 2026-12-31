"""Parcel Butler: all your parcels in Home Assistant, tracked from home."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import ACCOUNTS, CONF_ENGINE_APP, CONF_TOKEN, DOMAIN, PANEL_URL
from .ignored import IgnoredMailsView, ignored_mails
from .late import async_engine_app
from .manager import Manager, ParcelButlerEntry
from .photos import Photos, PhotoView
from .services import async_setup_services
from .sources import async_sign_out

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.CALENDAR, Platform.EVENT, Platform.IMAGE, Platform.SENSOR]
CARD = "parcel-butler-card.js"
# The name of the page in the sidebar. Home Assistant has no translations for it.
PANEL_TITLES = {
    "de": "Meine Pakete",
    "en": "My parcels",
    "es": "Mis paquetes",
    "fr": "Mes colis",
    "it": "I miei pacchi",
}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions and card, once and for all."""
    async_setup_services(hass)
    folder = Path(__file__).parent
    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths([StaticPathConfig(f"/{DOMAIN}/{CARD}", str(folder / "www" / CARD), True)])
    hass.http.register_view(PhotoView(hass))
    hass.http.register_view(IgnoredMailsView())
    add_extra_js_url(hass, _card_url(version))
    return True


def _card_url(version: object) -> str:
    return f"/{DOMAIN}/{CARD}?v={version}"


def _settings(entry: ParcelButlerEntry) -> dict[str, Any]:
    """What requires a reload when it changes: not the tokens that are renewed."""
    boxes = {
        key: {k: v for k, v in sub.data.items() if k != CONF_TOKEN} | {"_signed_in": sub.data.get("signed_in")}
        for key, sub in entry.subentries.items()
    }
    return {"data": dict(entry.data), "options": dict(entry.options), "boxes": boxes}


async def async_setup_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    version = str((await async_get_integration(hass, DOMAIN)).version)
    manager = entry.runtime_data = Manager(hass, entry, version)
    await manager.async_load()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    before = _settings(entry)

    async def updated(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
        if _settings(entry) != before:
            # An account that was removed, or signed in again: our former access to it is of no use.
            for key, account in manager.accounts.items():
                sub = entry.subentries.get(key)
                if not sub or sub.data.get("signed_in") != account.data.get("signed_in"):
                    hass.async_create_background_task(
                        async_sign_out(hass, account.data, account.client), f"{DOMAIN}_sign_out"
                    )
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(updated))
    # A page of its own, so that the parcels show without adding the card to a dashboard.
    await async_register_panel(
        hass, PANEL_URL, "parcel-butler-panel", sidebar_icon="mdi:package-variant-closed",
        sidebar_title=PANEL_TITLES.get(hass.config.language[:2], PANEL_TITLES["en"]), module_url=_card_url(version),
    )
    entry.async_on_unload(lambda: async_remove_panel(hass, PANEL_URL))
    manager.async_start()
    if entry.data.get(CONF_ENGINE_APP):
        manager.watch = (await async_engine_app(hass)).Watch(hass, entry)
        entry.async_on_unload(async_track_time_interval(hass, manager.watch.async_check, timedelta(minutes=1)))
        entry.async_create_background_task(hass, manager.watch.async_check(), f"{DOMAIN}_apps")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> bool:
    await entry.runtime_data.async_settle()
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ParcelButlerEntry) -> None:
    """Delete the parcel list, that of the ignored mails and the repair issues. The apps are the user's: they stay."""
    await ignored_mails(hass).async_clear()  # first: it must not stay if something fails
    for sub in entry.subentries.values():
        if sub.subentry_type in ACCOUNTS:
            await async_sign_out(hass, sub.data)
    await Photos(hass, entry.entry_id).async_remove()
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    for domain, issue in list(ir.async_get(hass).issues):
        if domain == DOMAIN:
            ir.async_delete_issue(hass, DOMAIN, issue)
