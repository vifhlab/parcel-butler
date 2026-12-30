"""An event at every change, for automations."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_TYPES
from .entity import ParcelEntity
from .manager import ParcelButlerEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([ParcelEvent(entry.runtime_data, "parcel")])


class ParcelEvent(ParcelEntity, EventEntity):
    _attr_event_types = EVENT_TYPES

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"{self.manager.signal}_event", self._handle)
        )

    async def async_get_last_event_data(self) -> Any:
        """The last event outlives a restart: the gift mode may have been turned on since."""
        last = await super().async_get_last_event_data()
        if last and last.last_event_attributes:
            last.last_event_attributes = self.manager.veiled(last.last_event_attributes)
        return last

    @callback
    def _handle(self, kind: str, data: dict[str, Any]) -> None:
        self._trigger_event(kind, {k: v for k, v in data.items() if k not in ("type", "choices")})
        self.async_write_ha_state()
