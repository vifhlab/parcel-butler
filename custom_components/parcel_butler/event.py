"""An event at every change, for automations."""

from __future__ import annotations

from dataclasses import replace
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
    """The gift mode can be turned on and off at any time: the last event is kept whole, and only shown without the rest."""

    _attr_event_types = EVENT_TYPES
    # Never in the history, where turning on the gift mode could not hide it.
    _unrecorded_attributes = frozenset({
        "title", "name", "display_name", "shop", "order", "contents", "url", "carrier", "carrier_name", "status",
        "place", "pickup_point", "note", "charges", "mailbox", "delivery_carrier", "delivery_carrier_name",
    })
    _whole: dict[str, Any] | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, f"{self.manager.signal}_event", self._handle)
        )

    @property
    def extra_restore_state_data(self) -> Any:
        return replace(super().extra_restore_state_data, last_event_attributes=self._whole)

    async def async_get_last_event_data(self) -> Any:
        """Changing the settings loads everything again: this is where the last event follows them."""
        last = await super().async_get_last_event_data()
        if last and last.last_event_attributes:
            kept = last.last_event_attributes
            self._whole = {**kept, "mailbox": self.manager.mailbox_label(kept.get("mailbox") or "")}
            last.last_event_attributes = self.manager.veiled(self._whole)
        return last

    @callback
    def _handle(self, kind: str, data: dict[str, Any]) -> None:
        self._whole = {k: v for k, v in data.items() if k != "choices"}
        self._trigger_event(kind, self.manager.veiled(self._whole))
        self.async_write_ha_state()
