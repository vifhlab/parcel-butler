"""Common base of the entities."""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import BROWSER_VERSION, CONF_BROWSER, CONF_ENGINE_APP, CONF_PROVIDER, CONF_SHOP, DOMAIN, ENGINE_VERSION, MANUFACTURER, PANEL_URL
from .mail.providers import PROVIDERS
from .manager import Mailbox, Manager, ShopAccount
from .parcels import Parcel
from .shops import NAMES


def _model(manager: Manager) -> str:
    """What answers for the carriers. These are names, the same in every language."""
    name = "universal-parcel-scraper"
    if not manager.entry.data.get(CONF_ENGINE_APP):
        return name  # run by the user, who chooses its version
    engine = f"{name} {ENGINE_VERSION}"
    return f"{engine} + TRAWL {BROWSER_VERSION}" if manager.entry.options.get(CONF_BROWSER) else engine


class ParcelEntity(Entity):
    """An entity that follows the parcel list."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: Manager, key: str) -> None:
        self.manager = manager
        self._attr_translation_key = key
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)}, name="Parcel Butler", entry_type=DeviceEntryType.SERVICE,
            manufacturer=MANUFACTURER, model=_model(manager), sw_version=manager.version,
            configuration_url=f"homeassistant://{PANEL_URL}",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.manager.async_listen(self.async_write_ha_state))

    def _names(self, parcels: Iterable[Parcel]) -> list[str]:
        """The names to show or to say, with nothing to work out in a template."""
        return [self.manager.summary(p)["display_name"] for p in parcels]


class MailboxEntity(ParcelEntity):
    """An entity of one mailbox."""

    def __init__(self, manager: Manager, box: Mailbox, key: str) -> None:
        super().__init__(manager, key)
        self._box = box
        self._attr_unique_id = f"{box.subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, box.subentry.subentry_id)}, name=box.subentry.title,
            entry_type=DeviceEntryType.SERVICE, manufacturer=MANUFACTURER,
            model=PROVIDERS[box.subentry.data[CONF_PROVIDER]].name, sw_version=manager.version,
        )


class ShopEntity(ParcelEntity):
    """An entity of one account at a shop."""

    def __init__(self, manager: Manager, account: ShopAccount, key: str) -> None:
        super().__init__(manager, key)
        self._account = account
        self._attr_unique_id = f"{account.subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, account.subentry.subentry_id)}, name=account.subentry.title,
            entry_type=DeviceEntryType.SERVICE, manufacturer=MANUFACTURER,
            model=NAMES[account.subentry.data[CONF_SHOP]], sw_version=manager.version,
        )


class NotificationEntity(ParcelEntity):
    """An entity of one notification."""

    def __init__(self, manager: Manager, subentry: ConfigSubentry, key: str) -> None:
        super().__init__(manager, key)
        self._subentry = subentry
        self._attr_unique_id = f"{subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)}, name=subentry.title,
            entry_type=DeviceEntryType.SERVICE, manufacturer=MANUFACTURER, sw_version=manager.version,
        )
