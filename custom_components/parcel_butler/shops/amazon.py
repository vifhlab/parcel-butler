"""Amazon: the parcels of an account, read from the pages that its site shows to the customer.

Amazon has no interface for its customers' orders. The parsers and the reading of the pages are adapted from
ha-amazon-orders (https://github.com/LordHenry76/ha-amazon-orders), Copyright 2026 LordHenry76, MIT License.
The stops left and the photo of the delivery come from ha-amazon (https://github.com/ha-parcel-integrations/ha-amazon),
Copyright 2026 ha-amazon contributors, MIT License. See NOTICE.md.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
import json
import logging
import re
from typing import Any
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import aiohttp
from bs4 import BeautifulSoup, SoupStrainer, Tag

from ..const import DELIVERED, IN_TRANSIT, ORDERED, OUT_FOR_DELIVERY, READY, SHIPPED
from ..mail.items import join
from ..mail.parse import expected_in, written_day
from . import AMAZON, NAMES, ShopAsideError, ShopAuthError, ShopCaptchaError, ShopError, ShopParcel
from .amazon_auth import USER_AGENT, AmazonAuth

_LOGGER = logging.getLogger(__name__)

# The sites, and the language their pages are asked in.
SITES = {
    "amazon.fr": "fr-FR", "amazon.de": "de-DE", "amazon.it": "it-IT", "amazon.es": "es-ES", "amazon.co.uk": "en-GB",
    "amazon.com": "en-US", "amazon.ca": "en-CA", "amazon.com.be": "fr-BE", "amazon.nl": "nl-NL", "amazon.ie": "en-IE",
    "amazon.pl": "pl-PL", "amazon.se": "sv-SE", "amazon.com.tr": "tr-TR", "amazon.com.au": "en-AU",
    "amazon.com.mx": "es-MX", "amazon.com.br": "pt-BR", "amazon.in": "en-IN", "amazon.sg": "en-SG",
    "amazon.ae": "en-AE", "amazon.sa": "en-AE", "amazon.co.za": "en-ZA",
}  # not Japan, whose accounts sign in elsewhere
COUNTRIES = {
    "GB": "amazon.co.uk", "US": "amazon.com", "BE": "amazon.com.be", "TR": "amazon.com.tr", "AU": "amazon.com.au",
    "MX": "amazon.com.mx", "BR": "amazon.com.br", "ZA": "amazon.co.za",
}

ORDERS_PATH = "/your-orders/orders?timeFilter=last30"
TRACKING_PATH = "/progress-tracker/"
SIGN_IN_PATH = "/ap/signin"
MAX_LISTS = 5  # pages of the list of orders, of 10 orders each
MAX_NEAR = 3  # pages read more often, when a driver is near
MAX_TRIES = 3  # for a page that only a mail leads to: it may be of another account, or too old
MAX_PAGES = 20  # tracking pages per reading: the first one meets a month of finished parcels
PAUSE = 1.0  # seconds between two pages
MAX_REDIRECTS = 5
TIMEOUT = aiohttp.ClientTimeout(total=30)

# Amazon's codes for the state of a parcel, the same in every language. The others are not known yet.
NOT_SHIPPED = frozenset({"ORDER_PLACED", "ORDERED"})
STAGES = {
    "SHIPPED": SHIPPED, "IN_TRANSIT": IN_TRANSIT, "OUT_FOR_DELIVERY": OUT_FOR_DELIVERY, "DELIVERED": DELIVERED,
    "PICKED_UP": DELIVERED, "AVAILABLE_FOR_PICKUP": READY, "READY_FOR_PICKUP": READY,
}

_ORDER_ID = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
# While parsing, a filter sees the class attribute as one string: a plain string would have to equal all of it.
_ORDER_CARD = re.compile(r"(?:^|\s)js-order-card(?:\s|$)")
_TRACKING_LINK = re.compile(rf'href="[^"]*{TRACKING_PATH}')
_PAGES = re.compile(r"(?:^|\s)a-pagination(?:\s|$)")
_PAGE_STATE = re.compile(r'<script\b[^>]*\bdata-a-state="[^"]*page-state[^"]*"[^>]*>(.*?)</script>', re.S)
_CAPTCHA = ("/errors/validateCaptcha", "auth-captcha-image")
_SHIPMENT = re.compile(r"shipmentId(?:=|%3D)([A-Za-z0-9]+)")
_CARRIER_CUE = re.compile(
    r"^(?:exp[ée]di[ée]e? (?:avec|par|via)|livr[ée]e? par|livraison (?:par|avec|assur[ée]e par)|transporteur ?:|"
    r"shipped with|delivered by|delivery by|carrier ?:|versand (?:mit|durch)|zustellung durch|geliefert von|"
    r"enviado (?:con|por)|entrega (?:de|por)|entregado por|spedito con|consegna (?:da|di|con)|consegnato da)\s+", re.I
)
# What the map says while the driver is near. Only wordings seen on its sites: anything else is left out.
_STOPS = re.compile(
    r"(\d+) (?:stops? away|stopps? entfernt|livraisons? avant la vôtre)[.!]?|"
    r"(?:you(?:'re| are) the next stop|(?:du bist|sie sind) der nächste halt)[.!]?", re.I
)
_PHOTO = re.compile(r"(?:^|\s)(?:a-popover-)?pt-delivery-card-pod-popup")
PHOTO_WAIT = timedelta(hours=2)  # its photo may come after the news of the delivery
_TIME = re.compile(r"\b(\d{1,2})[:h](\d{2})\s*([ap]m)?\b", re.I)


class _GoneError(ShopError):
    """Amazon answers, and not with this page: asking again gives the same."""


def site_for(country: str | None) -> str:
    """The Amazon site of a country, or else the main one."""
    site = COUNTRIES.get(country or "", f"amazon.{(country or '').lower()}")
    return site if site in SITES else "amazon.com"


def shipment_in(url: str) -> str:
    """The identifier of the shipment in a tracking link, as in Amazon's mails."""
    return match[1] if (match := _SHIPMENT.search(url)) else ""


def _text(element: Tag | None) -> str:
    return "" if element is None else " ".join(element.get_text(" ").split())


def parse_orders(html: str, base_url: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """The list of orders: the number of each, and the tracking link and contents of its parcels."""
    if "your-orders-content-container" not in html:
        raise ShopError("the list of orders was not recognized")
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(class_=_ORDER_CARD))
    orders = []
    for card in soup.find_all(class_="js-order-card"):
        order = _ORDER_ID.search(_text(card.select_one(".yohtmlc-order-id")))
        if not order:
            continue
        parcels = []
        for box in card.select(".delivery-box"):
            link = box.select_one(f'a[href*="{TRACKING_PATH}"]')
            items = [_text(item) for item in box.select(".yohtmlc-product-title")]
            parcels.append((urljoin(base_url, str(link["href"])) if link else "", join([item for item in items if item])))
        orders.append((order[0], parcels))
    return orders


def misses_parcels(html: str, orders: list[tuple[str, list[tuple[str, str]]]]) -> bool:
    """The page leads to parcels, and none was found in it: its layout changed."""
    return bool(_TRACKING_LINK.search(html)) and not any(url for _, parcels in orders for url, _ in parcels)


def next_page(html: str, base_url: str) -> str:
    """The next page of the list of orders, if there is one."""
    soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(class_=_PAGES))
    link = soup.select_one("li.a-last a[href]")
    return urljoin(base_url, str(link["href"])) if link else ""


def _day(text: str, today: date) -> date | None:
    """A past day, written without its year."""
    if not (written := written_day(text)):
        return None
    for year in (today.year, today.year - 1):
        try:
            day = date(written[3] or year, written[2], written[1])
        except ValueError:
            continue
        if day <= today + timedelta(days=1):
            return day
    return None


def _events(page: Tag, zone: str, now: datetime) -> list[dict[str, Any]]:
    """The history: a day, then one row per event of that day."""
    events: list[dict[str, Any]] = []
    try:
        tz = ZoneInfo(zone)
    except (ValueError, OSError):
        return []
    day: date | None = None
    for element in page.select(
        ".tracking-event-date, .tracking-event-time, .tracking-event-message, .tracking-event-location"
    ):
        classes, text = element.get("class") or [], _text(element)
        if "tracking-event-date" in classes:
            day = _day(text, now.astimezone(tz).date())
        elif "tracking-event-time" in classes:
            when = None
            if day and (clock := _TIME.search(text)):
                hour = int(clock[1]) % 12 + 12 * (clock[3].lower() == "pm") if clock[3] else int(clock[1])
                if hour < 24 and int(clock[2]) < 60:
                    when = datetime(day.year, day.month, day.day, hour, int(clock[2]), tzinfo=tz).isoformat()
            events.append({"time": when, "text": "", "place": "", "stage": None})
        elif events and "tracking-event-message" in classes:
            events[-1]["text"] = text[:300]
        elif events:
            events[-1]["place"] = text.rstrip(" ,")[:120]
    return [e for e in events if e["text"]]


def _stops(state: dict[str, Any]) -> int | None:
    """How many stops the driver has left. Nothing else is read from the map, which also holds the address."""
    shown = state.get("mapTracking")
    said = shown.get("calloutMessage") if isinstance(shown, dict) else None
    match = _STOPS.fullmatch(" ".join(said.split()).replace("’", "'")) if isinstance(said, str) else None
    return int(match[1] or 0) if match else None


def _photo(html: str) -> str:
    """The photo of the delivery, that only Amazon's own drivers take."""
    if "pod-popup" not in html and "photoOnDelivery" not in html:
        return ""
    page = BeautifulSoup(html, "html.parser")
    boxes = [*page.find_all(class_=_PHOTO), *page.find_all(id=_PHOTO), *page.select('[data-oui-component="photoOnDelivery"]')]
    for image in (image for box in boxes for image in box.find_all("img")):
        for key in ("data-src", "src"):  # the first one is only filled in when the page shows it
            if (url := str(image.get(key) or "").strip()).startswith("https://"):
                return url
    return ""


def parse_tracking(html: str, now: datetime) -> tuple[ShopParcel, str]:
    """A "Track package" page, and Amazon's code for its state."""
    match = _PAGE_STATE.search(html)
    try:
        state = json.loads(match[1]) if match else None
    except ValueError:
        state = None
    if not isinstance(state, dict):
        raise ShopError("the tracking page was not recognized")

    def told(value: Any) -> str:
        return value if isinstance(value, str) else ""

    promise, progress = (v if isinstance(v := state.get(k), dict) else {} for k in ("promise", "progressTracker"))
    code = told(state.get("shortStatus")) or told(progress.get("lastReachedMilestone"))
    number = "" if code in NOT_SHIPPED else re.sub(r"\s", "", told(state.get("trackingId"))).upper()
    stage = ORDERED if code in NOT_SHIPPED else STAGES.get(code) or (SHIPPED if number else None)
    message = told(promise.get("promiseMessage"))
    page = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer(id="tracking-events-container"))
    header = _text(page.select_one(".tracking-event-carrier-header"))
    events = _events(page, told(state.get("timezone")) or "UTC", now)
    day = None if stage in (DELIVERED, None) else expected_in(f"arrive {message}", now.date())
    # The latest event: the page does not say which one is the delivery.
    ended = max((e["time"] for e in events if e["time"]), key=datetime.fromisoformat, default="") if stage == DELIVERED else ""
    own, photo = "amazon" in header.lower(), _photo(html) if stage == DELIVERED else ""
    recent = bool(ended) and now - datetime.fromisoformat(ended) < PHOTO_WAIT
    return ShopParcel(
        key=told(state.get("shipmentId")), shop=NAMES[AMAZON], number=number, order=told(state.get("orderId")),
        carrier_text=_CARRIER_CUE.sub("", header)[:60], own_delivery=own, stage=stage,
        done=stage == DELIVERED and bool(photo or not own or not recent), ended=ended,
        stops=_stops(state) if stage == OUT_FOR_DELIVERY else None, photo=photo,
        status=(events[0]["text"] if events else message)[:300],
        expected=day.isoformat() if day else None, events=events,
    ), code


class Amazon:
    """An account at Amazon, already signed in."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self._site = data["site"] if data["site"] in SITES else "amazon.com"
        self._base = f"https://www.{self._site}"
        self._token = data["token"]
        self._cookies: dict[str, str] = {}
        self.unknown: set[str] = set()
        """Codes that are not in STAGES yet, for the diagnostics."""
        self.odd = ""
        """What was not understood in the last list of orders, although the rest was read."""
        self.known: dict[str, tuple[str, str]] = {}
        """The parcels of this account still on their way: the page and the order of each shipment.
        Bought more than 30 days ago, they are no longer in the list."""
        self.mailed: dict[str, str] = {}
        """The parcels that only the mails know: the order of each shipment. They may be older than the list, or of another
        account."""
        self._tries: dict[str, int] = {}
        """How many times the page of each of these was not understood."""

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels of the last 30 days, without those in `done`. `session` must not keep cookies."""
        orders = await self._async_orders(session)
        found: list[ShopParcel] = []
        pages, failures = 0, dict[str, ShopError]()
        for order, parcels in orders:
            for url, contents in parcels:
                if not url or shipment_in(url) in done:
                    continue
                if pages >= MAX_PAGES:
                    return found  # the next reading goes on: by then, the finished ones are known
                pages += 1
                await asyncio.sleep(PAUSE)
                page = await self._async_page(session, url)
                try:
                    parcel, code = await asyncio.to_thread(parse_tracking, page, now)
                except ShopError as err:
                    failures[shipment_in(url)] = err
                    continue
                if code and code not in STAGES and code not in NOT_SHIPPED:
                    self.unknown.add(code[:40])
                found.append(replace(
                    parcel, key=parcel.key or shipment_in(url), order=order, alone=len(parcels) == 1, contents=contents,
                    url=url, order_url=f"{self._base}/your-orders/order-details?orderID={order}",
                ))
        if failures and not found:
            failure = next(iter(failures.values()))
            if len(failures) == 1 and not failures.keys() & self.known.keys():
                raise ShopAsideError(f"{failure}, for a single parcel") from failure
            raise failure
        listed = {shipment_in(url) for _, parcels in orders for url, _ in parcels}
        for shipment, (url, order) in self.known.items():
            if shipment in listed or shipment in done or not url.startswith(self._base + TRACKING_PATH):
                continue
            if pages >= MAX_PAGES:
                break
            pages += 1
            await asyncio.sleep(PAUSE)
            try:
                parcel, _ = await asyncio.to_thread(parse_tracking, await self._async_page(session, url), now)
            except (ShopAuthError, ShopCaptchaError):
                raise
            except ShopError:
                continue  # too old for Amazon too
            if parcel.key in ("", shipment):
                found.append(replace(parcel, key=shipment, order=order, url=url))
        for shipment, order in self.mailed.items():
            if shipment in listed or shipment in done or shipment in self.known or self._tries.get(shipment, 0) >= MAX_TRIES:
                continue
            if pages >= MAX_PAGES:
                break
            pages += 1
            await asyncio.sleep(PAUSE)
            if parcel := await self._async_mailed(session, shipment, order, now):
                found.append(parcel)
        return found

    async def _async_mailed(
        self, session: aiohttp.ClientSession, shipment: str, order: str, now: datetime
    ) -> ShopParcel | None:
        """A parcel that a mail told about. Nothing is wrong with the account if its page cannot be read."""
        url = f"{self._base}{TRACKING_PATH}package?orderId={order}&packageIndex=0&shipmentId={shipment}"
        try:
            page = await self._async_page(session, url)
        except ShopCaptchaError:
            raise
        except (ShopAuthError, _GoneError):
            page = ""  # the list was just read: it is this page that is refused, as for the parcel of someone else
        except ShopError:
            return None  # no answer: another time
        try:
            parcel, code = await asyncio.to_thread(parse_tracking, page, now)
        except ShopError:
            parcel, code = None, ""
        if code and code not in STAGES and code not in NOT_SHIPPED:
            self.unknown.add(code[:40])
        if not parcel or parcel.key != shipment:
            self._tries[shipment] = self._tries.get(shipment, 0) + 1
            return None
        return replace(
            parcel, key=shipment, order=order, url=url, order_url=f"{self._base}/your-orders/order-details?orderID={order}",
        )

    def is_here(self, url: str) -> bool:
        """Whether this link is one of this site."""
        return url.startswith(f"{self._base}/")

    async def async_follow(
        self, session: aiohttp.ClientSession, near: Mapping[str, tuple[str, str]], now: datetime
    ) -> list[ShopParcel]:
        """Only the pages of the parcels whose driver is near, by shipment: their address and their order."""
        found = []
        for shipment, (url, order) in list(near.items())[:MAX_NEAR]:
            if not url.startswith(self._base + TRACKING_PATH):
                continue
            await asyncio.sleep(PAUSE)
            parcel, _ = await asyncio.to_thread(parse_tracking, await self._async_page(session, url), now)
            if parcel.key in ("", shipment):
                found.append(replace(parcel, key=shipment, order=order, url=url))
        return found

    async def _async_orders(self, session: aiohttp.ClientSession) -> list[tuple[str, list[tuple[str, str]]]]:
        """The orders of the last 30 days, on every page of the list."""
        orders: dict[str, list[tuple[str, str]]] = {}
        self.odd = ""
        url, read = self._base + ORDERS_PATH, set[str]()
        while url and url not in read and len(read) < MAX_LISTS:
            if read:
                await asyncio.sleep(PAUSE)
            read.add(url)
            try:
                html = await self._async_page(session, url)
                listed = await asyncio.to_thread(parse_orders, html, self._base)
                if misses_parcels(html, listed):
                    self.odd = "the parcels in the list of orders were not recognized"
                orders |= listed
            except (ShopAuthError, ShopCaptchaError):
                raise
            except ShopError:
                if not orders:
                    raise
                break  # the first pages still count
            url = await asyncio.to_thread(next_page, html, self._base)
        return list(orders.items())

    async def _async_page(self, session: aiohttp.ClientSession, url: str) -> str:
        """A page for signed-in customers. The session is renewed once if Amazon asks to sign in."""
        for _ in range(2):
            if not self._cookies:
                self._cookies = await AmazonAuth(session).async_get_cookies(self._token, self._site)
            if (html := await self._async_fetch(session, url)) is not None:
                if any(mark in html for mark in _CAPTCHA):
                    raise ShopCaptchaError("Amazon asks for a CAPTCHA")
                return html
            self._cookies = {}
        raise ShopAuthError("Amazon asks to sign in, even with a renewed session")

    async def _async_fetch(self, session: aiohttp.ClientSession, url: str) -> str | None:
        """None: Amazon asks to sign in. Redirects are followed here, so that the cookies never leave its site."""
        language = SITES[self._site]
        headers = {
            "User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": f"{language},{language[:2]};q=0.9",
            "Cookie": "; ".join(f"{k}={v}" for k, v in self._cookies.items()),
        }
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            if f"{parts.scheme}://{parts.netloc}" != self._base:
                raise _GoneError("Amazon leads to another site")
            if parts.path.startswith(SIGN_IN_PATH):
                return None
            try:
                async with session.get(url, headers=headers, allow_redirects=False, timeout=TIMEOUT) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.headers.get("Location", ""))
                        continue
                    if response.status in (404, 410):
                        raise _GoneError(f"Amazon answered HTTP {response.status}")
                    if response.status != 200:
                        raise ShopError(f"Amazon answered HTTP {response.status}")
                    return await response.text()
            except (aiohttp.ClientError, TimeoutError) as err:
                raise ShopError(f"Amazon does not answer: {type(err).__name__}") from err
        raise ShopError("too many redirects")

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        """Remove our device from the account."""
        await AmazonAuth(session).async_deregister(self._token, self._site)
