"""The calendar of expected deliveries."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import READY
from .entity import ParcelEntity
from .mail.items import shorten
from .manager import ParcelButlerEntry, day_of


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DeliveryCalendar(entry.runtime_data, "deliveries")])


class DeliveryCalendar(ParcelEntity, CalendarEntity):
    # Never in the history, where turning on the gift mode could not hide it.
    _unrecorded_attributes = frozenset({"message", "description"})

    def _events(self, over: bool = True) -> list[CalendarEvent]:
        """`over`: with the parcels that have arrived, on their day."""
        events = []
        for parcel in self.manager.shown:
            if parcel.final and not over:
                continue
            day = day_of(parcel.delivered) if parcel.final else self.manager.expected_day(parcel)
            if not day or parcel.stage == READY:
                continue
            shown = self.manager.summary(parcel)
            carrier = shown["carrier_name"] if parcel.carrier else ""
            events.append(
                CalendarEvent(
                    # Named as on the card: the name given by the user, then what was bought, then the shop.
                    start=day, end=day + timedelta(days=1), summary=shown["name"] or shorten(shown["contents"], 160) or shown["title"],
                    description=" ".join(filter(None, (carrier, parcel.number, shown["status"]))), uid=parcel.id,
                )
            )
        return sorted(events, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        """What is still to come: a parcel already there is no delivery to expect today."""
        today = dt_util.now().date()
        return next((e for e in self._events(over=False) if e.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        first, last = dt_util.as_local(start_date).date(), dt_util.as_local(end_date - timedelta(microseconds=1)).date()
        return [e for e in self._events() if e.end > first and e.start <= last]  # the end is not part of the period
