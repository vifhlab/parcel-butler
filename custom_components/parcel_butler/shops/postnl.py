"""PostNL: the parcels that an account receives, in the Netherlands and Belgium.

The addresses, the sign-in and the queries come from ha-postnl (https://github.com/ha-parcel-integrations/ha-postnl),
itself derived from https://github.com/arjenbos/ha-postnl, Copyright 2023 Arjen Bos, Apache License 2.0. The meaning of
the codes comes from ha-postnl, Copyright 2024-2026 ha-postnl contributors, MIT License. Rewritten here. See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

import aiohttp

from homeassistant.util import dt as dt_util

from ..const import DELIVERED, EXCEPTION, FAILED, IN_TRANSIT, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from . import NAMES, POSTNL, ShopAuthError, ShopError, ShopParcel, check_fields
from .browser import Service, SignIn, async_exchange, async_renew, async_revoke, claims_in
from .web import CarrierAccount, as_dict, as_text, async_json, by_code, in_zone

CARRIER = "spring-gds"  # PostNL's identifier in the engine's catalog
LIST = "https://jouw.postnl.nl/account/api/graphql"
DETAILS = "https://jouw.postnl.nl/track-and-trace/api/trackAndTrace/"
MAX_DETAILS = 15  # parcels asked for one by one at each reading
OLD = timedelta(days=14)  # delivered longer ago: its steps are of no use
_SITE = "https://login.postnl.nl"
SERVICE = Service(
    name=NAMES[POSTNL], authorize=f"{_SITE}/authorize", token=f"{_SITE}/oauth/token", revoke=f"{_SITE}/oauth/revoke",
    client_id="QialbvFQzamtg1oL3vWQCOQKVmq5tp5k",
    # Of the two last pages that PostNL accepts, the one that stays there: the other leaves at once for the home page.
    ends_at="https://www.postnl.nl/silent-renew",
    scope="openid profile email poa-profiles-api offline_access", more={"audience": "poa-profiles-api"},
)
QUERY = """query { trackedShipments { receiverShipments {
  key title barcode delivered deliveredTimeStamp deliveryWindowFrom deliveryWindowTo detailsUrl
} } }"""
_ZONE = dt_util.get_time_zone("Europe/Amsterdam")


STAGES = {
    **by_code(REGISTERED, "A01 A03 M01 M02"),
    **by_code(
        IN_TRANSIT,
        "A21 B01 C01 C02 F01 G01 G03 G05 I07 J01 J04 J06 J10 J14 J21 J30 J31 J32 J39 J40 J44 J46 J55 K01 R01 S05 T02 T04"
        " V06 V50 X01 X02 X03 X04 X08 X19",
    ),
    **by_code(OUT_FOR_DELIVERY, "J05"),
    **by_code(FAILED, "K70"),
    **by_code(EXCEPTION, "H04"),  # damaged, on its way back
    **by_code(READY, "I08 J02 J12 J23"),
    **by_code(DELIVERED, "A80 I01 I02 I03 I05 I10 I11 I12 Z01"),
}
# Notes between the steps, that do not move the parcel. The first ones say nothing to a reader.
SILENT = frozenset("A04 A18 A19 A44 A95 A96 A98 B03 K33 K50 K90 P02 P06".split())
NOTES = frozenset("A20 A24 A25 A26 A27 A65 A94 J09 P20 P21 R31".split())
# When no code is known: the bar of PostNL's own page.
PHASES = {0: REGISTERED, 1: IN_TRANSIT, 2: IN_TRANSIT, 3: IN_TRANSIT}


def _time(value: Any) -> datetime | None:
    return in_zone(value, _ZONE)


def _iso(when: datetime | None) -> str:
    return when.isoformat() if when else ""


def _steps(details: dict[str, Any]) -> list[tuple[datetime, str, str]]:
    """Every step as (time, code, text), the oldest first. The short list lacks some of them."""
    listed = as_dict(details.get("analyticsInfo")).get("allObservations") or details.get("observations")
    steps = [
        (when, as_text(e.get("observationCode")).upper(), as_text(e.get("description")))
        for e in (listed if isinstance(listed, list) else [])
        if isinstance(e, dict) and (when := _time(e.get("observationDate")))
    ]
    return sorted(steps, key=lambda step: step[0])


def _shop(raw: dict[str, Any], details: dict[str, Any]) -> str:
    """The sender. Without one, PostNL puts "0" or the number in the title."""
    title, names = as_text(raw.get("title")), as_dict(as_dict(details.get("sender")).get("names"))
    if any(c.isalpha() for c in title) and title.upper() != as_text(raw.get("barcode")).upper():
        return title[:80]
    return (as_text(names.get("companyName")) or as_text(names.get("personName")))[:80]


def _point(details: dict[str, Any]) -> str:
    """The PostNL point or the locker, with its address."""
    place = as_dict(details.get("retailDeliveryLocation"))
    at = as_dict(place.get("address"))
    number, suffix = as_text(at.get("houseNumber")), as_text(at.get("houseNumberSuffix"))
    street = f"{as_text(at.get('street'))} {number}{f'-{suffix}' if suffix else ''}"
    town = f"{as_text(at.get('postalCode'))} {as_text(at.get('town'))}"
    return ", ".join(filter(None, (as_text(place.get("locationName")), street.strip(), town.strip())))[:200]


def _expected(raw: dict[str, Any], details: dict[str, Any]) -> tuple[str | None, str, str]:
    """When it arrives, then the start and the end of the window, the most precise that PostNL gives."""
    route, eta = as_dict(details.get("routeInformation")), as_dict(details.get("eta"))
    exact = _time(route.get("expectedDeliveryTime"))
    for name in ("expectedDeliveryTimeWindow", "plannedDeliveryTimeWindow"):
        window = as_dict(route.get(name))
        start, end = _time(window.get("startDateTime")), _time(window.get("endDateTime"))
        if not start or not end:
            continue
        if not exact or exact.astimezone(_ZONE).date() != start.astimezone(_ZONE).date():
            return _iso(start), _iso(start), _iso(end)
        if exact > end:
            return _iso(exact), _iso(exact), ""  # late: the window no longer holds
        # The planned window is wider than what is expected once the parcel is on the van.
        return _iso(exact), _iso(min(start, exact) if name.startswith("expected") else exact), _iso(end)
    if exact or (exact := _time(route.get("plannedDeliveryTime"))):
        return _iso(exact), _iso(exact), ""
    kind, start, end = eta.get("type"), _time(eta.get("start")), _time(eta.get("end"))
    if kind == "Unknown" or not (start or end):
        kind, start, end = None, _time(raw.get("deliveryWindowFrom")), _time(raw.get("deliveryWindowTo"))
    if not start or not end:
        return _iso(start or end) or None, _iso(start), ""
    if kind == "WholeDay":
        return f"{start:%Y-%m-%d}", "", ""
    if kind == "MultipleDaySpan" or start.date() != end.date():
        return f"{end:%Y-%m-%d}", f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"
    return _iso(start), _iso(start), _iso(end)


def _stage(
    raw: dict[str, Any], page: dict[str, Any], steps: list[tuple[datetime, str, str]], unknown: set[str]
) -> tuple[str, datetime | None]:
    """Where the parcel is, and since when."""
    stage, returning, ended = None, False, None
    for when, code, _ in steps:
        if code in STAGES:
            returning = STAGES[code] == EXCEPTION or (returning and STAGES[code] not in (OUT_FOR_DELIVERY, READY))
            stage, ended = STAGES[code], when
        elif code and code not in SILENT and code not in NOTES:
            unknown.add(f"code {code[:20]}")
    if raw.get("delivered") is True or page.get("isDelivered") is True or stage == DELIVERED:
        ended = _time(raw.get("deliveredTimeStamp")) or _time(page.get("deliveryDate")) or ended
        return RETURNED if returning else DELIVERED, ended
    if stage is None:
        index = as_dict(page.get("statusPhase")).get("index")
        # The bar is already full while the parcel waits at a point.
        return READY if index == 4 and as_dict(page.get("retailDeliveryLocation")) else PHASES.get(index, REGISTERED), None
    return EXCEPTION if returning else stage, ended


def parcel_from(raw: dict[str, Any], details: dict[str, Any] | None, unknown: set[str]) -> ShopParcel | None:
    """A parcel of the list, with its own page. `details`: empty if PostNL has none, None if it was not read."""
    number = as_text(raw.get("barcode")).upper()
    if not number:
        return None
    page = details or {}
    steps = _steps(page)
    stage, ended = _stage(raw, page, steps, unknown)
    over = stage in (DELIVERED, RETURNED)
    expected, start, end = (None, "", "") if over or stage == READY else _expected(raw, page)
    last_day = _time(page.get("expectedReturnDate")) if stage == READY else None
    events = [
        {"time": when.isoformat(), "text": text[:300], "place": "", "stage": STAGES.get(code)}
        for when, code, text in reversed(steps) if text and code not in SILENT
    ]
    url = as_text(raw.get("detailsUrl"))
    return ShopParcel(
        key=number, number=number, carrier=CARRIER, by_carrier=True, tells_all=details is None or bool(details),
        shop=_shop(raw, page), stage=stage, done=over, ended=_iso(ended) if over else "",
        status=(as_text(as_dict(page.get("statusPhase")).get("message")) or (events[0]["text"] if events else ""))[:300],
        expected=expected, expected_from=start, expected_until=end, events=events,
        pickup=_point(page) if not over or page.get("isPickedUpAtRetailLocation") is True else "",
        pickup_until=f"{last_day.astimezone(_ZONE):%Y-%m-%d}" if last_day else "",
        url=url if url.startswith("https://") else "",
    )


class PostNL(CarrierAccount):
    """An account at PostNL. Its refresh token may change: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        super().__init__(data, keep)
        self.language = "en"
        """The one of Home Assistant. PostNL writes in Dutch and in English."""

    @staticmethod
    def sign_in() -> SignIn:
        return SignIn(SERVICE)

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sign_in: SignIn, code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and what to keep with it: the name of the account."""
        answer = await async_exchange(session, sign_in, code)
        claims = claims_in(answer.get("id_token"))
        return answer["refresh_token"], {"account": str(claims.get("email") or claims.get("sub") or "")[:80].lower()}

    async def _async_renew(self, session: aiohttp.ClientSession) -> None:
        answer = await async_renew(session, SERVICE, self.token)
        self._keep_token(answer.get("refresh_token"))
        lasts = answer.get("expires_in")
        self._access = answer["access_token"]
        self._until = dt_util.utcnow() + timedelta(seconds=(lasts if isinstance(lasts, int) else 3600) - 60)

    async def _async_ask(self, session: aiohttp.ClientSession, method: str, url: str, **more: Any) -> dict[str, Any]:
        for _ in range(2):
            if self._expired:
                await self._async_renew(session)
            status, answer, _ = await async_json(
                session, NAMES[POSTNL], method, url, {"Authorization": f"Bearer {self._access}"}, **more
            )
            # A refused access can also come with HTTP 200.
            if status == 401 or (status == 200 and "access denied" in str(as_dict(answer).get("errors") or "").lower()):
                self._access = ""
                continue
            if status != 200 or not isinstance(answer, dict):
                raise ShopError(f"PostNL answered HTTP {status}, without data")
            return answer
        raise ShopAuthError("PostNL refuses a renewed access")

    async def _async_details(self, session: aiohttp.ClientSession, raw: dict[str, Any]) -> dict[str, Any]:
        url = DETAILS + quote(str(raw["key"]), safe="")
        answer = await self._async_ask(session, "GET", url, params={"language": "nl" if self.language[:2] == "nl" else "en"})
        found = answer.get("colli")
        if not isinstance(found, dict):
            raise ShopError("PostNL answered without a parcel")
        return as_dict(found.get(raw["barcode"]))

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        answer = await self._async_ask(session, "POST", LIST, json={"query": QUERY})
        listed = as_dict(as_dict(answer.get("data")).get("trackedShipments")).get("receiverShipments")
        if not isinstance(listed, list):
            raise ShopError("PostNL answered without a list of parcels")
        listed = [raw for raw in listed if isinstance(raw, dict)]
        check_fields(NAMES[POSTNL], listed, "barcode")
        raws = {as_text(raw.get("barcode")).upper(): raw for raw in listed}
        found, asked, failed = [], 0, False
        for number, raw in sorted(raws.items(), key=lambda item: item[1].get("delivered") is True):
            if number in done:
                continue
            ended, details = _time(raw.get("deliveredTimeStamp")), None
            old = raw.get("delivered") is True and ended is not None and now - ended > OLD
            if raw.get("key") and asked >= MAX_DETAILS and not old:
                details = {}  # its site is asked instead
            elif raw.get("key") and not old and not failed:
                asked += 1
                try:
                    details = await self._async_details(session, raw)
                except ShopAuthError:
                    raise
                except ShopError:
                    failed = True  # next time: what is already known stays
            if parcel := parcel_from(raw, details, self.unknown):
                found.append(parcel)
        return found

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await async_revoke(session, SERVICE, self.token)
