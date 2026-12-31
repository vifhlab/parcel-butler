"""The actions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import CONF_LOG_IGNORED, DOMAIN, UNSET_LOG_IGNORED
from .display import FROM_MAILS
from .ignored import ignored_mails
from .manager import Manager
from .parcels import Parcel

_TEXT = vol.All(cv.string, vol.Length(max=2000))
_EXTRA = {"postcode": "postcode", "phone_digits": "phoneDigits", "house_number": "houseNumber", "tracking_url": "trackingUrl"}


def _manager(hass: HomeAssistant) -> Manager:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_loaded")


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/carriers"})
@callback
def _carriers(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The names of the carriers, for the card to suggest them."""
    try:
        known = _manager(hass).carriers
    except HomeAssistantError:
        known = {}
    listed = [{"id": key, "name": value["name"]} for key, value in known.items()]
    connection.send_result(msg["id"], sorted(listed, key=lambda c: c["name"].casefold()))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/links"})
@callback
def _links(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the mails give of each parcel, for the card: it is in no state, where anything could read it."""
    try:
        manager = _manager(hass)
    except HomeAssistantError:
        connection.send_result(msg["id"], {})
        return
    tell = manager.whole if connection.user.is_admin or manager.shares_mails else manager.without_mails
    told = {p.id: tell(p) for p in manager.shown}
    connection.send_result(msg["id"], {key: {k: whole[k] for k in (*FROM_MAILS, "url")} for key, whole in told.items()})


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, _carriers)
    websocket_api.async_register_command(hass, _links)

    async def by_admin(call: ServiceCall) -> bool:
        """Or by Home Assistant itself, as for an automation."""
        if not call.context.user_id:
            return True
        user = await hass.auth.async_get_user(call.context.user_id)
        return bool(user and user.is_admin)

    async def teller(call: ServiceCall, manager: Manager) -> Callable[[Parcel], dict[str, Any]]:
        return manager.whole if manager.shares_mails or await by_admin(call) else manager.without_mails

    async def add(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass)
        parcel = await manager.async_add(
            call.data["number"], call.data.get("name", ""), call.data.get("carrier"), call.data.get("postcode", "")
        )
        return (await teller(call, manager))(parcel) if call.return_response else None

    async def update(call: ServiceCall) -> ServiceResponse:
        # The engine opens this address. That of a parcel to add is only read, to find its number.
        if call.data.get("tracking_url") and not await by_admin(call):
            raise Unauthorized(context=call.context)
        manager = _manager(hass)
        parcel = await manager.async_update(
            call.data["parcel"], number=call.data.get("number"), name=call.data.get("name"),
            carrier=call.data.get("carrier"), extra={v: call.data[k] for k, v in _EXTRA.items() if call.data.get(k)},
        )
        return (await teller(call, manager))(parcel) if call.return_response else None

    async def remove(call: ServiceCall) -> None:
        _manager(hass).async_remove(call.data["parcel"])

    async def delivered(call: ServiceCall) -> None:
        _manager(hass).async_mark_delivered(call.data["parcel"])

    async def refresh(call: ServiceCall) -> None:
        await _manager(hass).async_refresh()

    async def listing(call: ServiceCall) -> ServiceResponse:
        manager = _manager(hass)
        tell = await teller(call, manager)
        return {"parcels": [{**tell(p), "events": manager.steps(p)} for p in manager.shown]}

    async def ignored(call: ServiceCall) -> ServiceResponse:
        enabled = _manager(hass).entry.options.get(CONF_LOG_IGNORED, UNSET_LOG_IGNORED)
        mails = await ignored_mails(hass).async_list()
        if call.data["clear"]:
            await ignored_mails(hass).async_clear()
        return {"enabled": enabled, "count": len(mails), "mails": mails}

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
    async_register_admin_service(
        hass, DOMAIN, "ignored_mails", ignored, vol.Schema({vol.Optional("clear", default=False): cv.boolean}), SupportsResponse.ONLY,
    )
