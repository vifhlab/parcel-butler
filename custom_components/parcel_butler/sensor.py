"""Sensors: how many parcels, where they are, and the state of the mailboxes."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import APP_PAGES, CONF_SHOP, DELIVERED, OUT_FOR_DELIVERY, PROBLEMS, READY
from .entity import MailboxEntity, ParcelEntity, ShopEntity
from .manager import Manager, ParcelButlerEntry
from .parcels import Parcel
from .shops import AMAZON
from .sources import Mailbox, ShopAccount
from .times import day_of, parse

SHOWN_EVENTS = 8


def _soonest(manager: Manager) -> tuple[date | None, list[Parcel]]:
    """The next day with a delivery, and its parcels."""
    today = dt_util.now().date()
    days = {p.id: day for p in manager.shown if not p.final and p.stage != READY and (day := manager.expected_day(p)) and day >= today}
    first = min(days.values(), default=None)
    return first, [p for p in manager.shown if first and days.get(p.id) == first]


def _today(manager: Manager, parcel: Parcel) -> bool:
    return not parcel.final and parcel.stage != READY and manager.expected_day(parcel) == dt_util.now().date()


def _moment(value: str | None) -> datetime | None:
    """A time that a source gave. A day alone, or midnight, only says that the hour is not known."""
    return None if not value or value[11:16] in ("", "00:00") else parse(value)


def _order(manager: Manager, parcel: Parcel) -> tuple[int, float, str]:
    """The order of the lists: what waits for the user first, then what comes soonest, then what is over, latest first."""
    if parcel.final:
        over = parse(parcel.delivered or parcel.updated)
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
    async_add_entities([*(CountSensor(manager, key) for key in COUNTS), NextDeliverySensor(manager), NextWindowSensor(manager), DaysToCollectSensor(manager)])
    # Only Amazon tells it: no empty entity for the others.
    if any(account.subentry.data[CONF_SHOP] == AMAZON for account in manager.accounts.values()):
        async_add_entities([StopsSensor(manager)])
    for key, box in manager.mailboxes.items():
        async_add_entities([MailboxSensor(manager, box)], config_subentry_id=key)
    for key, account in manager.accounts.items():
        async_add_entities([ShopSensor(manager, account)], config_subentry_id=key)


class CountSensor(ParcelEntity, SensorEntity):
    """A number of parcels. The lists are in attributes, which history does not record."""

    _unrecorded_attributes = frozenset({"missing_apps", "names", "parcels", "rereading"})
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: Manager, key: str) -> None:
        super().__init__(manager, key)
        self._key, self._wanted = key, COUNTS[key]

    def _parcels(self) -> list[Parcel]:
        return [p for p in self.manager.shown if self._wanted(self.manager, p)]

    @property
    def native_value(self) -> int:
        return len(self._parcels())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcels = sorted(self._parcels(), key=lambda p: _order(self.manager, p))
        more = {
            "missing_apps": [{"app": key, "url": APP_PAGES[key]} for key in self.manager.missing_apps],
            "rereading": any(box.rereading for box in self.manager.mailboxes.values()),
        } if self._key == "in_progress" else {}
        return {**more, "names": self._names(parcels), "parcels": [{**self.manager.summary(p), "events": self.manager.steps(p)[:SHOWN_EVENTS]} for p in parcels]}


class NextDeliverySensor(ParcelEntity, SensorEntity):
    """The next day a parcel is expected."""

    _unrecorded_attributes = frozenset({"names"})
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "next_delivery")

    @property
    def native_value(self) -> date | None:
        return _soonest(self.manager)[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcels = _soonest(self.manager)[1]
        return {"count": len(parcels), "names": self._names(parcels)}


class NextWindowSensor(ParcelEntity, SensorEntity):
    """When the next delivery may start, once its hours are known: a time to trigger on, with an offset if needed."""

    _unrecorded_attributes = frozenset({"names"})
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "next_window")

    def _next(self) -> tuple[datetime, datetime | None, Parcel] | None:
        now, windows = dt_util.utcnow(), []
        for parcel in self.manager.shown:
            shown = self.manager.summary(parcel)
            start, end = (_moment(shown[key]) for key in ("expected_from", "expected_until"))
            if start and (end or start) >= now:
                windows.append((start, end, parcel))
        return min(windows, key=lambda w: w[0], default=None)

    @property
    def native_value(self) -> datetime | None:
        window = self._next()
        return window[0] if window else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        window = self._next()
        return {"until": window[1] if window else None, "names": self._names([window[2]] if window else [])}


class DaysToCollectSensor(ParcelEntity, SensorEntity):
    """The days left to collect the parcel that goes back first. 0: today is the last one."""

    _unrecorded_attributes = frozenset({"names"})
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.DAYS

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "days_to_collect")

    def _next(self) -> tuple[date | None, list[Parcel]]:
        today = dt_util.now().date()
        days = {p.id: day for p in self.manager.shown if p.stage == READY and (day := day_of(p.pickup_until)) and day >= today}
        first = min(days.values(), default=None)
        return first, [p for p in self.manager.shown if first and days.get(p.id) == first]

    @property
    def native_value(self) -> int | None:
        last = self._next()[0]
        return (last - dt_util.now().date()).days if last else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        last, parcels = self._next()
        return {"last_day": last, "names": self._names(parcels)}


class StopsSensor(ParcelEntity, SensorEntity):
    """How many stops the driver has left before the closest parcel."""

    _unrecorded_attributes = frozenset({"names"})
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, manager: Manager) -> None:
        super().__init__(manager, "stops")

    def _next(self) -> Parcel | None:
        near = [p for p in self.manager.shown if self.manager.summary(p)["stops"] is not None]
        return min(near, key=lambda p: p.stops, default=None)

    @property
    def native_value(self) -> int | None:
        parcel = self._next()
        return parcel.stops if parcel else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        parcel = self._next()
        return {"names": self._names([parcel] if parcel else [])}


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
