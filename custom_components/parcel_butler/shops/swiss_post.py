"""Swiss Post: the parcels that an account receives.

The addresses, the sign-in and the meaning of the codes come from ha-swiss-post
(https://github.com/ha-parcel-integrations/ha-swiss-post), Copyright 2026 ha-swiss-post contributors, MIT License.
Rewritten here. See NOTICE.md. The account is only a list: every step comes from the site of Swiss Post, that is asked too.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
import re
from typing import Any
import uuid

import aiohttp

from homeassistant.util import dt as dt_util

from ..const import DELIVERED, EXCEPTION, READY, REGISTERED, RETURNED
from . import NAMES, SWISS_POST, ShopAsideError, ShopAuthError, ShopError, ShopParcel, check_fields
from .browser import Service, SignIn, async_exchange, async_revoke, async_tokens, claims_in
from .web import as_dict, as_list, as_text, async_json, from_epoch

CARRIER = "swiss-post"
LIST = "https://app.post.ch/mobserv/v1/mailpiece/tracking/overview"
_SITE = "https://login.swissid.ch/idp/oauth2"
SERVICE = Service(
    name=NAMES[SWISS_POST], authorize=f"{_SITE}/authorize", token=f"{_SITE}/access_token", revoke=f"{_SITE}/token/revoke",
    client_id="swisspost_main_prod", ends_at="https://app.post.ch/mainapp/auth/callback",
    scope="openid profile email address phone", more={"prompt": "login"},
)
STAGES = {
    "NOT_YET_SENT": REGISTERED, "ON_GOING_DELIVERY": "in_transit", "WAITING_FOR_PICKUP": READY, "DELIVERED": DELIVERED,
    "NOT_DELIVERED": EXCEPTION, "RETURNED": RETURNED,
}
# Why Swiss Post keeps the list to itself, although it accepts the sign-in.
REFUSALS = {
    "KLP_NO_PRIVATE_USER": "this SwissID has no private profile at Swiss Post",
    "KLP_SHOW_GTC": "its terms must first be accepted in the Post app",
}
_CHOOSE = "KLP_SHOW_PROFILE_CHOOSER"
_ZONE = dt_util.get_time_zone("Europe/Zurich")


def _plain(text: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", text.upper())


def parcel_from(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel of the list. None: the user sends it, or it has no number."""
    number, code = _plain(as_text(raw.get("mailpieceId"))), as_text(raw.get("mailpieceStatusType"))
    if not number or raw.get("userIsSender"):
        return None
    stage = STAGES.get(code)
    if code and stage is None and code != "UNKNOWN":
        unknown.add(code[:40])
    over, at = stage in (DELIVERED, RETURNED), as_dict(raw.get("deliveryAddress"))
    days = [
        from_epoch(as_dict(place.get("timeRange")).get("from")) for place in (at, as_dict(raw.get("recipientAddress")))
    ]
    day, ended = next(filter(None, days), None), from_epoch(raw.get("statusTimestamp"))
    # Without a known sender, Swiss Post writes the number with dots.
    sender = as_text(raw.get("summaryDescription"))
    return ShopParcel(
        key=number, number=number, carrier=CARRIER, by_carrier=True, stage=stage, done=over,
        shop="" if _plain(sender) == number else sender[:80],
        ended=ended.isoformat() if over and ended else "",
        expected=f"{day.astimezone(_ZONE):%Y-%m-%d}" if day and not over and stage != READY else None,
        pickup=as_text(at.get("pickupOffice"))[:200] if stage == READY else "",
        action="duties" if raw.get("hasOpenImportPayment") is True and not over else "",
    )


class SwissPost:
    """An account at Swiss Post. Its refresh token changes each time: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._device: str = data.get("device", "")
        self._keep = keep
        self._access = ""
        self._until: datetime | None = None
        self._profile = ""
        self.unknown: set[str] = set()

    @staticmethod
    def sign_in() -> SignIn:
        return SignIn(SERVICE)

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sign_in: SignIn, code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and what to keep with it: the name of the account, and ours for this Home Assistant."""
        answer = await async_exchange(session, sign_in, code)
        claims = claims_in(answer.get("id_token"))
        account = str(claims.get("email") or claims.get("sub") or "")[:80].lower()
        return answer["refresh_token"], {"account": account, "device": str(uuid.uuid4())}

    async def _async_renew(self, session: aiohttp.ClientSession) -> None:
        answer = await async_tokens(session, SERVICE, {
            "grant_type": "refresh_token", "refresh_token": self.token, "scope": SERVICE.scope,
        })
        if (token := answer.get("refresh_token")) and token != self.token:
            self.token = token
            if self._keep:
                self._keep(token)
        # The list wants the token that names the user, not the usual one.
        if not isinstance(access := answer.get("id_token"), str):
            raise ShopError("Swiss Post gives no access to the list")
        self._access = access
        self._until = (from_epoch(claims_in(access).get("exp")) or dt_util.utcnow() + timedelta(hours=1)) - timedelta(minutes=2)

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        for _ in range(3):  # at most: an access to renew, and a profile to choose
            if not self._access or not self._until or dt_util.utcnow() >= self._until:
                await self._async_renew(session)
            headers = {"Authorization": f"Bearer {self._access}", "x-device-id": self._device}
            if self._profile:
                headers["x-klp-profile"] = self._profile
            status, answer, more = await async_json(session, SERVICE.name, "GET", LIST, headers)
            if status == 200 and isinstance(answer, dict):
                raws = [*as_list(answer.get("inProgress")), *as_list(answer.get("completed"))]
                check_fields(SERVICE.name, raws, "mailpieceId")
                found = [parcel_from(raw, self.unknown) for raw in raws]
                return [parcel for parcel in found if parcel and parcel.key not in done]
            problem = more.get("x-problem-id") or ""
            if problem == _CHOOSE and not self._profile:
                self._profile = self._private(answer)
                continue
            if problem in REFUSALS or problem == _CHOOSE:
                raise ShopAsideError(f"Swiss Post refuses its list: {REFUSALS.get(problem, 'no profile suits it')}")
            if status != 401:
                raise ShopError(f"Swiss Post answered HTTP {status}, without a list of parcels")
            self._access = ""
        raise ShopAuthError("Swiss Post refuses a renewed access")

    @staticmethod
    def _private(answer: Any) -> str:
        """The profile of the person: the others are those of companies."""
        for profile in as_list(as_dict(as_dict(answer).get("klpProfileVerification")).get("profiles")):
            if profile.get("role") == "PRIVATE_USER" and profile.get("enabled") is not False and profile.get("profileId"):
                return str(profile["profileId"])
        raise ShopAsideError(f"Swiss Post refuses its list: {REFUSALS['KLP_NO_PRIVATE_USER']}")

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await async_revoke(session, SERVICE, self.token)
