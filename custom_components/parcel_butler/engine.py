"""The tracking engine: Universal Parcel Scraper, which runs at home and queries carriers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

TRACK_SECONDS = 100
BUSY_WAIT, BUSY_WAIT_MAX = 60, 120  # seconds, when the engine gets too many requests in a minute
BUSY_TRIES = 4


class EngineError(Exception):
    """The engine could not answer. `retry`: seconds to wait, if the engine said so."""

    def __init__(self, reason: str, retry: float | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry = retry

    @property
    def code(self) -> str:
        """What went wrong, for the diagnostics: a code of the engine, or else the kind of error, whose words may hold an address."""
        return self.reason if re.fullmatch(r"[a-z_-]+|\d{3}", self.reason) else type(self.__cause__ or self).__name__


class EngineUnreachable(EngineError):
    """The engine is stopped or its address is wrong."""


class EngineBusy(EngineError):
    """Too many requests: the engine itself asks to wait."""


class EngineAuthError(EngineError):
    """Token refused."""


class NotFound(EngineError):
    """The carrier does not know this number (yet)."""


class InvalidNumber(EngineError):
    """This number does not have the shape the carrier expects."""


def field_named(asked: str) -> str:
    """The field to fill in. Some carriers only describe it, such as "the delivery postcode". Empty: nothing we can send."""
    words = asked.lower()
    if "postcode" in words or "zip" in words:
        return "postcode"
    if "url" in words:
        return "trackingUrl"
    return asked if asked in ("phoneDigits", "houseNumber") else ""


class InputRequired(EngineError):
    """The carrier asks for something more: postcode, phone..."""

    def __init__(self, needed: str, carrier: str | None) -> None:
        super().__init__(f"input_required:{needed}")
        self.needed = needed
        self.carrier = carrier


@dataclass(frozen=True)
class Detection:
    number: str
    carrier: str | None
    sure: bool
    candidates: tuple[str, ...]
    from_link: bool
    url: str


@dataclass(frozen=True)
class ShopLinks:
    """What the links of a shop lead to."""

    parcels: tuple[Detection, ...] = ()
    again: str = ""
    """The link to ask again later: the shop has no number yet, or did not answer."""
    session: str = ""
    """What to give back with it, to be the same visitor: Shopify only shows an order to a few."""
    answered: bool = False
    """Did our app answer? Not with the published engine alone."""
    opened: tuple[str, ...] = ()
    """What each link that it understood is and gave, such as "narvar resolved". Only for the diagnostics."""


class Engine:
    """HTTP client of the engine."""

    def __init__(self, session: ClientSession, url: str, token: str = "", links_port: int = 0) -> None:
        """`links_port`: where our own app reads the links of shops. The published engine does not offer it."""
        self._session = session
        self._url = url.rstrip("/")
        self._links_url = str(URL(self._url).with_port(links_port).with_path("/shop-links")) if links_port else ""
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def _request(self, method: str, path: str, body: dict[str, Any] | None = None, seconds: float = 20) -> Any:
        """Ask the engine. It only takes so many requests in a minute, that many mails can use up: it is not down then."""
        for _ in range(BUSY_TRIES - 1):
            try:
                return await self._ask(method, path, body, seconds)
            except EngineBusy as err:
                await asyncio.sleep(min(err.retry or BUSY_WAIT, BUSY_WAIT_MAX))
        return await self._ask(method, path, body, seconds)

    async def _ask(self, method: str, path: str, body: dict[str, Any] | None, seconds: float) -> Any:
        try:
            async with self._session.request(
                method, f"{self._url}{path}", json=body, headers=self._headers, timeout=ClientTimeout(total=seconds)
            ) as response:
                if response.status in (401, 403):
                    raise EngineAuthError("unauthorized")
                data = await response.json(content_type=None)
                if response.status == 200:
                    return data
                retry = response.headers.get("Retry-After", "")
        except (ClientError, TimeoutError, ValueError) as err:
            raise EngineUnreachable(str(err) or type(err).__name__) from err
        data = data if isinstance(data, dict) else {}
        hint = data.get("hint") or {}
        needed = data.get("field") or hint.get("field")
        if needed and needed not in ("number", "carrier"):
            if not (known := field_named(str(needed))):
                raise EngineError("recipient-verification")  # to be done on the site of the carrier
            raise InputRequired(known, data.get("carrier") or hint.get("carrier"))
        if response.status == 400:
            raise InvalidNumber(str(data.get("error", "invalid")))
        wait = float(retry) if retry.isdigit() else None
        if wait is None and isinstance(hint.get("retryAfterMs"), (int, float)):
            wait = hint["retryAfterMs"] / 1000
        if response.status == 404:
            raise NotFound("not_found", wait)
        if response.status == 429 and not hint:
            raise EngineBusy("engine_busy", wait)  # with a hint, it is the carrier that limits the engine
        raise EngineError(str(hint.get("kind") or data.get("error") or response.status), wait)

    async def check(self) -> None:
        """The engine answers and accepts the token."""
        health = await self._request("GET", "/health")
        if not isinstance(health, dict) or not health.get("ok"):
            raise EngineUnreachable("health")
        await self.detect("1Z999AA10123456784")

    async def carriers(self) -> dict[str, dict[str, Any]]:
        """The catalog, cut down to what the integration uses."""
        data = await self._request("GET", "/v1/carriers", seconds=60)
        return {
            key: {
                "name": value.get("displayName", key),
                "color": value.get("color", ""),
                "url": value.get("trackingUrlTemplate", ""),
            }
            for key, value in data.items()
            if value.get("selectable", True)
        }

    async def detect(self, text: str) -> Detection:
        data = await self._request("POST", "/v1/detect", {"text": text[:16000]})
        carrier = data.get("carrier")
        return Detection(
            number=data.get("trackingNumber") or "",
            carrier=None if carrier in (None, "", "unknown") else carrier,
            sure=data.get("confidence") == "high",
            candidates=tuple(data.get("preferred") or ()) or tuple(data.get("candidates") or ()),
            from_link=data.get("source") == "link",
            url=data.get("trackingUrl") or "",
        )

    async def shop_links(self, links: list[tuple[str, str]], session: str = "") -> ShopLinks:
        """Ask our app which parcels these links, with their words, lead to. It never fails: a mail does not wait for it."""
        if not self._links_url or not links:
            return ShopLinks()
        body = {"links": [{"url": url, "words": words} for url, words in links], "session": session}
        try:
            async with self._session.post(self._links_url, json=body, timeout=ClientTimeout(total=45)) as response:
                if response.status != 200:
                    return ShopLinks()
                data = await response.json(content_type=None)
        except (ClientError, TimeoutError, ValueError):
            return ShopLinks()
        again = data.get("again") or {}
        return ShopLinks(
            tuple(
                Detection(
                    p["number"], None if p.get("carrier") in (None, "", "unknown") else p["carrier"], bool(p.get("sure")), (), True,
                    p.get("url") or "",
                )
                for p in data.get("parcels") or [] if p.get("number")
            ),
            again.get("url") or "", again.get("session") or "", True, tuple(data.get("opened") or ()),
        )

    async def reads_links(self) -> bool:
        """Is our app there to read the links of shops? No link is opened to know it."""
        if not self._links_url:
            return False
        try:
            async with self._session.post(self._links_url, json={"links": []}, timeout=ClientTimeout(total=5)) as response:
                return response.status == 200
        except (ClientError, TimeoutError):
            return False

    async def recognize(self, number: str) -> tuple[str | None, list[str]]:
        """Ask the possible carriers which one knows this number."""
        data = await self._request("POST", "/v1/recognize", {"number": number, "budgetMs": 60000}, seconds=80)
        return data.get("carrier"), list(data.get("choices") or [])

    async def track(self, number: str, carrier: str | None, language: str, extra: dict[str, str]) -> dict[str, Any]:
        body: dict[str, Any] = {"number": number, "language": language, "budgetMs": 90000}
        if carrier:
            body["carrier"] = carrier
        body.update({key: value for key, value in extra.items() if value})
        return await self._request("POST", "/v1/track", body, seconds=TRACK_SECONDS)
