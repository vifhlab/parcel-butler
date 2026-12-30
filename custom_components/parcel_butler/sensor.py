"""Sensors: how many parcels, where they are, and the state of the mailboxes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DELIVERED, OUT_FOR_DELIVERY, PROBLEMS, READY
from .entity import MailboxEntity, ParcelEntity, ShopEntity
from .manager import Mailbox, Manager, ParcelButlerEntry, ShopAccount, _parse
from .parcels import Parcel

SHOWN_EVENTS = 8


def _today(manager: Manager, parcel: Parcel) -> bool:
    return not parcel.final and parcel.stage != READY and manager.expected_day(parcel) == dt_util.now().date()


def _order(manager: Manager, parcel: Parcel) -> tuple[int, float, str]:
    """The order of the lists: what waits for the user first, then what comes soonest, then what is over, latest first."""
    if parcel.final:
        over = _parse(parcel.delivered or parcel.updated)
        return 3, -over.timestamp() if over else 0, parcel.added
    day = manager.expected_day(parcel)
    return {READY: 0, OUT_FOR_DELIVERY: 1}.get(parcel.stage, 2), (day or date.max).toordinal(), parcel.added


COUNTS: dict[str, Callable[[Manager, Parcel], bool]] = {
    "in_progress": lambda _, p: not p.final,
    "today": _today,
    "to_collect": lambda _, p: p.stage == READY,
    "to_complete": lambda _, p: bool(p.needs) and not p.final,
    "problems": lambda _, p: p.stage in PROBLEMS,
    "delivered": lambda _, p: p.stage == DELIVERED,
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([*(CountSensor(manager, key) for key in COUNTS), NextDeliverySensor(manager)])
    for key, box in manager.mailboxes.items():
        async_add_entities([MailboxSensor(manager, box)], config_subentry_id=key)
    for key, account in manager.accounts.items():
        async_add_entities([ShopSensor(manager, account)], config_subentry_id=key)


class CountSensor(ParcelEntity, SensorEntity):
    """A number of parcels. The list is in the `parcels` attribute, which history does not record."""

    _unrecorded_attributes = frozenset({"parcels"})
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: Manager, key: str) -> None:
        super().__init__(manager, key)
        self._wanted = COUNTS[key]

    def _parcels(self) -> list[Parcel]:
        return [p for p in self.manager.shown if self._wanted(self.manager, p)]

    @property
    def native_value(self) -> int:
        return len(self._parcels())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcels = sorted(self._parcels(), key=lambda p: _order(self.manager, p))
        return {"parcels": [{**self.manager.summary(p), "events": self.manager.history(p)[0][:SHOWN_EVENTS]} for p in parcels]}


class NextDeliverySensor(ParcelEntity, SensorEntity):
    """The next day a parcel is expected."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "next_delivery")

    @property
    def native_value(self) -> date | None:
        today = dt_util.now().date()
        days = [self.manager.expected_day(p) for p in self.manager.shown if not p.final and p.stage != READY]
        return min((d for d in days if d and d >= today), default=None)


class MailboxSensor(MailboxEntity, SensorEntity):
    """When the mailbox was last read."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, box, "mailbox")

    @property
    def native_value(self) -> datetime | None:
        return self._box.last_scan

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"error": self._box.error or None, "mails_found": self._box.found}


class ShopSensor(ShopEntity, SensorEntity):
    """When the account at a shop was last read."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: Manager, account: ShopAccount) -> None:
        super().__init__(manager, account, "shop")

    @property
    def native_value(self) -> datetime | None:
        return self._account.last_scan

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"error": self._account.error or None, "parcels_found": self._account.found}
