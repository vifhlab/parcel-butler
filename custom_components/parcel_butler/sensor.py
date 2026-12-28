"""Sensors: how many parcels, where they are, and the state of the mailboxes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DELIVERED, DOMAIN, OUT_FOR_DELIVERY, PROBLEMS, READY
from .entity import ParcelEntity
from .manager import Mailbox, Manager, ParcelButlerEntry
from .parcels import Parcel

SHOWN_EVENTS = 8


def day_of(value: str | None) -> date | None:
    """The local day of a date or datetime."""
    if not value:
        return None
    if len(value) > 10 and (moment := dt_util.parse_datetime(value)):
        return dt_util.as_local(moment).date() if moment.tzinfo else moment.date()
    return dt_util.parse_date(value[:10])


def _today(parcel: Parcel) -> bool:
    return not parcel.final and parcel.stage != READY and (
        parcel.stage == OUT_FOR_DELIVERY or day_of(parcel.expected) == dt_util.now().date()
    )


COUNTS: dict[str, Callable[[Parcel], bool]] = {
    "in_progress": lambda p: not p.final,
    "today": _today,
    "to_collect": lambda p: p.stage == READY,
    "to_complete": lambda p: bool(p.needs) and not p.final,
    "problems": lambda p: p.stage in PROBLEMS,
    "delivered": lambda p: p.stage == DELIVERED,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([*(CountSensor(manager, key) for key in COUNTS), NextDeliverySensor(manager)])
    for key, box in manager.mailboxes.items():
        async_add_entities([MailboxSensor(manager, box)], config_subentry_id=key)


class CountSensor(ParcelEntity, SensorEntity):
    """A number of parcels. The list is in the `parcels` attribute, which history does not record."""

    _unrecorded_attributes = frozenset({"parcels"})
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: Manager, key: str) -> None:
        super().__init__(manager, key)
        self._wanted = COUNTS[key]

    def _parcels(self) -> list[Parcel]:
        return [p for p in self.manager.parcels.values() if self._wanted(p)]

    @property
    def native_value(self) -> int:
        return len(self._parcels())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcels = sorted(self._parcels(), key=lambda p: (p.expected or "9999", p.added))
        return {"parcels": [{**self.manager.summary(p), "events": p.events[:SHOWN_EVENTS]} for p in parcels]}


class NextDeliverySensor(ParcelEntity, SensorEntity):
    """The next day a parcel is expected."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "next_delivery")

    @property
    def native_value(self) -> date | None:
        today = dt_util.now().date()
        days = [day_of(p.expected) for p in self.manager.parcels.values() if not p.final and p.stage != READY]
        return min((d for d in days if d and d >= today), default=None)


class MailboxSensor(ParcelEntity, SensorEntity):
    """When the mailbox was last read."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, "mailbox")
        self._box = box
        self._attr_unique_id = f"{box.subentry.subentry_id}_mailbox"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, box.subentry.subentry_id)}, name=box.subentry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> datetime | None:
        return self._box.last_scan

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"error": self._box.error or None, "mails_found": self._box.found}
