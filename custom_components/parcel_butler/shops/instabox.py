"""Instabox: the parcels that an account receives. The user signs in with a code sent by mail or by SMS.

The addresses, the sign-in and the meaning of the codes come from ha-instabox
(https://github.com/ha-parcel-integrations/ha-instabox), Copyright 2026 ha-instabox contributors, MIT License. Rewritten
here. See NOTICE.md. The account only lists the parcels: each one is then read where the tracking page of Instabox reads it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, tzinfo
import re
from typing import Any
from urllib.parse import quote
import uuid

import aiohttp

from homeassistant.util import dt as dt_util

from ..const import DELIVERED, EXCEPTION, FAILED, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from . import INSTABOX, NAMES, ShopAuthError, ShopCodeError, ShopError, ShopParcel
from .web import as_dict, as_list, as_text, async_json, from_epoch, from_iso

CARRIER = "instabox"
API = "https://tracking-api.instabee.com"
AUTH = f"{API}/mobile-user/v1/auth"
TRACKING = "https://tracking.budbee.com/api"  # of the same company
PAGE = "https://track.instabox.com/"
COUNTRIES = {"SE": "46", "DK": "45", "FI": "358", "NO": "47", "NL": "31", "BE": "32"}
LOCALES = {"SE": "sv-SE", "DK": "da-DK", "FI": "fi-FI", "NO": "no-NO", "NL": "nl-NL", "BE": "nl-BE"}
MAX_DETAILS = 15  # parcels asked for one by one at each reading
_MOVING = "in_transit"
_BOTH = {
    "NotStarted": REGISTERED, "Collected": _MOVING, "CollectedShippingLabel": _MOVING, "ReturnedToTerminal": _MOVING,
    "ReturnedToMerchant": RETURNED,
}
# The same word does not mean the same thing: "Delivered" is in the locker for one, in the hands of the user for the other.
LOCKER = {
    **_BOTH, "Pending": REGISTERED, "DroppedOff": _MOVING, "Delivered": READY, "PickedUp": DELIVERED,
    "Undelivered": EXCEPTION,
}
DOOR = {
    **_BOTH, "OnRouteCollection": _MOVING, "CrossDocked": _MOVING, "OnRouteDelivery": OUT_FOR_DELIVERY,
    "Delivered": DELIVERED, "Miss": FAILED, "Backordered": EXCEPTION,
}
_ZONE = dt_util.get_time_zone("Europe/Stockholm") or dt_util.UTC
_WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _headers() -> dict[str, str]:
    """What the service asks for. It works without saying which app asks: we do not pretend to be one."""
    return {"ibee-brand": INSTABOX, "ibee-tenant": INSTABOX, "ibee-session-id": str(uuid.uuid4())}


def _locker(raw: dict[str, Any]) -> str:
    """Its name and its address. Its codes are never read."""
    at = as_dict(raw.get("lockerAddress")) or as_dict(as_dict(raw.get("lockerAttributes")).get("address"))
    town = f"{as_text(at.get('postalCode'))} {as_text(at.get('city'))}".strip()
    return ", ".join(filter(None, (as_text(at.get("name")), as_text(at.get("street")), town)))[:200]


def _hours(raw: dict[str, Any], now: datetime) -> dict[str, Any]:
    told = as_dict(raw.get("openHours"))
    week: list[Any] = []
    for name in _WEEK:
        day = as_dict(told.get(name))
        start, end = as_text(day.get("open"))[:5], as_text(day.get("close"))[:5]
        week.append([[start, end]] if start and end else None)
    return {"read_at": now.isoformat(), "week": week} if any(week) else {}


async def _async_zone(raw: dict[str, Any]) -> tzinfo:
    """The one of the parcel, read outside of the event loop."""
    name = as_text(raw.get("timeZone"))
    known = await dt_util.async_get_time_zone(name) if re.fullmatch(r"[A-Za-z][\w+-]*(?:/[\w+-]+){0,2}", name) else None
    return known or _ZONE


def parcel_from(token: str, raw: dict[str, Any], now: datetime, unknown: set[str], zone: tzinfo = _ZONE) -> ShopParcel | None:
    """A parcel, as its tracking page shows it. None: the user sends it. `zone`: of the last day to collect it."""
    state, plan = raw.get("status"), as_dict(raw.get("consignment"))
    door = isinstance(state, dict)
    code = as_text(as_dict(state).get("state") if door else state)
    if plan.get("type") in ("RETURN", "ON_DEMAND_PICKUP") or code == "CollectedShippingLabel":
        return None
    stage = (DOOR if door else LOCKER).get(code)
    if code and stage is None:
        unknown.add(f"{'door' if door else 'locker'} {code[:40]}")
    over, waiting = stage in (DELIVERED, RETURNED), stage == READY
    eta = as_dict(raw.get("eta"))
    exact, start, end = from_iso(eta.get("date")), from_iso(plan.get("start")), from_iso(plan.get("stop"))
    # A locker order is collected long after it came: only the door has the time of the end.
    ended = from_iso(as_dict(state).get("date")) if door else None
    last = from_iso(raw.get("latestPickupDate")) if waiting else None
    planned = not over and not waiting
    stops = eta.get("remainingStopCount")
    day = (exact or end or start) if planned else None
    return ShopParcel(
        key=token, number=token.upper(), carrier=CARRIER, by_carrier=True, tells_all=True, stage=stage or REGISTERED, done=over,
        shop=as_text(as_dict(raw.get("merchant")).get("name"))[:80], ended=ended.isoformat() if over and ended else "",
        moved=ended.isoformat() if ended else "",
        expected=day.isoformat() if day else None,
        expected_from=(exact or start).isoformat() if day and (exact or start) else "",
        expected_until=end.isoformat() if day and end and not exact and start else "",
        pickup=_locker(raw) if not door else "", pickup_until=f"{last.astimezone(zone):%Y-%m-%d}" if last else "",
        hours=_hours(raw, now) if waiting else {},
        stops=stops if stage == OUT_FOR_DELIVERY and isinstance(stops, int) and not isinstance(stops, bool) else None,
        url=PAGE + quote(token, safe=""),
    )


class Instabox:
    """An account at Instabox. Its refresh token changes each time: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._locale = LOCALES.get(data.get("market", ""), LOCALES["SE"])
        self._keep = keep
        self._access = ""
        self._until: datetime | None = None
        self.unknown: set[str] = set()

    @staticmethod
    async def _async_auth(session: aiohttp.ClientSession, path: str, body: dict[str, str]) -> dict[str, Any]:
        status, answer, _ = await async_json(session, NAMES[INSTABOX], "POST", f"{AUTH}/{path}", _headers(), json=body)
        if 200 <= status < 300 and isinstance(answer, dict):
            return answer
        said = as_text(as_dict(as_dict(answer).get("error")).get("message")).lower()
        if status in (400, 401, 403, 404, 422):
            raise ShopAuthError("no account has this phone number" if "email is required" in said else f"HTTP {status}")
        raise ShopError(f"Instabox answered HTTP {status} to the sign-in")

    @staticmethod
    async def async_send_code(session: aiohttp.ClientSession, country: str, contact: str) -> dict[str, str]:
        """Ask for the code. Returns what to give back with it."""
        body = {"input": contact, "channel": "email" if "@" in contact else "sms"}
        try:
            answer = await Instabox._async_auth(session, "init", body)
        except ShopAuthError as err:
            raise ShopCodeError("the address or the number was refused") from err
        if not answer.get("verificationId"):
            raise ShopError("Instabox answered without sending a code")
        return {"verificationId": str(answer["verificationId"]), "country": country}

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sent: dict[str, str], code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and nothing more to keep with it."""
        try:
            checked = await Instabox._async_auth(session, "confirm", {"verificationId": sent["verificationId"], "otp": code})
        except ShopAuthError as err:
            raise ShopCodeError("the code was refused") from err
        country = sent["country"]
        answer = await Instabox._async_auth(session, "login", {
            "verificationId": str(checked.get("verificationId") or sent["verificationId"]), "brand": INSTABOX,
            "locale": LOCALES[country], "countryCode": country, "deviceId": str(uuid.uuid4()),
        })
        if not answer.get("refreshToken"):
            raise ShopError("Instabox gives no lasting access")
        return str(answer["refreshToken"]), {}

    async def _async_renew(self, session: aiohttp.ClientSession) -> None:
        answer = await self._async_auth(session, "refresh-token", {"refreshToken": self.token})
        if not answer.get("accessToken"):
            raise ShopError("Instabox answered without an access")
        self._access, until = str(answer["accessToken"]), answer.get("accessTokenExpiresAt")
        self._until = (from_iso(until) or from_epoch(until) or dt_util.utcnow() + timedelta(minutes=10)) - timedelta(minutes=1)
        if (token := answer.get("refreshToken")) and token != self.token:
            self.token = str(token)
            if self._keep:
                self._keep(self.token)

    async def _async_cards(self, session: aiohttp.ClientSession, which: str) -> list[dict[str, Any]]:
        """The parcels to receive that are on their way, or those that are over."""
        for again in (False, True):
            if again or not self._access or not self._until or dt_util.utcnow() >= self._until:
                await self._async_renew(session)
            status, answer, _ = await async_json(
                session, NAMES[INSTABOX], "GET", f"{API}/jwt/cards/{which}",
                {**_headers(), "Authorization": f"Bearer {self._access}"}, params={"locale": self._locale, "brand": INSTABOX},
            )
            if status == 401:
                continue
            if status != 200 or not isinstance(answer, dict):
                raise ShopError(f"Instabox answered HTTP {status}, without a list of parcels")
            return as_list(answer.get("receiving"))
        raise ShopAuthError("Instabox refuses a renewed access")

    @staticmethod
    async def _async_details(session: aiohttp.ClientSession, token: str) -> dict[str, Any] | None:
        """What the tracking page shows: one address for the lockers, another one for the doors."""
        for path in (f"box/{quote(token, safe='')}", f"v3/orders/{quote(token, safe='')}"):
            status, answer, _ = await async_json(session, NAMES[INSTABOX], "GET", f"{TRACKING}/{path}", {})
            if status == 429 or status >= 500:
                raise ShopError(f"Instabox answered HTTP {status}")
            found = as_dict(answer) if status == 200 else {}
            found = as_dict(found.get("payload")) if "payload" in found else found
            found = as_dict(found.get("conspectus")) or found
            if found.get("status"):
                return found
        return None

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        cards = [*await self._async_cards(session, "active"), *await self._async_cards(session, "inactive")]
        tokens = [as_text(as_dict(card.get("meta")).get("token")) for card in cards]
        if cards and not any(tokens):
            raise ShopError("Instabox answered with parcels without a token")
        found = []
        for token in [t for t in dict.fromkeys(tokens) if t and t not in done][:MAX_DETAILS]:
            raw = await self._async_details(session, token)
            if raw and (parcel := parcel_from(token, raw, now, self.unknown, await _async_zone(raw))):
                found.append(parcel)
        return found

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        """Instabox has no known way to withdraw an access: what we kept is forgotten here."""
