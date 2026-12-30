"""InPost: the parcels that an account receives, in Poland and Italy.

The addresses, the sign-in and the meaning of the states come from ha-inpost
(https://github.com/ha-parcel-integrations/ha-inpost), Copyright 2026 ha-inpost contributors, MIT License. See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

import aiohttp

from ..const import DELIVERED, EXCEPTION, FAILED, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from . import CONF_MARKET, INPOST, NAMES, ShopAuthError, ShopError, ShopParcel
from .browser import TIMEOUT, Service, SignIn, async_exchange, async_renew, async_revoke, claims_in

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


def _parcel(number: Any, sender: Any, stage: str | None, last: str = "") -> ShopParcel | None:
    if not isinstance(number, str) or not number:
        return None
    return ShopParcel(
        key=number, number=number.upper(), shop=sender.strip()[:80] if isinstance(sender, str) else "", carrier=CARRIER,
        by_carrier=True, stage=stage, done=stage in (DELIVERED, RETURNED), ended=last if stage in (DELIVERED, RETURNED) else "",
    )


def parcel_from(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel of a Polish account."""
    state, sender = str(raw.get("status") or "").strip().lower(), raw.get("sender")
    if state and state not in STAGES:
        unknown.add(state[:60])
    stage = STAGES.get(state) or GROUPS.get(str(raw.get("statusGroup") or "").strip().lower())
    return _parcel(raw.get("shipmentNumber"), sender.get("name") if isinstance(sender, dict) else sender, stage)


def _when(event: dict[str, Any]) -> float:
    try:
        return datetime.fromisoformat(str(event.get("eventTime"))).timestamp()
    except (ValueError, OverflowError):
        return 0


def parcel_from_italy(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel of an Italian account: its state is the one of its last event."""
    events = [e for e in raw.get("events") or [] if isinstance(e, dict)]
    last = max(events, key=_when, default={})
    state = str(last.get("status") or "").strip().lower()
    if state and state not in STAGES_ITALY:
        unknown.add(state[:60])
    sender = raw.get("sender")
    return _parcel(
        raw.get("primaryParcelNumber"), sender.get("representativeName") if isinstance(sender, dict) else None,
        STAGES_ITALY.get(state), str(last["eventTime"]) if _when(last) else "",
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
            found = [parcel_from(raw, self.unknown) for raw in answer["parcels"] if isinstance(raw, dict)]
        else:
            found, query = [], {"role": "RECEIVER"}
            for _ in range(MAX_PAGES):
                answer = await self._async_get(session, ITALY, query)
                found += [parcel_from_italy(raw, self.unknown) for raw in answer["parcels"] if isinstance(raw, dict)]
                following = answer.get("nextPage")
                if not isinstance(following, dict) or not following.get("pagingState"):
                    break
                query = {"role": "RECEIVER", "pagingState": str(following["pagingState"])}
        return [p for p in found if p and p.key not in done]

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await async_revoke(session, SERVICE, self.token)
