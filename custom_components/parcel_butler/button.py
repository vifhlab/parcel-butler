"""The button that refreshes everything now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import ParcelEntity
from .manager import ParcelButlerEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([RefreshButton(entry.runtime_data, "refresh")])


class RefreshButton(ParcelEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self.manager.async_refresh()
