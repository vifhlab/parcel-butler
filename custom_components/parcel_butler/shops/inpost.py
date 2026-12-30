"""InPost: the parcels that an account receives, in Poland and Italy.

The addresses, the sign-in and the meaning of the states come from ha-inpost
(https://github.com/ha-parcel-integrations/ha-inpost), Copyright 2026 ha-inpost contributors, MIT License. See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

import aiohttp

from homeassistant.util import dt as dt_util

from ..const import DELIVERED, EXCEPTION, FAILED, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from . import CONF_MARKET, INPOST, NAMES, ShopAuthError, ShopError, ShopParcel, check_fields
from .browser import TIMEOUT, Service, SignIn, async_exchange, async_renew, async_revoke, claims_in
from .web import as_list

CARRIER = "inpost"
MARKETS = {"PL": "pl-PL", "IT": "it-IT"}
API = "https://api-inmobile-pl.easypack24.net"
POLAND = f"{API}/v3/parcels/tracked"
ITALY = f"{API}/global/cps/api/v1/parcels"
MAX_PAGES = 10
_SITE = "https://account.inpost-group.com"
SERVICE = Service(
    name=NAMES[INPOST], authorize=f"{_SITE}/oauth2/authorize", token=f"{_SITE}/oauth2/token",
    revoke=f"{_SITE}/oauth2/revoke", client_id="inpost-mobile", ends_at=f"{_SITE}/callback", scope="openid",
    more={"response_mode": "query"},
)
MOVING = "in_transit"


def _stages(stage: str, codes: str) -> dict[str, str]:
    return dict.fromkeys(codes.split(), stage)


STAGES = {
    **_stages(REGISTERED, "created confirmed dispatched_by_sender dispatched_by_sender_to_pok offers_prepared offer_selected"),
    **_stages(
        MOVING,
        "taken_by_courier taken_by_courier_from_pok collected_from_sender adopted_at_source_branch sent_from_source_branch"
        " adopted_at_sorting_center sent_from_sorting_center adopted_at_target_branch redirect_to_box"
        " permanently_redirected_to_box_machine permanently_redirected_to_customer_service_point readdressed"
        " canceled_redirect_to_box unstack_from_box_machine unstack_from_customer_service_point",
    ),
    **_stages(OUT_FOR_DELIVERY, "out_for_delivery out_for_delivery_to_address"),
    **_stages(
        READY,
        "ready_to_pickup ready_for_collection ready_to_pickup_from_branch ready_to_pickup_from_pok"
        " ready_to_pickup_from_pok_registered stack_in_box_machine stack_in_customer_service_point pickup_reminder_sent"
        " courier_avizo_in_customer_service_point stack_parcel_in_box_machine_pickup_time_expired",
    ),
    **_stages(DELIVERED, "delivered collected_by_customer claimed"),
    **_stages(RETURNED, "returned_to_sender"),
    **_stages(FAILED, "delivery_attempt_failed pickup_reminder_sent_address"),
    **_stages(
        EXCEPTION,
        "returned_to_source_branch return_pickup_confirmation_to_sender taken_by_courier_from_customer_service_point"
        " delay_in_delivery rejected_by_receiver not_collected missing oversized canceled cancelled pickup_time_expired"
        " stack_parcel_pickup_time_expired avizo avizo_rejected undelivered undelivered_cod_cash_receiver"
        " undelivered_incomplete_address undelivered_lack_of_access_letterbox undelivered_no_mailbox"
        " undelivered_not_live_address undelivered_unknown_receiver undelivered_wrong_address",
    ),
}
# When the state itself is not known.
GROUPS = {"to_send": REGISTERED, "in_delivery": MOVING, "to_pickup": READY, "delivered": DELIVERED}
STAGES_ITALY = {
    "at_the_origin": REGISTERED, "in_transit": MOVING, "in_transit_last_mile": OUT_FOR_DELIVERY,
    "awaiting_collection": READY, "delivered": DELIVERED, "not_delivered": EXCEPTION, "exception": EXCEPTION,
    "return": EXCEPTION,
}
_ZONE = dt_util.get_time_zone("Europe/Warsaw")


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _time(value: Any) -> datetime | None:
    try:
        when = datetime.fromtimestamp(value / 1000, UTC) if isinstance(value, (int, float)) else datetime.fromisoformat(str(value))
    except (ValueError, OverflowError, OSError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _steps(listed: Any, time: str, state: str, stages: dict[str, str]) -> list[dict[str, Any]]:
    """The steps, the latest first. InPost only gives them as codes: "ADOPTED_AT_SORTING_CENTER"."""
    steps = [
        (when, code) for e in (listed if isinstance(listed, list) else [])
        if isinstance(e, dict) and (when := _time(e.get(time))) and (code := _text(e.get(state)))
    ]
    return [
        {"time": when.isoformat(), "text": code.replace("_", " ").capitalize()[:300], "place": "", "stage": stages.get(code.lower())}
        for when, code in sorted(steps, key=lambda step: step[0], reverse=True)
    ]


def _point(place: Any) -> str:
    """The name of the locker, where it stands, and its address."""
    if not isinstance(place, dict):
        return _text(place)
    at = place.get("addressDetails")
    at = at if isinstance(at, dict) else {}
    street = f"{_text(at.get('street'))} {_text(at.get('buildingNumber'))}".strip()
    town = f"{_text(at.get('postCode'))} {_text(at.get('city'))}".strip()
    return ", ".join(filter(None, (_text(place.get("name")), _text(place.get("locationDescription")), street, town)))[:200]


def _parcel(
    number: Any, sender: Any, stage: str | None, events: list[dict[str, Any]], point: str, last: datetime | None = None,
    until: datetime | None = None,
) -> ShopParcel | None:
    if not isinstance(number, str) or not number:
        return None
    return ShopParcel(
        key=number, number=number.upper(), shop=sender.strip()[:80] if isinstance(sender, str) else "", carrier=CARRIER,
        by_carrier=True, stage=stage, done=stage in (DELIVERED, RETURNED), events=events, pickup=point,
        status=events[0]["text"] if events else "", pickup_until=f"{until.astimezone(_ZONE):%Y-%m-%d}" if until and stage == READY else "",
        ended=(last.isoformat() if last else events[0]["time"] if events else "") if stage in (DELIVERED, RETURNED) else "",
    )


def parcel_from(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel of a Polish account."""
    state, sender = str(raw.get("status") or "").strip().lower(), raw.get("sender")
    if state and state not in STAGES:
        unknown.add(state[:60])
    stage = STAGES.get(state) or GROUPS.get(str(raw.get("statusGroup") or "").strip().lower())
    ended = raw.get("returnedToSenderDate" if stage == RETURNED else "pickUpDate")
    return _parcel(
        raw.get("shipmentNumber"), sender.get("name") if isinstance(sender, dict) else sender, stage,
        _steps(raw.get("eventLog"), "date", "name", STAGES), _point(raw.get("pickUpPoint")), _time(ended),
        _time(raw.get("expiryDate")),
    )


def parcel_from_italy(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel of an Italian account: its state is the one of its last event."""
    events = _steps(raw.get("events"), "eventTime", "status", STAGES_ITALY)
    state = events[0]["text"].replace(" ", "_").lower() if events else ""
    if state and state not in STAGES_ITALY:
        unknown.add(state[:60])
    sender, place = raw.get("sender"), raw.get("pickUp")
    place = place.get("location") if isinstance(place, dict) else None
    place = place if isinstance(place, dict) else {}
    return _parcel(
        raw.get("primaryParcelNumber"), sender.get("representativeName") if isinstance(sender, dict) else None,
        STAGES_ITALY.get(state), events, _point(place.get("point")),
    )


class InPost:
    """An account at InPost."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._market: str = data.get(CONF_MARKET, "PL")
        self._keep = keep
        self._access = ""
        self.unknown: set[str] = set()

    @staticmethod
    def sign_in(market: str, language: str) -> SignIn:
        local = MARKETS[market]
        return SignIn(SERVICE, lang=local if language[:2] == local[:2] else "en", supported_markets=market)

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sign_in: SignIn, code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and what to keep with it: the name of the account and its country."""
        answer = await async_exchange(session, sign_in, code)
        claims = claims_in(answer["access_token"])
        kept = {"account": str(claims.get("phone") or claims.get("sub") or "")[:60]}
        if claims.get("market") in MARKETS:
            kept[CONF_MARKET] = claims["market"]
        return answer["refresh_token"], kept

    async def _async_get(self, session: aiohttp.ClientSession, url: str, query: dict[str, str]) -> dict[str, Any]:
        for _ in range(2):
            if not self._access:
                answer = await async_renew(session, SERVICE, self.token)
                self._access, token = answer["access_token"], answer.get("refresh_token") or self.token
                if token != self.token:
                    self.token = token
                    if self._keep:
                        self._keep(token)
            headers = {"Accept": "application/json", "Authorization": f"Bearer {self._access}"}
            try:
                async with session.get(url, params=query, headers=headers, timeout=TIMEOUT) as response:
                    if response.status == 401:
                        self._access = ""
                        continue
                    found = await response.json(content_type=None) if response.status == 200 else None
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ShopError(f"InPost does not answer: {type(err).__name__}") from err
            if not isinstance(found, dict) or not isinstance(found.get("parcels"), list):
                raise ShopError(f"InPost answered HTTP {response.status}, without a list of parcels")
            return found
        raise ShopAuthError("InPost refuses a renewed access")

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        if self._market != "IT":
            answer = await self._async_get(session, POLAND, {})
            listed = as_list(answer["parcels"])
            check_fields(NAMES[INPOST], listed, "shipmentNumber")
            found = [parcel_from(raw, self.unknown) for raw in listed]
        else:
            found, query = [], {"role": "RECEIVER"}
            for _ in range(MAX_PAGES):
                answer = await self._async_get(session, ITALY, query)
                listed = as_list(answer["parcels"])
                check_fields(NAMES[INPOST], listed, "primaryParcelNumber")
                found += [parcel_from_italy(raw, self.unknown) for raw in listed]
                following = answer.get("nextPage")
                if not isinstance(following, dict) or not following.get("pagingState"):
                    break
                query = {"role": "RECEIVER", "pagingState": str(following["pagingState"])}
        return [p for p in found if p and p.key not in done]

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await async_revoke(session, SERVICE, self.token)
