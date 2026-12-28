"""Common base of the entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .manager import Manager


class ParcelEntity(Entity):
    """An entity that follows the parcel list."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: Manager, key: str) -> None:
        self.manager = manager
        self._attr_translation_key = key
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)}, name="Parcel Butler", entry_type=DeviceEntryType.SERVICE
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.manager.async_listen(self.async_write_ha_state))
