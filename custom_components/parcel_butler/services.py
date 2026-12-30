"""The actions."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .manager import Manager

_TEXT = vol.All(cv.string, vol.Length(max=2000))
_EXTRA = {"postcode": "postcode", "phone_digits": "phoneDigits", "house_number": "houseNumber", "tracking_url": "trackingUrl"}


def _manager(hass: HomeAssistant) -> Manager:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_loaded")


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def add(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass)
        parcel = await manager.async_add(
            call.data["number"], call.data.get("name", ""), call.data.get("carrier"), call.data.get("postcode", "")
        )
        return manager.summary(parcel) if call.return_response else None

    async def update(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass)
        parcel = await manager.async_update(
            call.data["parcel"], number=call.data.get("number"), name=call.data.get("name"),
            carrier=call.data.get("carrier"), extra={v: call.data[k] for k, v in _EXTRA.items() if call.data.get(k)},
        )
        return manager.summary(parcel) if call.return_response else None

    async def remove(call: ServiceCall) -> None:
        _manager(hass).async_remove(call.data["parcel"])

    async def delivered(call: ServiceCall) -> None:
        _manager(hass).async_mark_delivered(call.data["parcel"])

    async def refresh(call: ServiceCall) -> None:
        await _manager(hass).async_refresh()

    async def listing(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass)
        return {"parcels": [{**manager.summary(p), "events": manager.history(p)[0]} for p in manager.shown]}

    one = {vol.Required("parcel"): _TEXT}
    register = hass.services.async_register
    register(
        DOMAIN, "add_parcel", add,
        vol.Schema({
            vol.Required("number"): _TEXT, vol.Optional("name"): _TEXT, vol.Optional("carrier"): _TEXT,
            vol.Optional("postcode"): _TEXT,
        }),
        SupportsResponse.OPTIONAL,
    )
    register(
        DOMAIN, "update_parcel", update,
        vol.Schema({
            **one, vol.Optional("number"): _TEXT, vol.Optional("name"): _TEXT, vol.Optional("carrier"): _TEXT,
            **{vol.Optional(key): _TEXT for key in _EXTRA},
        }),
        SupportsResponse.OPTIONAL,
    )
    register(DOMAIN, "remove_parcel", remove, vol.Schema(one))
    register(DOMAIN, "mark_delivered", delivered, vol.Schema(one))
    register(DOMAIN, "refresh", refresh, vol.Schema({}))
    register(DOMAIN, "get_parcels", listing, vol.Schema({}), SupportsResponse.ONLY)
