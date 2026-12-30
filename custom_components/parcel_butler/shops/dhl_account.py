"""DHL in Germany: the parcels that an account receives.

The addresses, the sign-in and the meaning of the fields come from ha-dhl
(https://github.com/ha-parcel-integrations/ha-dhl), Copyright 2026 ha-dhl contributors, MIT License. See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
import html
import json
import re
from typing import Any

import aiohttp

from homeassistant.util import dt as dt_util

from ..const import DELIVERED, EXCEPTION, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from . import DHL, NAMES, ShopAuthError, ShopError, ShopParcel, check_fields
from .browser import TIMEOUT, Service, SignIn, async_exchange, async_renew, async_revoke, claims_in

CARRIER = "dhl"
LIST = "https://www.dhl.de/int-verfolgen/data/search"
MAX_DETAILS = 15  # parcels listed without their steps, that are asked for one by one
# Without it, DHL accepts the access but shows an empty list.
ACCOUNT = "post_number"
_SITE = "https://login.dhl.de/af5f9bb6-27ad-4af4-9445-008e7a5cddb8/login"
_CLAIMS = (
    "email", ACCOUNT, "twofa", "service_mask", "deactivate_account", "last_login", "customer_type", "display_name",
    "data_confirmation_required",
)
SERVICE = Service(
    name=NAMES[DHL], authorize=f"{_SITE}/authorize", token=f"{_SITE}/token", revoke=f"{_SITE}/token/revoke",
    client_id="83471082-5c13-4fce-8dcb-19d2a3fca413", ends_at="dhllogin://de.deutschepost.dhl/login",
    scope="openid offline_access", basic=True,
    more={"prompt": "login", "claims": json.dumps({"id_token": dict.fromkeys(_CLAIMS)}, separators=(",", ":"))},
)
_ZONE = dt_util.get_time_zone("Europe/Berlin")
_LINK = re.compile(r"<a\b[^>]*>(.*?)</a>", re.I | re.S)
_STAGES = {0: REGISTERED, 1: REGISTERED, 2: "in_transit", 3: "in_transit", 4: OUT_FOR_DELIVERY}
# At this step, only the text says that the parcel is not on the van.
_READY = re.compile(r"zur\s+abholung\s+bereit\b", re.I)
_NOT_ON_THE_VAN = re.compile(
    r"in\s+die\s+filiale\s+umgeleitet|in\s+filiale\s+abholbereit|gew(?:ü|ue)nschten\s+liefertag", re.I
)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", value)).split()) if isinstance(value, str) else ""


def _time(value: Any) -> datetime | None:
    try:
        when = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when.replace(tzinfo=_ZONE) if when and not when.tzinfo else when


def _number(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _point(events: list[dict[str, Any]]) -> str:
    """The Packstation or the branch, with its address: the link in the latest step that says that the parcel is there."""
    for event in events:
        said = event.get("status")
        if isinstance(said, str) and _READY.search(_text(said)) and (link := _LINK.search(said)):
            return _text(link[1].replace("<br", " <br"))[:200]
    return ""


def _expected(details: dict[str, Any]) -> tuple[str | None, str, str]:
    """When it arrives, then the start and the end of the window. On the day itself, the live tracking knows better."""
    delivery, live = _dict(details.get("zustellung")), _dict(_dict(details.get("liveTracking")).get("timeframe"))
    pairs = ((live.get("from"), live.get("to")), (delivery.get("zustellzeitfensterVon"), delivery.get("zustellzeitfensterBis")))
    # The live tracking may give hours alone, which do not say of which day.
    start, end = next(((_time(a), _time(b)) for a, b in pairs if _time(a) or _time(b)), (None, None))
    first = start or end or _time(delivery.get("zustelldatum"))
    chosen = _time(_dict(details.get("services")).get("wunschtag"))
    if chosen and (not first or chosen.astimezone(_ZONE).date() > first.astimezone(_ZONE).date()):
        return f"{chosen.astimezone(_ZONE):%Y-%m-%d}", "", ""  # put off by the user: DHL leaves the window as it was
    if not first:
        return None, "", ""
    return first.isoformat(), start.isoformat() if start else "", end.isoformat() if start and end else ""


def _stage(details: dict[str, Any], course: dict[str, Any], texts: list[str], unknown: set[str]) -> str | None:
    last = _number(course.get("maximalFortschritt"))
    last = last if last and last > 0 else 5
    step, over = _number(course.get("fortschritt")), details.get("istZugestellt")
    if not isinstance(over, bool):
        over = step is not None and step >= last
    if details.get("retoure") or details.get("ruecksendung"):
        return RETURNED if over else EXCEPTION
    if over:
        return DELIVERED
    stage = "in_transit" if step == last else _STAGES.get(step) if step is not None else None
    if stage is None and step is not None:
        unknown.add(f"step {step} of {last}")
    if stage == OUT_FOR_DELIVERY:
        handover = _dict(details.get("zustellung"))
        station = str(handover.get("packageStationType") or "").startswith("PACKAGE_STATION")
        if (station and handover.get("abholcodeAvailable") is True) or any(map(_READY.search, texts)):
            return READY
        if any(map(_NOT_ON_THE_VAN.search, texts)):
            return "in_transit"
    return stage


def lacks_steps(raw: dict[str, Any]) -> bool:
    """Listed, but DHL gives its steps only when asked about it."""
    details = raw.get("sendungsdetails")
    if not isinstance(details, dict) or raw.get("sendungNichtGefunden") or details.get("sendungNichtGefunden"):
        return False
    return not isinstance(details.get("sendungsverlauf"), dict)


def parcel_from(raw: dict[str, Any], unknown: set[str]) -> ShopParcel | None:
    """A parcel to receive. Those that the user sent or archived, the letters and the unknown ones are left out."""
    number, about, details = raw.get("id"), _dict(raw.get("sendungsinfo")), _dict(raw.get("sendungsdetails"))
    course = _dict(details.get("sendungsverlauf"))
    listed = course.get("events")
    events = [e for e in listed if isinstance(e, dict)] if isinstance(listed, list) else []
    if (
        not isinstance(number, str) or not number or raw.get("sendungNichtGefunden")
        or not (events or course.get("kurzStatus"))
        or details.get("briefSendung") is True  # DHL never says that a letter was delivered
        or str(about.get("sendungsrichtung")).upper() in ("ABGEHEND", "AUSGEHEND")
        or str(about.get("sendungsliste")).upper() == "ARCHIVIERT"
    ):
        return None
    dated = sorted(((when, e) for e in events if (when := _time(e.get("datum")))), key=lambda item: item[0], reverse=True)
    status = _text(course.get("status")) or _text(course.get("kurzStatus"))
    texts = [status, _text(course.get("kurzStatus")), *(_text(e.get("status")) for _, e in dated[:1])]
    stage = _stage(details, course, texts, unknown)
    over = stage in (DELIVERED, RETURNED)
    expected, start, end = (None, "", "") if over or stage == READY else _expected(details)
    ended = (_time(course.get("datumAktuellerStatus")) or (dated[0][0] if dated else None)) if over else None
    return ShopParcel(
        key=number, number=number.upper(), carrier=CARRIER, by_carrier=True, tells_all=stage is not None,
        shop=(_text(about.get("sendungsname")) or _text(_dict(details.get("versender")).get("name")))[:80],
        stage=stage, done=over, status=status[:300],
        ended=ended.isoformat() if ended else "",
        expected=expected, expected_from=start, expected_until=end, pickup=_point([e for _, e in dated]),
        events=[
            {"time": when.isoformat(), "text": _text(e.get("status"))[:300], "place": _text(e.get("ort"))[:120], "stage": None}
            for when, e in dated
        ],
    )


class DhlAccount:
    """An account at DHL in Germany. Its refresh token is only good once: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._keep = keep
        self._access = ""
        self._until: datetime | None = None
        self.unknown: set[str] = set()

    @staticmethod
    def sign_in() -> SignIn:
        return SignIn(SERVICE)

    @staticmethod
    async def async_sign_in(session: aiohttp.ClientSession, sign_in: SignIn, code: str) -> tuple[str, dict[str, str]]:
        """Returns the token to keep, and what to keep with it: the name of the account."""
        answer = await async_exchange(session, sign_in, code)
        claims = claims_in(answer.get("id_token"))
        if not claims.get(ACCOUNT):
            raise ShopAuthError("DHL does not link this sign-in to a customer account")
        return answer["refresh_token"], {"account": str(claims.get("email") or claims[ACCOUNT])[:80].lower()}

    async def _async_renew(self, session: aiohttp.ClientSession) -> None:
        answer = await async_renew(session, SERVICE, self.token)
        if (token := answer.get("refresh_token")) and token != self.token:
            self.token = token
            if self._keep:
                self._keep(token)
        self._access = str(answer.get("id_token") or "")
        self._until = dt_util.utcnow() + timedelta(seconds=(_number(answer.get("expires_in")) or 1800) - 300)
        if not claims_in(self._access).get(ACCOUNT):
            self._access = ""
            raise ShopAuthError("DHL no longer links the access to a customer account")

    async def _async_get(self, session: aiohttp.ClientSession, **query: str) -> list[dict[str, Any]]:
        for _ in range(2):
            if not self._access or not self._until or dt_util.utcnow() >= self._until:
                await self._async_renew(session)
            try:
                # The access only goes to this address: a redirection is not followed.
                async with session.get(
                    LIST, params={**query, "noRedirect": "true", "language": "de", "cid": "app"}, timeout=TIMEOUT,
                    headers={"Accept": "application/json", "Cookie": f"dhli={self._access}"}, allow_redirects=False,
                ) as response:
                    if response.status == 401:
                        self._access = ""
                        continue
                    answer = await response.json(content_type=None) if response.status == 200 else None
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise ShopError(f"DHL does not answer: {type(err).__name__}") from err
            found = answer.get("sendungen") if isinstance(answer, dict) else None
            if not isinstance(found, list) or (answer.get("rateLimited") and not found):
                raise ShopError(f"DHL answered HTTP {response.status}, without a list of parcels")
            return [raw for raw in found if isinstance(raw, dict)]
        raise ShopAuthError("DHL refuses a renewed access")

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        everything = await self._async_get(session)
        check_fields(NAMES[DHL], everything, "id")
        listed = [raw for raw in everything if raw.get("id") not in done]
        bare = [raw["id"] for raw in listed if lacks_steps(raw) and isinstance(raw.get("id"), str)]
        for number in bare[:MAX_DETAILS]:
            try:
                answer = await self._async_get(session, piececode=number)
            except ShopAuthError:
                raise
            except ShopError:
                break  # next time: the others are already known
            details = next((told.get("sendungsdetails") for told in answer if told.get("id") == number), None)
            listed = [{**raw, "sendungsdetails": details} if raw.get("id") == number else raw for raw in listed]
        return [p for raw in listed if (p := parcel_from(raw, self.unknown))]

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await async_revoke(session, SERVICE, self.token)
