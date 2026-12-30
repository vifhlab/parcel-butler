"""The photo of the latest delivery, for the notifications and the dashboards."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import CONF_SHOP
from .entity import ParcelEntity
from .manager import Manager, ParcelButlerEntry
from .parcels import Parcel
from .photos import image_type
from .shops import AMAZON


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    # Only Amazon shows one: no empty entity for the others.
    if any(account.subentry.data[CONF_SHOP] == AMAZON for account in entry.runtime_data.accounts.values()):
        async_add_entities([DeliveryPhoto(hass, entry.runtime_data)])


class DeliveryPhoto(ParcelEntity, ImageEntity):
    def __init__(self, hass: HomeAssistant, manager: Manager) -> None:
        ParcelEntity.__init__(self, manager, "delivery_photo")
        ImageEntity.__init__(self, hass)
        self._shown = ""
        self._follow()

    def _latest(self) -> Parcel | None:
        delivered = [p for p in self.manager.shown if p.final and self.manager.summary(p)["photo"]]
        return max(delivered, key=lambda p: p.delivered or p.updated or "", default=None)

    @callback
    def _follow(self) -> None:
        parcel = self._latest()
        if (parcel.id if parcel else "") != self._shown:
            self._shown = parcel.id if parcel else ""
            when = dt_util.parse_datetime(parcel.delivered or "") if parcel else None
            self._attr_image_last_updated = (when if isinstance(when, datetime) else dt_util.utcnow()) if parcel else None

    @property
    def entity_picture(self) -> str | None:
        """Without a photo, an address that gives nothing would show instead of the icon."""
        return super().entity_picture if self._shown else None

    @callback
    def async_write_ha_state(self) -> None:
        self._follow()
        super().async_write_ha_state()

    async def async_image(self) -> bytes | None:
        parcel = self._latest()
        photo = await self.manager.async_photo(parcel) if parcel else None
        if photo:
            self._attr_content_type = image_type(photo)
        return photo
