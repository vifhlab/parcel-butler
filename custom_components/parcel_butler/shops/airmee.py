"""Airmee: the parcels that an account receives, in Sweden and Denmark. The user signs in with a code sent by SMS.

The addresses, the sign-in and the meaning of the codes come from ha-airmee
(https://github.com/ha-parcel-integrations/ha-airmee), Copyright 2026 ha-airmee contributors, MIT License. Rewritten here.
See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
import re
from typing import Any

import aiohttp

from ..const import DELIVERED, EXCEPTION, OUT_FOR_DELIVERY, READY, REGISTERED
from . import AIRMEE, NAMES, ShopAuthError, ShopCodeError, ShopError, ShopParcel, check_fields
from .web import as_dict, as_text, async_json, from_epoch

CARRIER = "airmee"
API = "https://api.airmee.com/customer"
COUNTRIES = {"SE": "46", "DK": "45"}
BEFORE = "TEMP_TOKEN"  # what stands for the access as long as there is none
STAGES = {
    **dict.fromkeys(("REGISTERED", "WAITING", "UNASSIGNED", "SCAN"), REGISTERED),
    **dict.fromkeys(("ASSIGNED", "ON_WAY_TO_PICKUP", "PICKUP_CONFIRMED"), "in_transit"),
    "ON_WAY_TO_DROPOFF": OUT_FOR_DELIVERY, "READY_FOR_CUSTOMER_PICKUP": READY,
    **dict.fromkeys(("DROPOFF_CONFIRMED", "POST_DROPOFF_CONFIRMED"), DELIVERED),
    **dict.fromkeys(("POSTPONED_UNREACHABLE_CUSTOMER", "POSTPONED_OTHER", "CANCELLED"), EXCEPTION),
}
_CHANGED = "EDIT"  # the order was changed: that says nothing of where it is
# Its public page shows the number of the shop. Eight characters are a private link instead.
_NUMBER = re.compile(r"tracking\.airmee\.com/#/(?:shipment-track/|track/(?![\w-]{8}(?:[/?]|$)))([A-Za-z0-9]{4,40})")


def parcel_from(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    key = as_text(raw.get("id")) or as_text(raw.get("receipt_id"))
    if not key:
        return None
    listed, steps = raw.get("new_timeline"), []
    for event in listed if isinstance(listed, list) else []:
        code, when = as_text(as_dict(event).get("courier_status")).upper(), from_epoch(as_dict(event).get("time_of_event"))
        if not code or code == _CHANGED:
            continue
        if code not in STAGES:
            unknown.add(code[:40])
        # The driver on the way is told again and again.
        if when and not (steps and steps[-1][1] == code):
            steps.append((when, code))
    steps.sort()
    known = [(when, STAGES[code]) for when, code in steps if code in STAGES]
    ended, stage = known[-1] if known else (None, REGISTERED)
    over, link = stage == DELIVERED, _NUMBER.search(as_text(raw.get("tracking_url")))
    start, end = from_epoch(raw.get("dropoff_earliest_time")), from_epoch(raw.get("dropoff_latest_time"))
    exact = from_epoch(raw.get("dropoff_eta"))
    waiting = not over and stage != READY
    events = [
        {"time": when.isoformat(), "text": code.replace("_", " ").capitalize(), "place": "", "stage": STAGES.get(code)}
        for when, code in reversed(steps)
    ]
    day = (end or exact or start) if waiting else None
    return ShopParcel(
        key=key, number=(link[1] if link else key).upper(), carrier=CARRIER, by_carrier=True, tells_all=True,
        shop=as_text(raw.get("sender_name"))[:80], stage=stage, done=over, ended=ended.isoformat() if over and ended else "",
        status=as_text(raw.get("courier_status_formatted"))[:300] or (events[0]["text"] if events else ""),
        expected=day.isoformat() if day else None, expected_from=start.isoformat() if start and day else "",
        expected_until=end.isoformat() if end and start and day else "", events=events,
    )


async def _async_post(session: aiohttp.ClientSession, path: str, access: str, body: dict[str, str]) -> dict[str, Any]:
    status, answer, _ = await async_json(session, NAMES[AIRMEE], "POST", f"{API}/{path}", {"Authorization": access}, json=body)
    if status in (400, 401, 403, 404, 422):
        raise ShopAuthError(f"Airmee answered HTTP {status}")
    if status != 200 or not isinstance(answer, dict):
        raise ShopError(f"Airmee answered HTTP {status}, without data")
    return answer


class Airmee:
    """An account at Airmee. Its refresh token changes each time: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._keep = keep
        self._access = ""
        self.unknown: set[str] = set()

    @staticmethod
    async def async_send_code(session: aiohttp.ClientSession, country: str, contact: str) -> dict[str, str]:
        """Ask for the code. Returns what to give back with it."""
        code = COUNTRIES[country]
        asked = {"country_code": f"+{code}", "phone_number": contact.removeprefix(f"+{code}")}
        try:
            answer = await _async_post(session, "register/sendOtp", BEFORE, asked)
        except ShopAuthError as err:
            raise ShopCodeError("the phone number was refused") from err
        if not answer.get("temp_token") or not answer.get("otp_hash_code"):
            raise ShopError("Airmee answered without sending a code")
        return {**asked, "temp_token": str(answer["temp_token"]), "otp_hash_code": str(answer["otp_hash_code"])}

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sent: dict[str, str], code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and nothing more to keep with it."""
        body = {**{k: v for k, v in sent.items() if k != "temp_token"}, "otp_code": code}
        try:
            answer = await _async_post(session, "register/verifyOtp", sent["temp_token"], body)
        except ShopAuthError as err:
            raise ShopCodeError("the code was refused") from err
        if not answer.get("refresh_token"):
            raise ShopError("Airmee gives no lasting access")
        return str(answer["refresh_token"]), {}

    async def _async_renew(self, session: aiohttp.ClientSession) -> None:
        answer = await _async_post(session, "register/refreshToken", BEFORE, {"refresh_token": self.token})
        if not answer.get("access_token"):
            raise ShopError("Airmee answered without an access")
        self._access = str(answer["access_token"])
        if (token := answer.get("refresh_token")) and token != self.token:
            self.token = str(token)
            if self._keep:
                self._keep(self.token)

    async def _async_list(self, session: aiohttp.ClientSession, path: str) -> list[dict[str, Any]]:
        for _ in range(2):
            if not self._access:
                await self._async_renew(session)
            status, answer, _ = await async_json(session, NAMES[AIRMEE], "GET", f"{API}/{path}", {"Authorization": self._access})
            if status == 401:
                self._access = ""
                continue
            if status != 200 or not isinstance(answer, list):
                raise ShopError(f"Airmee answered HTTP {status}, without a list of parcels")
            listed = [raw for raw in answer if isinstance(raw, dict)]
            if not any("receipt_id" in raw for raw in listed):
                check_fields(NAMES[AIRMEE], listed, "id")
            return listed
        raise ShopAuthError("Airmee refuses a renewed access")

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        found: dict[str, ShopParcel] = {}
        for path in ("deliveries", "deliveries/completed"):
            for raw in await self._async_list(session, path):
                parcel = parcel_from(raw, self.unknown)
                if parcel and parcel.key not in done:
                    found.setdefault(parcel.key, parcel)
        return list(found.values())

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        """Airmee has no known way to withdraw an access: what we kept is forgotten here."""
