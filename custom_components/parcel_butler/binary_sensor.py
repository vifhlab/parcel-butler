"""Is there a parcel that...: on and off, the simplest thing to start an automation or to put in its conditions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import OUT_FOR_DELIVERY, PROBLEMS, READY
from .entity import MailboxEntity, ParcelEntity
from .manager import Manager, ParcelButlerEntry
from .parcels import Parcel
from .sources import Mailbox


def _out(manager: Manager, parcel: Parcel) -> bool:
    """With the driver. Without any news since another day, it no longer is."""
    day = manager.expected_day(parcel)
    return parcel.stage == OUT_FOR_DELIVERY and day is not None and day >= dt_util.now().date()


KINDS: dict[str, Callable[[Manager, Parcel], bool]] = {
    "parcel_out_for_delivery": _out,
    "parcel_to_collect": lambda _, p: p.stage == READY,
    "parcel_action_needed": lambda _, p: not p.final and bool(p.facts.get("action")),
    "parcel_problem": lambda _, p: p.stage in PROBLEMS,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities(ParcelBinarySensor(manager, key) for key in KINDS)
    for key, box in manager.mailboxes.items():
        async_add_entities([RereadingSensor(manager, box)], config_subentry_id=key)


class ParcelBinarySensor(ParcelEntity, BinarySensorEntity):
    """On while at least one parcel is in this case."""

    # Never in the history, where turning on the gift mode could not hide it.
    _unrecorded_attributes = frozenset({"names"})

    def __init__(self, manager: Manager, key: str) -> None:
        super().__init__(manager, key)
        self._wanted = KINDS[key]
        if key == "parcel_problem":
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM

    def _parcels(self) -> list[Parcel]:
        return [p for p in self.manager.shown if self._wanted(self.manager, p)]

    @property
    def is_on(self) -> bool:
        return bool(self._parcels())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcels = self._parcels()
        return {"count": len(parcels), "names": self._names(parcels)}


class RereadingSensor(MailboxEntity, BinarySensorEntity):
    """On from "Read mails again" until it is over, which takes minutes."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, box, "rereading")

    @property
    def is_on(self) -> bool:
        return self._box.rereading
