"""The core: reads mailboxes, tracks parcels, reports changes."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import partial
import logging
import math
import re
import time
from typing import Any
from urllib.parse import urlencode

import aiohttp

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_PORT, __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACCOUNTS,
    BROWSER_CARRIERS,
    CARRIER_NAMES,
    CONF_BROWSER,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_ENGINE_APP,
    CONF_ENGINE_TOKEN,
    CONF_ENGINE_URL,
    CONF_FOLDERS,
    CONF_KEEP_DAYS,
    CONF_GIFT_HIDE_SHOP,
    CONF_GIFT_MODE,
    CONF_KEEP_UNCONFIRMED,
    CONF_LOG_IGNORED,
    CONF_LOOKBACK_DAYS,
    CONF_SHOW_ORDERED,
    CONF_SHOW_UNNUMBERED,
    CONF_POSTAL_UNION,
    CONF_POSTCODE,
    CONF_PROVIDER,
    CONF_SCAN_MINUTES,
    CONF_SHOP,
    CONF_SITE,
    CONF_TENANT,
    CONF_TOKEN,
    DEFAULT_KEEP_DAYS,
    DEFAULT_GIFT_HIDE_SHOP,
    DEFAULT_GIFT_MODE,
    DEFAULT_KEEP_UNCONFIRMED,
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SCAN_MINUTES,
    DEFAULT_SHOW_ORDERED,
    DEFAULT_SHOW_UNNUMBERED,
    DELIVERED,
    DOMAIN,
    EVENT_PARCEL,
    FINAL,
    ISSUES_URL,
    ORDERED,
    OUT_FOR_DELIVERY,
    PENDING,
    PROBLEMS,
    RANK,
    READY,
    REGISTERED,
    SHIPPED,
    SHOP_LINKS_PORT,
    SUBENTRY_MAILBOX,
    SUBENTRY_NOTIFICATION,
    UNSET_LOG_IGNORED,
)
from . import dhl
from .answers import combine, details, opening
from .engine import (
    Detection,
    Engine,
    EngineAuthError,
    EngineError,
    EngineUnreachable,
    InputRequired,
    InvalidNumber,
    NotFound,
    ShopLinks,
    field_named,
)
from .health import ONLINE, Health
from .ignored import ignored_mails
from .mail.imap import Account, MailAuthError, MailError, MailFolderError, Scan, scan, trashed
from .mail.items import shorten
from .mail.parse import CANCELLED, LABEL, LINK, PATTERN, SCHEMA, Mail, Reading, carrier_named, is_shared_page, read_mail, why_ignored
from .mail.codes import without_code
from .mail.providers import PROVIDERS, mail_url, usernames
from .microsoft import Microsoft
from .notices import Notices
from .parcels import MAX_EVENTS, Parcel, article_mark, beside, fingerprint, interval, order_mark, references, same_article, same_order, whole
from .photos import Photos, async_download
from .shops import (
    AIRMEE,
    AMAZON,
    DHL,
    INPOST,
    INSTABOX,
    NAMES,
    POSTNL,
    SWISS_POST,
    VINTED_GO,
    ShopAsideError,
    ShopAuthError,
    ShopCaptchaError,
    ShopError,
    ShopParcel,
)
from .shops.airmee import Airmee
from .shops.amazon import Amazon, shipment_in
from .shops.dhl_account import DhlAccount
from .shops.inpost import InPost
from .shops.instabox import Instabox
from .shops.postnl import PostNL
from .shops.swiss_post import SwissPost
from .shops.vinted_go import VintedGo
from .signin import SignInAuthError, SignInError, is_fresh
from .times import day_of, parse

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 5
SEEN_MAX = 3000
IGNORED_MAX = 1000
NOT_FOUND_DAYS = 45
PICKUP_DAYS = 15  # how long a pickup point may keep a parcel
ASIDE_DAYS = 90  # how long a parcel that the settings leave out can come back, by changing them
ORDER_DAYS = 30  # how long an order is waited for, after its day or else its last news
RETRY = timedelta(minutes=30)
AT_ONCE = 3  # carriers asked at the same time, each about one parcel after the other
SHOP_EVERY = 30 * 60  # seconds between two readings of an account at a shop: as few requests as is useful
SHOP_NEAR = 10 * 60  # the same, only for the parcels whose driver is near
SHOP_AT_ONCE = 5 * 60  # the same, when the user asks for it
SHOP_CAPTCHA = 6 * 3600  # how long a shop that asks for a CAPTCHA is left alone
SHOP_DONE_MAX = 300
SETTLE_TIMEOUT = 20  # seconds: a change of settings waits for the account being read
MAIL_AHEAD = timedelta(hours=1)  # how long a mail may know more than an account
FINISH_EVERY = 6 * 3600  # seconds between two questions about the end of a delivered parcel, for a day
DELIVERY_DAY_TIMEOUT = 30  # seconds: accounts and mails wait for this answer
SHOP_LINK_TRIES = 8  # then the link is given up: after about 9 days
RECENT = timedelta(days=10)  # a parcel with news since then should still be known where it was
# What the engine says when a carrier answered, but not as expected, and when it may only be out of reach.
CHANGED = frozenset({"schema", "challenge"})
OUT_OF_REACH = frozenset({"transport", "maintenance", "budget"})
UNAVAILABLE = frozenset({"carrier_unavailable", "browser_needed"})
FROM_MAILS = frozenset({"subject", "mail_url", "mail_trashed", "order_url"})  # of a summary, only given on request
MAX_NAME = 160  # a list of articles can be long
# Chronopost gives its hours after the day: 2027-01-06 08:00–13:00.
_HOURS = re.compile(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)\s*[-–]\s*(\d\d:\d\d)")


class Outdated(Exception):
    """The carrier's answer is about what the parcel no longer is."""


@dataclass
class Mailbox:
    """The state of a mailbox."""

    subentry: ConfigSubentry
    last_scan: datetime | None = None
    error: str = ""
    found: int = 0
    again: bool = False
    """Read the mails again, even those already read."""
    link_token: dict[str, Any] | None = None
    """To ask Microsoft for the address of a mail. Empty if the user has not allowed it, None before it is asked."""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def name(self) -> str:
        """For the logs, which get shared: its title is the address of the user."""
        return PROVIDERS[self.subentry.data[CONF_PROVIDER]].name

    def told(self, err: Exception) -> str:
        """What its server says, without the address nor the username."""
        text, data = str(err), self.subentry.data
        for own in filter(None, (data[CONF_EMAIL], data.get("username"))):
            text = re.sub(re.escape(own), "…", text, flags=re.IGNORECASE)
        return text


@dataclass
class ShopAccount:
    """The state of an account at a shop or a carrier."""

    subentry: ConfigSubentry
    client: Client
    data: Mapping[str, Any]
    """As they were at the start: the subentry itself changes when the user signs in again."""
    last_scan: datetime | None = None
    error: str = ""
    found: int = 0
    next_read: float = 0
    """On the monotonic clock."""
    last_try: float | None = None
    """The same, for the last time the account was asked, whatever it answered."""

    @property
    def name(self) -> str:
        """For the logs and the public reports: its title has the address or the phone number of the user."""
        name, site = NAMES[self.data[CONF_SHOP]], self.data.get(CONF_SITE)
        return f"{name} ({site})" if site else name


@dataclass(frozen=True)
class Found:
    number: str
    carrier: str | None
    choices: tuple[str, ...]
    url: str = ""


type Client = Amazon | VintedGo | DhlAccount | InPost | PostNL | SwissPost | Airmee | Instabox
type ParcelButlerEntry = ConfigEntry[Manager]


def account_from(data: dict[str, Any], access_token: str = "") -> Account:
    """The settings of a mailbox, ready to read it."""
    return Account(
        server=data["server"],
        port=data.get(CONF_PORT, 993),
        usernames=[data["username"]] if data.get("username") else usernames(data[CONF_PROVIDER], data[CONF_EMAIL]),
        password=data.get(CONF_PASSWORD, ""),
        access_token=access_token,
        folders=list(data.get(CONF_FOLDERS) or ["INBOX"]),
    )


def shop_client(data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> Client:
    if data[CONF_SHOP] == AMAZON:
        return Amazon(data)
    clients = {
        VINTED_GO: VintedGo, DHL: DhlAccount, INPOST: InPost, POSTNL: PostNL, SWISS_POST: SwissPost, AIRMEE: Airmee,
        INSTABOX: Instabox,
    }
    return clients[data[CONF_SHOP]](data, keep)


@asynccontextmanager
async def shop_session(hass: HomeAssistant) -> AsyncIterator[aiohttp.ClientSession]:
    """A session for a shop alone, that keeps no cookie by itself."""
    session = async_create_clientsession(hass, auto_cleanup=False, cookie_jar=aiohttp.DummyCookieJar())
    try:
        yield session
    finally:
        session.detach()


async def async_sign_out(hass: HomeAssistant, data: Mapping[str, Any], client: Client | None = None) -> None:
    """Withdraw our access to an account that was removed, as far as the shop allows it."""
    try:
        async with shop_session(hass) as session:
            await (client or shop_client(data)).async_sign_out(session)
    except ShopError as err:
        _LOGGER.warning("Could not sign out of %s, you can do it in your account: %s", data[CONF_SHOP], err)


class Manager:
    """One instance per installation."""

    def __init__(self, hass: HomeAssistant, entry: ParcelButlerEntry, version: str = "") -> None:
        self.hass = hass
        self.version = version
        self.entry = entry
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.parcels: dict[str, Parcel] = {}
        self.carriers: dict[str, dict[str, Any]] = {}
        self.engine_ok = True
        self.engine_error = ""
        """Why it does not answer, for the diagnostics."""
        self.mailboxes = {
            s.subentry_id: Mailbox(s) for s in entry.subentries.values() if s.subentry_type == SUBENTRY_MAILBOX
        }
        self.accounts = {
            s.subentry_id: ShopAccount(s, shop_client(dict(s.data), partial(self._keep_shop_token, s.subentry_id)), s.data)
            for s in entry.subentries.values() if s.subentry_type in ACCOUNTS
        }
        self.notices = Notices(self, (s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_NOTIFICATION))
        self._shop_done: dict[str, list[str]] = {}
        """Per account, the parcels with nothing more to expect from the shop."""
        self._settings = {**entry.data, **entry.options}
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.photos = Photos(hass, entry.entry_id)
        self._cursors: dict[str, dict[str, dict[str, int]]] = {}
        self.health: dict[str, Health] = {}
        """Of each mailbox and account, by subentry, and of each carrier, by `carrier_` and its identifier."""
        self._online: datetime | None = None
        """When a source last answered, whichever it is."""
        self.links: Counter[str] = Counter()
        """What the links in the mails of shops gave, for the diagnostics: numbers only, no address."""
        self._seen: dict[str, None] = {}
        self._ignored: dict[str, None] = {}
        self._redone: dict[str, tuple[str, str | None]] = {}
        """While mails are read again: where each parcel concerned was, and when it was delivered."""
        self._confirmed: set[str] = set()
        """The parcels that a mail of this reading is about."""
        self._addresses: dict[str, str] = {}
        """The address each mailbox had when it was last read."""
        self._held: dict[str, bool] | None = None
        """While a mailbox is read: the parcels to announce at the end, and whether each one is new."""
        self._unsubs: list[CALLBACK_TYPE] = []
        self._leaving = False
        """About to be replaced: nothing new is started."""
        self._stopped = False
        """Replaced: what is still running must not write nor announce anything."""
        self._at_shop = asyncio.Lock()
        """While an account is read."""
        self._tracking = asyncio.Lock()
        self._reading = asyncio.Lock()
        self._ask_again = False
        self.browser_url = ""
        """The browser app, while it runs and the engine knows it."""
        self.app_versions: dict[str, str] | None = None
        """Our apps that are installed. None until the Supervisor has told, and with an engine run by the user."""
        self.watch: Any = None
        """Looks at the apps, when there is a Supervisor."""
        self._linked = False
        """The engine knows the browser."""
        self._engine_down = False
        """The engine app is missing or stopped, which the user is told: that is why it does not answer."""
        self.engine = self._engine()

    def _engine(self) -> Engine:
        return Engine(
            async_get_clientsession(self.hass), self._settings[CONF_ENGINE_URL], self._settings.get(CONF_ENGINE_TOKEN, ""),
            SHOP_LINKS_PORT if self._settings.get(CONF_ENGINE_APP) else 0,
        )

    # --- Lifecycle ---

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.parcels = {p["id"]: Parcel.load(p) for p in data.get("parcels", [])}
        self._cursors = data.get("cursors", {})
        self.notices.load(data.get("notices", {}))
        self.links = Counter(data.get("links", {}))
        self._seen = dict.fromkeys(data.get("seen", []))
        self._ignored = dict.fromkeys(data.get("ignored", []))
        self.carriers = data.get("carriers", {})
        for parcel in self.parcels.values():
            if parcel.followed and parcel.followed not in self.accounts and parcel.followed not in NAMES.values():
                parcel.followed, parcel.next_check = "", None  # by the account of a carrier, removed since
        # Turned on since, they may find what no carrier knew.
        self._linked = data.get("last_resorts", {}).get(CONF_BROWSER, False)
        self._ask_again = any(self._last_resorts[k] and not v for k, v in data.get("last_resorts", {}).items() if k in self._last_resorts)
        for parcel in self.parcels.values():
            if parcel.told_more and parcel.told_by not in self.accounts:
                parcel.told_more, parcel.told_by = {}, ""  # nobody tells it any more
            if parcel.stops is not None and not {parcel.account, parcel.followed} & self.accounts.keys():
                parcel.stops = None
            if parcel.needs not in ("", "number", "carrier"):
                parcel.needs = field_named(parcel.needs)  # kept as the carrier had worded it, until 0.4.0-beta.2
        self._addresses = data.get("addresses", {})
        self._shop_done = {k: v for k, v in data.get("shop_done", {}).items() if k in self.accounts}
        known = {k: Health.load(v) for k, v in data["health"].items()} if "health" in data else self._worked_before()
        self.health = {
            k: v for k, v in known.items() if k in self.mailboxes or k in self.accounts or k.startswith("carrier_")
        }
        if data.get("postcode") != (postcode := self._settings.get(CONF_POSTCODE, "")) and postcode:
            # Entered in the settings since: the answer to the carriers that asked for it.
            for parcel in self.parcels.values():
                if parcel.needs == "postcode" and not parcel.extra.get("postcode"):
                    parcel.needs, parcel.next_check = "", None
        for domain, issue in list(ir.async_get(self.hass).issues):
            about = issue.rsplit("_", 1)[-1]
            if domain == DOMAIN and (
                (issue.startswith("mailbox_") and about not in self.mailboxes)
                or (issue.startswith("shop_") and about not in self.accounts)
                or (issue.startswith("notification_") and about not in self.notices.subentries)
            ):
                ir.async_delete_issue(self.hass, DOMAIN, issue)  # about a mailbox or an account that was removed

    def _worked_before(self) -> dict[str, Health]:
        """The sources that already gave something, before 0.4.0-beta.5 kept count of it."""
        parcels = self.parcels.values()
        worked = {*self._cursors, *(k for k, done in self._shop_done.items() if done)}
        worked |= {key for p in parcels for key in (p.account, p.followed, p.told_by) if key in self.accounts}
        worked |= {f"carrier_{p.carrier}" for p in parcels if p.carrier and p.events and not p.followed}
        return {key: Health(worked=True) for key in worked}

    @property
    def _last_resorts(self) -> dict[str, bool]:
        settings = self._settings
        return {CONF_BROWSER: self._linked, CONF_POSTAL_UNION: bool(settings.get(CONF_POSTAL_UNION, True))}

    @callback
    def async_start(self) -> None:
        minutes = int(self._settings.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES))
        self._unsubs = [
            async_track_time_interval(self.hass, self._async_track_tick, timedelta(minutes=1)),
            async_track_time_interval(self.hass, self._async_scan_tick, timedelta(minutes=minutes)),
            async_track_time_interval(self.hass, self.notices.async_tick, timedelta(minutes=1)),
            async_track_time_change(self.hass, self._async_new_day, hour=0, minute=0, second=0),
        ]
        self.entry.async_create_background_task(self.hass, self._async_first_run(), f"{DOMAIN}_first_run")

    async def async_settle(self) -> None:
        """Before stopping: let an account be read to the end. The access that it renews would be lost for the next one."""
        self._leaving = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        with suppress(TimeoutError):
            async with asyncio.timeout(SETTLE_TIMEOUT), self._at_shop:
                pass

    async def async_stop(self) -> None:
        await self.async_settle()
        self._undo_start_over()
        if self._held:
            self._announce_held()  # these mails are not read again
        self._stopped = True
        await self._store.async_save(self._data())

    async def _async_first_run(self) -> None:
        await self._async_load_carriers()
        await self.async_scan()
        await self.async_track_due()

    async def _async_load_carriers(self) -> None:
        try:
            self.carriers = await self.engine.carriers()
            self._engine_state(True)
        except EngineError as err:
            self._engine_state(False, err)

    @callback
    def _async_new_day(self, _: datetime) -> None:
        """What is expected today changes at midnight, even without any news."""
        async_dispatcher_send(self.hass, self.signal)

    async def _async_track_tick(self, _: datetime) -> None:
        if not self.engine_ok or not self.carriers:
            await self._async_load_carriers()  # without any parcel to ask about, nothing else would tell that it is back
        await self.photos.async_tidy(p.id for p in self.parcels.values() if p.photo)
        if not self._reading.locked():
            await self._async_near()
        if not self._tracking.locked():
            await self.async_track_due()

    async def _async_scan_tick(self, _: datetime) -> None:
        if not self._reading.locked():
            await self.async_scan()

    def _data(self) -> dict[str, Any]:
        return {
            "parcels": [p.dump() for p in self.parcels.values()],
            "cursors": self._cursors,
            "links": dict(self.links),
            "seen": list(self._seen)[-SEEN_MAX:],
            "ignored": list(self._ignored)[-IGNORED_MAX:],
            "carriers": self.carriers,
            "addresses": self._addresses,
            "shop_done": self._shop_done,
            "health": {key: health.dump() for key, health in self.health.items()},
            "postcode": self._settings.get(CONF_POSTCODE, ""),
            "last_resorts": self._last_resorts,
            "notices": self.notices.waiting,
        }

    @property
    def busy(self) -> bool:
        """Mails or accounts are being read."""
        return self._reading.locked()

    @callback
    def async_save_soon(self) -> None:
        if not self._stopped:
            self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def _changed(self) -> None:
        if self._stopped:
            return
        self.async_save_soon()
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def _engine_state(self, ok: bool, err: EngineError | None = None) -> None:
        self.engine_error = err.code if err else ""
        if ok:
            ir.async_delete_issue(self.hass, DOMAIN, "engine_unreachable")
        elif not self._engine_down:
            if self.engine_ok:
                _LOGGER.warning("The tracking engine does not answer: %s", err)
            ir.async_create_issue(
                self.hass, DOMAIN, "engine_unreachable", is_fixable=False, severity=ir.IssueSeverity.ERROR,
                translation_key="engine_unreachable", translation_placeholders={"url": self._settings[CONF_ENGINE_URL]},
            )
        if ok != self.engine_ok:
            self.engine_ok = ok
            async_dispatcher_send(self.hass, self.signal)

    # --- The apps ---

    @callback
    def async_set_apps(self, *, versions: dict[str, str], browser_url: str, linked: bool, engine_down: bool) -> None:
        """What the Supervisor says of our apps."""
        before = self.missing_apps
        if linked and not self._linked:
            self._ask_again = True  # it may find what no carrier knew
        if linked != self._linked:
            self.async_save_soon()
        self.app_versions, self.browser_url, self._linked, self._engine_down = versions, browser_url, linked, engine_down
        if engine_down:
            ir.async_delete_issue(self.hass, DOMAIN, "engine_unreachable")  # the reason is told instead
        if self.missing_apps != before:
            async_dispatcher_send(self.hass, self.signal)

    @property
    def missing_apps(self) -> list[str]:
        """The apps that are needed and not installed: the engine always is, the browser for some parcels."""
        if self.app_versions is None:
            return []
        needed = ["engine", *(["browser"] if self.browser_carriers else [])]
        return [key for key in needed if key not in self.app_versions]

    @property
    def browser_carriers(self) -> str:
        """The carriers of the parcels that wait for a browser."""
        waiting = {p.carrier for p in self.parcels.values() if p.error == "browser_needed" and not p.final}
        return ", ".join(sorted(self.carrier_name(carrier) for carrier in waiting))

    # --- Sources that break ---

    @callback
    def _worked(self, key: str) -> None:
        """A source answered, and was understood."""
        self._online = dt_util.utcnow()
        health = self.health.setdefault(key, Health())
        if not health.worked or health.failures:
            self.async_save_soon()
        health.succeed()
        self._withdraw(key)

    @callback
    def _withdraw(self, key: str) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, self._broken_issue(key))

    def _broken_issue(self, key: str) -> str:
        return f"{'mailbox' if key in self.mailboxes else 'shop' if key in self.accounts else 'carrier'}_broken_{key}"

    @callback
    def _failed(self, key: str, reason: str, answered: bool) -> None:
        """A source could not be read. Once it lasts, say it: nothing else would tell it from a source without any parcel.

        `answered`: its site did, so that the connection is not to blame.
        """
        if self._stopped:
            return
        now, health = dt_util.utcnow(), self.health.setdefault(key, Health())
        health.fail(now, reason)
        self._store.async_delay_save(self._data, SAVE_DELAY)
        if not health.broken(now) or not (answered or (self._online and now - self._online < ONLINE)):
            return
        if box := self.mailboxes.get(key):
            kind, title = "mailbox", box.subentry.title
            about = box.name
        elif account := self.accounts.get(key):
            kind, title = "shop", account.subentry.title
            about = account.name
        else:
            kind = "carrier"
            title = about = self.carrier_name(key.removeprefix("carrier_"))
        # The report is public, and logs get shared: neither the address of the mailbox nor the name of the account goes there.
        report = {
            "template": "bug.yml", "title": f"{about} can no longer be read", "version": self.version, "homeassistant": HA_VERSION,
            "problem": f"{about} has not been read since {health.since[:10]}: {reason}",
        }
        if ir.async_get(self.hass).async_get_issue(DOMAIN, self._broken_issue(key)) is None:
            _LOGGER.warning("%s has not been read since %s: %s", about, health.since, reason)
        ir.async_create_issue(
            self.hass, DOMAIN, self._broken_issue(key), is_fixable=False, severity=ir.IssueSeverity.WARNING,
            translation_key=f"{kind}_broken",
            translation_placeholders={
                "source": title, "since": f"{dt_util.as_local(datetime.fromisoformat(health.since)):%Y-%m-%d %H:%M}",
                "reason": reason, "report": f"{ISSUES_URL}/new?{urlencode(report)}",
                "known": f"{ISSUES_URL}?{urlencode({'q': f'is:issue {about}'})}",
            },
        )

    @callback
    def _set_aside(self, key: str) -> None:
        """Another repair already says what is wrong with this source."""
        if key in self.health:
            self.health[key].reset()
        self._withdraw(key)

    @callback
    def _forget_carriers(self) -> None:
        """A carrier with no parcel to ask about is not asked any more: its alert would stay for ever."""
        asked = {f"carrier_{p.carrier}" for p in self.parcels.values() if p.number and not p.final and not p.followed}
        for key, health in self.health.items():
            if health.failures and key.startswith("carrier_") and key not in asked:
                health.reset()
                self._withdraw(key)

    def _odd_list(self, account: ShopAccount, parcels: list[ShopParcel], now: datetime) -> str:
        """What is wrong with an account that was read, although nothing failed. Empty: nothing."""
        key, done = account.subentry.subentry_id, self._shop_done.get(account.subentry.subentry_id, [])
        if odd := getattr(account.client, "odd", ""):
            return odd
        if len(parcels) > 1 and all(p.stage is None and not p.done for p in parcels):
            return "no parcel has a state that is known"
        if not parcels and any(
            key in (p.account, p.told_by) and not p.final and self._has_news(p, now) and not {p.shipment, p.number} & {*done}
            for p in self.parcels.values()
        ):
            return "the list is empty, although a parcel is on its way"
        return ""

    @staticmethod
    def _has_news(parcel: Parcel, now: datetime) -> bool:
        last = max(filter(None, map(parse, (parcel.updated, parcel.mail_date))), default=None)
        return bool(last) and now - last < RECENT

    # --- Reading mailboxes ---

    async def async_scan(self, asked: bool = False) -> None:
        """Read every mailbox, then every account at a shop, one after the other. `asked`: by the user, now."""
        async with self._reading:
            for box in self.mailboxes.values():
                if self._leaving:
                    return
                try:
                    await self._async_scan_box(box)
                except Exception as err:  # one broken mailbox must not stop the others
                    if box.error != "unknown":
                        _LOGGER.exception("Could not read %s", box.name)
                    box.error = "unknown"
                    self._failed(box.subentry.subentry_id, type(err).__name__, True)
                async_dispatcher_send(self.hass, self.signal)
            for account in self.accounts.values():
                if self._leaving:
                    return
                try:
                    await self._async_scan_shop(account, asked)
                except Exception as err:
                    if account.error != "unknown":
                        _LOGGER.exception("Could not read %s", account.name)
                    account.error = "unknown"
                    self._failed(account.subentry.subentry_id, type(err).__name__, True)
                async_dispatcher_send(self.hass, self.signal)

    def _near(self, account: ShopAccount) -> dict[str, tuple[str, str]]:
        """The parcels of an account whose driver counts the stops left."""
        return {
            p.shipment: (p.url, p.order) for p in self.parcels.values()
            if p.account == account.subentry.subentry_id and p.stops is not None and p.stage == OUT_FOR_DELIVERY
        }

    async def _async_near(self) -> None:
        """Follow the driver more closely, for the parcels that he is about to bring and no other."""
        async with self._reading:
            for account in self.accounts.values():
                if self._leaving or not isinstance(account.client, Amazon) or account.error or not (near := self._near(account)):
                    continue
                if account.last_try is not None and time.monotonic() - account.last_try < SHOP_NEAR - 30:
                    continue
                try:
                    await self._async_scan_shop(account, False, near)
                except Exception:
                    _LOGGER.exception("Could not read %s", account.name)
                    account.error = "unknown"

    @callback
    def _forget_stops(self, account: str) -> None:
        """Nobody tells them any more."""
        for parcel in self.parcels.values():
            if account in (parcel.account, parcel.followed):
                parcel.stops = None

    async def _async_photo(self, told: ShopParcel) -> None:
        """Keep the photo of the delivery, before it is announced: its address does not live long."""
        parcel = self._known(told.number) or self._shop_twin(told) if told.photo else None
        if not parcel or parcel.photo:
            return
        async with shop_session(self.hass) as session:
            if photo := await async_download(session, told.photo):
                await self.photos.async_save(parcel.id, photo)
                parcel.photo = True

    async def _async_access_token(self, box: Mailbox) -> str:
        data = box.subentry.data
        if CONF_TOKEN not in data:
            return ""
        if CONF_CLIENT_SECRET in data:
            raise SignInAuthError("signing in with Google was removed, an app password is needed")
        session = async_get_clientsession(self.hass)
        microsoft = Microsoft(session, data[CONF_CLIENT_ID], data.get(CONF_TENANT, "common"))
        token = await microsoft.refresh(data[CONF_TOKEN])
        self._keep_token(box, token)
        return token["access_token"]

    @callback
    def _keep_token(self, box: Mailbox, token: dict[str, Any]) -> None:
        """Microsoft rotates the refresh token: the old one eventually stops working."""
        if token != box.subentry.data[CONF_TOKEN]:
            self.hass.config_entries.async_update_subentry(
                self.entry, box.subentry, data={**box.subentry.data, CONF_TOKEN: token}
            )
            box.subentry = self.entry.subentries[box.subentry.subentry_id]

    async def _async_scan_box(self, box: Mailbox) -> None:
        self._held = {}
        try:
            await self._async_scan_folders(box)
        finally:
            self._announce_held()

    @callback
    def _announce_held(self) -> None:
        held, self._held = self._held or {}, None
        for key, new in held.items():
            # Brought back by its mails, read again, although the account said that it was delivered: about to be dropped.
            if (parcel := self.parcels.get(key)) and (parcel.number or parcel.final or not self._shop_finished(parcel.url)):
                self._announce(parcel, new)

    @callback
    def _announce(self, parcel: Parcel, new: bool) -> None:
        """Say where a parcel is after a reading, and not each step it went through before."""
        now = dt_util.utcnow()
        if parcel.final and self._expired(parcel, now):
            return
        kind = self._kind(parcel)
        if new and not parcel.final:
            if parcel.number and (parse(parcel.mail_date) or now) < now - self._keep:
                parcel.quiet = True
                return
            if parcel.stage != ORDERED:
                self._event("added" if parcel.number else "number_missing", parcel)
            if kind == "status_changed":
                return
        self._event(kind, parcel)

    @callback
    def _tell(self, parcel: Parcel, new: bool = False) -> None:
        """A mail brings something to announce."""
        if self._held is None:
            self._announce(parcel, new)
        else:
            self._held[parcel.id] = new or self._held.get(parcel.id, False)

    async def _async_scan_folders(self, box: Mailbox) -> None:
        key = box.subentry.subentry_id
        issue, folder_issue = f"mailbox_auth_{key}", f"mailbox_folder_{key}"
        address = box.subentry.data[CONF_EMAIL]
        if self._addresses.setdefault(key, address) != address:
            # Another mailbox now: where the reading of the former one stopped means nothing here.
            self._addresses[key] = address
            self._cursors.pop(key, None)
        lookback = int(self._settings.get(CONF_LOOKBACK_DAYS, DEFAULT_LOOKBACK_DAYS))
        since = (dt_util.now() - timedelta(days=lookback)).date()
        while True:
            cursors = self._cursors.get(key, {})
            try:
                account = account_from(dict(box.subentry.data), await self._async_access_token(box))
                scans = await self.hass.async_add_executor_job(scan, account, cursors, since)
            except (MailAuthError, SignInAuthError) as err:
                if box.error != "auth":
                    _LOGGER.warning("%s refuses the sign-in: %s", box.name, box.told(err))
                box.error = "auth"
                self._set_aside(key)
                ir.async_create_issue(
                    self.hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                    translation_key="google_removed" if CONF_CLIENT_SECRET in box.subentry.data else "mailbox_auth",
                    translation_placeholders={
                        "mailbox": box.subentry.title, "url": PROVIDERS["gmail"].help_url,
                    },
                )
                return
            except (MailError, SignInError) as err:
                if isinstance(err, MailFolderError) and err.folder.upper() != "INBOX":
                    # Renamed or deleted since: it would stay unread without a word.
                    ir.async_create_issue(
                        self.hass, DOMAIN, folder_issue, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                        translation_key="mailbox_folder",
                        translation_placeholders={"mailbox": box.subentry.title, "folder": err.folder},
                    )
                    self._set_aside(key)
                else:
                    # What the server says may name the user.
                    self._failed(key, "the mail server cannot be read", False)
                box.error = "unreachable"
                _LOGGER.info("%s could not be read: %s", box.name, box.told(err))
                return
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            ir.async_delete_issue(self.hass, DOMAIN, folder_issue)
            try:
                await self._async_read(scans, box)
            except EngineError as err:
                # The cursor stays put: these mails are read again once the engine answers.
                self._engine_state(False, err)
                box.error = "engine"
                return
            before, self._cursors[key] = cursors, {folder: result.cursor for folder, result in scans.items()}
            box.error, box.last_scan = "", dt_util.utcnow()
            if self._cursors[key] != before or any(result.mails for result in scans.values()):
                self._changed()
            if not any(result.more for result in scans.values()):
                box.again = False
                self._worked(key)
                await self._async_find_trashed(box, account)
                await self._async_find_links(box)
                return

    async def _async_find_trashed(self, box: Mailbox, account: Account) -> None:
        """Mails move to the trash, and back, after they were read. Only the link to the mail depends on it."""
        parcels = [p for p in self.parcels.values() if p.mail_thread and p.mailbox == box.subentry.title]
        if not parcels:
            return
        try:
            found = await self.hass.async_add_executor_job(trashed, account, {p.mail_thread for p in parcels})
        except MailError as err:
            _LOGGER.debug("The trash of %s could not be read: %s", box.name, box.told(err))
            return
        if found is None:
            return
        moved = [p for p in parcels if p.mail_trashed != (p.mail_thread in found)]
        for parcel in moved:
            parcel.mail_trashed = not parcel.mail_trashed
        if moved:
            self._changed()

    async def _async_find_links(self, box: Mailbox) -> None:
        """The address of each mail at Microsoft. It changes when the mail moves to another folder."""
        data = box.subentry.data
        parcels = [p for p in self.parcels.values() if p.message_id and p.mailbox == box.subentry.title]
        if data[CONF_PROVIDER] != "outlook" or CONF_TOKEN not in data or box.link_token == {}:
            return
        microsoft, moved = Microsoft(async_get_clientsession(self.hass), data[CONF_CLIENT_ID], data.get(CONF_TENANT, "common")), False
        try:
            if box.link_token is None or (parcels and not is_fresh(box.link_token)):
                box.link_token = await microsoft.link_token(data[CONF_TOKEN])
                self._keep_token(box, {**data[CONF_TOKEN], "refresh_token": box.link_token["refresh_token"]})
            for parcel in parcels:
                before = parcel.mail_link
                parcel.mail_link = await microsoft.link(box.link_token, parcel.shown_id or parcel.message_id)
                moved = moved or parcel.mail_link != before
        except SignInAuthError:
            box.link_token = {}  # signed in before this was asked: not again until the next sign-in
        except SignInError as err:
            _LOGGER.debug("No links to the mails of %s: %s", box.name, err)
        if moved:
            self._changed()

    async def _async_read(self, scans: dict[str, Scan], box: Mailbox) -> None:
        mails = [mail for result in scans.values() for mail in result.mails]
        if box.again:
            self._start_over({mail.message_id for mail in mails})
        try:
            complete = await self._async_read_mails(mails, box, [mail for result in scans.values() for mail in result.skipped])
        except Exception:
            self._undo_start_over()
            raise
        else:
            if not complete:
                self._undo_start_over(only_back=True)
            # Mails read again that say nothing about a parcel on its way after all.
            for key in self._redone if complete else ():
                parcel = self.parcels.get(key)
                if parcel and key not in self._confirmed and not parcel.name:
                    del self.parcels[key]
        finally:
            self._redone = {}

    async def _async_read_mails(self, mails: list[Mail], box: Mailbox, skipped: list[Mail]) -> bool:
        """`skipped`: those that were not even opened. Returns whether each of the others could be read."""
        ignored, understood = [(mail, why_ignored(mail)) for mail in skipped], []
        try:
            return await self._async_read_each(mails, box, ignored, understood)
        finally:
            # Also when the engine stops answering halfway: the mails already read are not read again.
            if self._settings.get(CONF_LOG_IGNORED, UNSET_LOG_IGNORED):
                await ignored_mails(self.hass).async_note(ignored, understood, box.name)

    async def _async_read_each(
        self, mails: list[Mail], box: Mailbox, ignored: list[tuple[Mail, str]], understood: list[Mail]
    ) -> bool:
        complete = not any(mail.unread for mail, _ in ignored)
        oldest = datetime.min.replace(tzinfo=dt_util.UTC)
        for mail in sorted(mails, key=lambda m: dt_util.as_utc(m.when) if m.when else oldest):
            if mail.message_id and mail.message_id in self._seen and not box.again:
                continue
            try:
                reading = await self.hass.async_add_executor_job(read_mail, mail, self.hass.config.country or "")
                if reading:
                    reason = await self.async_apply(mail, reading, box.subentry.title)
                    box.found += 1
                else:
                    reason = why_ignored(mail)
            except EngineError:
                raise
            except Exception as err:  # one mail must not hide those that follow, for ever
                _LOGGER.warning("A mail of %s could not be read: %s", box.name, type(err).__name__)
                _LOGGER.debug("The mail that could not be read", exc_info=True)
                reason, complete = "unreadable", False
            if reason:
                ignored.append((mail, reason))
            else:
                understood.append(mail)
            if mail.message_id:
                self._seen[mail.message_id] = None
        return complete

    def _start_over(self, message_ids: set[str]) -> None:
        """Let the mails read again say where a parcel is, as a mail never moves one backwards.

        Not when a carrier follows it, nor when the user marked it as delivered.
        """
        self._confirmed = set()
        for parcel in self.parcels.values():
            by_hand = parcel.delivered and parcel.delivered > (parcel.mail_date or "")
            if parcel.message_id and parcel.message_id in message_ids and not parcel.number and not by_hand:
                self._redone[parcel.id] = (parcel.stage, parcel.delivered)
                parcel.stage, parcel.delivered = PENDING, None

    @callback
    def _undo_start_over(self, only_back: bool = False) -> None:
        """The mails could not all be read: each parcel is where it was. `only_back`: unless the others moved it further."""
        for key, (stage, delivered) in self._redone.items():
            if (parcel := self.parcels.get(key)) and not (only_back and RANK.get(parcel.stage, 0) >= RANK.get(stage, 0)):
                parcel.stage, parcel.delivered = stage, delivered

    async def _async_numbers(self, reading: Reading) -> list[Found]:
        """Have the engine confirm the possible numbers."""
        found: dict[str, Found] = {}
        for candidate in reading.candidates:
            if len(found) >= 6:
                break
            seen = await self.engine.detect(candidate.text)
            number = seen.number if candidate.kind == LINK or seen.number else candidate.text
            if not number or number in found:
                continue
            choices = seen.candidates
            carrier = seen.carrier if seen.sure else None
            if not carrier and reading.carrier and (reading.carrier in choices):
                carrier = reading.carrier
            elif not carrier and len(same := [c for c in choices if c in reading.family]) == 1:
                carrier = same[0]  # the only one of this brand that has such numbers
            if candidate.kind == LINK:
                # A carrier link carries its number. A help or home page link gives none.
                if not seen.from_link or not seen.sure:
                    continue
            elif candidate.kind == PATTERN:
                # A bare number can be anything: only a certain one, or one shaped like its sender's, counts.
                if not seen.sure and not (reading.from_carrier and carrier):
                    continue
                if not seen.sure and found:
                    continue
            elif candidate.kind == LABEL and not carrier and not choices:
                if any(number in other or other in number for other in found):
                    continue
                carrier = reading.carrier
            elif candidate.kind == SCHEMA and not carrier and not choices:
                carrier = reading.carrier
            if candidate.kind in (LABEL, PATTERN) and any(
                number != other and (number in other or other in number) for other in found
            ):
                continue
            if not carrier and len(choices) == 1:
                carrier = choices[0]
            found[number] = Found(number, carrier, choices if not carrier else (), seen.url)
        return list(found.values())

    async def _async_linked(self, reading: Reading) -> tuple[list[Found], ShopLinks]:
        """The numbers behind the links of the shop, when its mail gives none."""
        told = await self.engine.shop_links(reading.shop_links)
        seen = list(told.parcels)
        if not seen:
            # The engine alone reads those written in the address of a shared page.
            pages = [url for url, _ in reading.shop_links if is_shared_page(url)]
            seen = [s for url in pages[:4] if (s := await self.engine.detect(url)).number and s.from_link]
        found: dict[str, Found] = {}
        for one in seen[:6]:
            carrier, choices = one.carrier if one.sure else None, one.candidates
            if not carrier:
                other = await self.engine.detect(one.number)
                choices = other.candidates or choices
                carrier = other.carrier if other.sure else None
            if not carrier:
                likely = [c for c in choices if c == reading.carrier or c in reading.family] or choices
                carrier = likely[0] if len(likely) == 1 else reading.carrier if not choices else None
            found.setdefault(one.number, Found(one.number, carrier, () if carrier else tuple(choices), one.url))
        self.links["mails"] += 1
        self.links["mails_with_number"] += bool(found)
        self._count_links(told)
        return list(found.values()), told

    def _count_links(self, told: ShopLinks) -> None:
        if not told.answered:
            self.links["not_answered"] += 1
        self.links.update(f"page: {page}" for page in told.opened)

    async def _async_try_link(self, parcel: Parcel) -> None:
        """The shop had no number yet, or did not answer: ask it again, less and less often."""
        now, link = dt_util.utcnow(), parcel.shop_link
        told = await self.engine.shop_links([(link, "tracking")], parcel.shop_session)
        self.links["asked_again"] += 1
        self._count_links(told)
        if parcel.id not in self.parcels or parcel.number or parcel.final or parcel.shop_link != link:
            return
        if not told.parcels:
            parcel.shop_tries += 1
            parcel.shop_link = (told.again or link) if parcel.shop_tries < SHOP_LINK_TRIES else ""
            parcel.shop_session = (told.session or parcel.shop_session) if parcel.shop_link else ""
            parcel.next_check = (now + timedelta(hours=min(6 * 2 ** parcel.shop_tries, 48))).isoformat()
            self._changed()
            return
        parcel.shop_link = parcel.shop_session = ""
        first, *others = told.parcels
        if first.number in self._ignored:
            self.parcels.pop(parcel.id, None)  # it was this one all along: finished, or removed by the user
        elif twin := self._known(first.number):
            self._combine(twin, parcel, now)
        else:
            shown = self._is_shown(parcel)
            self._link_number(parcel, first)
            if not shown:
                self._tell(parcel, new=True)
        for other in others:
            # The rest of the same order.
            if other.number not in self._ignored and not self._known(other.number):
                more = Parcel(
                    shop=parcel.shop, order=parcel.order, order_url=parcel.order_url, mailbox=parcel.mailbox, subject=parcel.subject,
                    mail_date=parcel.mail_date, added=now.isoformat(), message_id=parcel.message_id, mail_thread=parcel.mail_thread,
                    shown_id=parcel.shown_id, shown_date=parcel.shown_date, mail_link=parcel.mail_link,
                )
                self.parcels[more.id] = more
                self._link_number(more, other)
                self._tell(more, new=True)
        self._changed()

    @staticmethod
    def _link_number(parcel: Parcel, seen: Detection) -> None:
        parcel.identify(seen.number)
        parcel.carrier = (seen.carrier if seen.sure else None) or parcel.carrier
        parcel.choices, parcel.needs, parcel.next_check = [], "", None
        if seen.url:
            parcel.extra["trackingUrl"] = seen.url

    async def async_apply(self, mail: Mail, reading: Reading, mailbox: str) -> str:
        """File what a mail says. Returns why nothing was made of it, empty if something was."""
        now = dt_util.utcnow()
        when = dt_util.as_utc(mail.when) if mail.when and mail.when.tzinfo else now
        when = min(when, now)
        if reading.stage in (ORDERED, CANCELLED):
            return self._apply_order(mail, reading, mailbox, when, now)
        numbers = await self._async_numbers(reading)
        words = references(f"{mail.subject} {mail.text[:3000]}") if reading.from_carrier else set()
        related = same_order(self.parcels.values(), reading.order, words, reading.shop)
        if shipment := shipment_in(reading.track_url):
            # Amazon says which parcel of the order: this one if we know it, and never another one.
            theirs = {p.id: p.shipment or shipment_in(p.url) for p in related}
            related = [p for p in related if theirs[p.id] == shipment] or [
                p for p in related if not theirs[p.id] or p.stage == ORDERED
            ]
        # Delivered before this mail announces the next one: the order comes in several parcels.
        moving = reading.stage not in (None, DELIVERED)
        if not related and reading.article:
            related = same_article(self.parcels.values(), reading.article, moving)
            if numbers and any(p.number for p in related):
                related = []  # another number for this title: another purchase
        incomplete = [
            p for p in related if not p.number and not (moving and p.final and when > (parse(p.delivered) or when))
        ]

        later = ShopLinks()
        if not numbers and reading.shop_links and not any(p.number for p in related) and not self._over(mail, reading, when):
            numbers, later = await self._async_linked(reading)
        if not incomplete and mail.message_id:
            # The parcel this mail brought when it gave no number, now that it is read again.
            incomplete = [p for p in self.parcels.values() if p.message_id == mail.message_id and not p.number and not p.final]

        kept, why = False, ""
        for index, found in enumerate(numbers):
            twin = incomplete[0] if index == 0 and len(incomplete) == 1 else None
            if found.number in self._ignored:
                if twin:
                    # It was this one all along: finished, or removed by the user.
                    self.parcels.pop(twin.id, None)
                why = "removed_or_finished"
                continue
            parcel = self._known(found.number)
            if parcel and twin:
                self._combine(parcel, twin, when)
            if parcel:
                self._mail_carrier(parcel, found, reading)
            else:
                if reading.stage == DELIVERED:
                    # Delivered before we ever knew about it: nothing to track.
                    if twin:
                        twin.identify(found.number)
                        twin.carrier, twin.needs = found.carrier or twin.carrier, ""
                        twin.url = twin.url or found.url
                        self._mail_link(twin, mail, reading, mailbox, when)
                        self._mail_stage(twin, reading, when)
                        kept = True
                    self._ignored[found.number] = None
                    why = "already_delivered"
                    continue
                if twin:
                    parcel, ordered, shown = twin, twin.stage == ORDERED, self._is_shown(twin)
                    if ordered:
                        parcel.contents = reading.contents or parcel.contents  # it may be only a part of the order
                    parcel.identify(found.number)
                    parcel.carrier, parcel.choices = found.carrier, list(found.choices)
                    parcel.needs, parcel.next_check = "", None
                    if ordered or not shown:
                        self._tell(parcel, new=True)  # nobody has heard of it until now
                else:
                    parcel = self._new(mail, reading, mailbox, when)
                    parcel.number, parcel.carrier, parcel.choices = found.number, found.carrier, list(found.choices)
                    self.parcels[parcel.id] = parcel
                    self._tell(parcel, new=True)
            kept = True
            self._complete(parcel, reading, words)
            parcel.url = parcel.url or found.url
            self._mail_link(parcel, mail, reading, mailbox, when)
            self._mail_stage(parcel, reading, when)
        if numbers:
            return "" if kept else why
        if reading.stage is None:
            if len(related) == 1 and not related[0].final:
                # Nothing new on where it is, but maybe on when it arrives.
                self._complete(related[0], reading, words)
                if reading.expected:
                    self._mail_day(related[0], reading.expected, reading, when)
                return ""
            return "no_parcel_for_it"

        # No number: either a parcel we know, or one to complete by hand.
        same_mail = [p for p in self.parcels.values() if p.message_id and p.message_id == mail.message_id]
        known = same_mail or related
        if len(known) > 1:
            return "several_parcels"  # nothing says which one of the order this is about
        if known:
            parcel = known[0]
            if not parcel.number and parcel.added == when.isoformat():
                # The mail this parcel comes from, read again: the carrier may be better known now.
                parcel.carrier = reading.carrier
            elif parcel.stage == ORDERED:
                # It leaves: this mail knows how.
                parcel.carrier, parcel.url = reading.carrier, reading.track_url or parcel.url
                parcel.contents = reading.contents or parcel.contents
            if not parcel.number:
                parcel.carrier, parcel.url = parcel.carrier or reading.carrier, parcel.url or reading.track_url
            self._complete(parcel, reading, words)
            self._ask_later(parcel, later)
            self._mail_link(parcel, mail, reading, mailbox, when)
            self._mail_stage(parcel, reading, when)
            return ""
        if reading.stage == DELIVERED:
            return "already_delivered"
        if self._over(mail, reading, when):
            return "removed_or_finished"
        parcel = self._new(mail, reading, mailbox, when)
        if self._overdue(replace(parcel, stage=reading.stage), now):
            return "too_old"
        parcel.carrier, parcel.needs = reading.carrier, "number"
        parcel.url = reading.track_url
        self._complete(parcel, reading, words)
        self._ask_later(parcel, later)
        self._mail_stage(parcel, reading, when)
        self.parcels[parcel.id] = parcel
        self._tell(parcel, new=True)
        return ""

    @callback
    def _apply_order(self, mail: Mail, reading: Reading, mailbox: str, when: datetime, now: datetime) -> str:
        """An order that has not shipped, or that was cancelled. It never touches a parcel that has left.

        Returns why nothing was made of it, like `async_apply`.
        """
        related = same_order(self.parcels.values(), reading.order, set(), reading.shop)
        if not related:
            # Delivered before this mail: an earlier purchase with the same title.
            related = [
                p for p in same_article(self.parcels.values(), reading.article, False)
                if not (p.final and when > (parse(p.delivered) or when))
            ]
        if reading.stage == CANCELLED:
            waiting = [p for p in related if p.stage == ORDERED]
            if len(waiting) == 1:
                # Not forgotten: if only a part was cancelled, the next mail of the shop brings it back.
                del self.parcels[waiting[0].id]
                return ""
            return "cancelled"
        if len(related) > 1:
            return "several_parcels"
        if related:
            parcel = related[0]
            self._complete(parcel, reading, set())
            if reading.expected and not parcel.final:
                self._mail_day(parcel, reading.expected, reading, when)
            if not parcel.number and parcel.stage in (PENDING, ORDERED):
                self._mail_link(parcel, mail, reading, mailbox, when)
                self._mail_stage(parcel, reading, when)
            return ""
        if self._ignored_key(reading) in self._ignored or mail.message_id in self._ignored or self._order_finished(reading, when):
            return "removed_or_finished"
        parcel = self._new(mail, reading, mailbox, when)
        if self._article_finished(reading.article, when):
            return "removed_or_finished"
        if self._overdue(replace(parcel, stage=ORDERED), now):
            return "too_old"
        self._complete(parcel, reading, set())
        self._mail_stage(parcel, reading, when)
        self.parcels[parcel.id] = parcel
        self._tell(parcel, new=True)
        return ""

    @staticmethod
    def _ask_later(parcel: Parcel, later: ShopLinks) -> None:
        if later.again and not parcel.number:
            parcel.shop_link, parcel.shop_session, parcel.shop_tries = later.again, later.session, 0
            parcel.next_check = (dt_util.utcnow() + timedelta(hours=6)).isoformat()

    @staticmethod
    def _complete(parcel: Parcel, reading: Reading, words: set[str]) -> None:
        """Whatever a mail adds, to be found by the next one."""
        parcel.shop = parcel.shop or reading.shop
        parcel.carrier_text = parcel.carrier_text or reading.carrier_text
        parcel.order = parcel.order or reading.order
        parcel.contents = whole(parcel.contents, reading.article or reading.contents)
        if reading.pickup and not parcel.pickup_sure:
            parcel.pickup = reading.pickup
        if parcel.order == reading.order:
            parcel.order_url = parcel.order_url or reading.order_url
        parcel.note(words)

    @staticmethod
    def _mail_carrier(parcel: Parcel, found: Found, reading: Reading) -> None:
        """A mail names the carrier of a number that we could not follow."""
        if not found.carrier or parcel.followed or found.carrier == parcel.carrier or found.number != parcel.number:
            return
        lost = parcel.needs == "carrier" or parcel.error in ("not_found", "invalid_number")
        if parcel.carrier and not (reading.from_carrier and lost and not parcel.events):
            return
        parcel.carrier, parcel.choices, parcel.error, parcel.failures, parcel.next_check = found.carrier, [], "", 0, None
        parcel.needs = "" if parcel.needs in ("carrier", "number") else parcel.needs

    def _known(self, number: str) -> Parcel | None:
        """The parcel that has this number, or that a carrier hands over under this number."""
        return next((p for p in self.parcels.values() if p.has(number)), None)

    @callback
    def _combine(self, parcel: Parcel, other: Parcel, when: datetime) -> None:
        """Two entries turn out to be the same parcel: keep the first, with all that is known."""
        self.parcels.pop(other.id, None)
        self._confirmed.add(parcel.id)
        if parcel.absorb(other, when):
            self._tell(parcel)

    @staticmethod
    def _ignored_key(reading: Reading | Parcel) -> str:
        return f"{reading.shop}|{reading.order}" if reading.order else ""

    @staticmethod
    def _new(mail: Mail, reading: Reading, mailbox: str, when: datetime) -> Parcel:
        return Parcel(
            shop=reading.shop, order=reading.order, mailbox=mailbox, subject=mail.subject[:160],
            mail_date=when.isoformat(), added=when.isoformat(), message_id=mail.message_id,
            mail_thread=mail.thread, shown_id=mail.message_id, shown_date=when.isoformat() if reading.stage else "",
            expected=reading.expected.isoformat() if reading.expected else None,
            expected_said=when.isoformat() if reading.expected else "",
        )

    @callback
    def _mail_link(self, parcel: Parcel, mail: Mail, reading: Reading, mailbox: str, when: datetime) -> None:
        """Remember the mail to open: the latest that says where the parcel is, or else the first one."""
        first = not parcel.message_id and parcel.mailbox in ("", mailbox)
        if first:
            parcel.message_id = mail.message_id
        same = parcel.mailbox == mailbox and (parcel.shown_id or parcel.message_id) == mail.message_id
        latest = bool(reading.stage and mail.message_id) and when.isoformat() >= parcel.told_on
        if latest and not same and parcel.told_on and beside(mail.subject):
            latest = False  # its insurance: another mail tells better where it is
        if latest and not same and parcel.mailbox != mailbox and self.mail_url(parcel):
            # Not at the cost of the button, when the other mailbox has no links.
            latest = bool(self._mail_address(mailbox, mail.message_id, mail.thread, "yes"))
        if not (first or same or latest):
            return
        if not same:
            parcel.mail_thread, parcel.mail_link, parcel.mail_trashed = "", "", False
        parcel.mailbox, parcel.shown_id, parcel.subject = mailbox, mail.message_id, mail.subject[:160]
        parcel.mail_thread = mail.thread or parcel.mail_thread
        if latest:
            parcel.shown_date = when.isoformat()

    @staticmethod
    def _mail_day(parcel: Parcel, day: date, reading: Reading, when: datetime) -> None:
        """When a mail says that it comes. Its hours are those of the place of delivery, so of the user."""
        hours = None
        if reading.hours and reading.expected == day:
            start, end = (datetime.combine(day, h, dt_util.get_default_time_zone()).isoformat() for h in reading.hours)
            hours = start, end
        parcel.hear(day.isoformat(), when, hours, day_of(parcel.expected) == day, reading.from_carrier)

    @callback
    def _mail_stage(self, parcel: Parcel, reading: Reading, when: datetime) -> None:
        """A mail moves a parcel its carrier says nothing about, or announces the next step first."""
        day = reading.expected or (dt_util.as_local(when).date() if reading.stage == OUT_FOR_DELIVERY else None)
        if day:
            self._mail_day(parcel, day, reading, when)
        self._confirmed.add(parcel.id)
        known = RANK.get(self._redone[parcel.id][0], 0) if parcel.id in self._redone else -1
        ordered = parcel.stage == ORDERED
        if parcel.advance(reading.stage, when) and RANK.get(parcel.stage, 0) > known:
            self._tell(parcel, new=ordered)
        parcel.mail_date = max(parcel.mail_date or "", when.isoformat())

    # --- Reading accounts at shops ---

    @callback
    def _keep_shop_token(self, key: str, token: str) -> None:
        """Vinted Go and DHL change it at each renewal."""
        if subentry := self.entry.subentries.get(key):
            self.hass.config_entries.async_update_subentry(self.entry, subentry, data={**subentry.data, CONF_TOKEN: token})

    @staticmethod
    def _shop_wait(account: ShopAccount, asked: bool) -> float:
        """How many seconds to leave the account alone. The user may ask sooner, except after a CAPTCHA."""
        if asked and account.error != "captcha":
            return 0 if account.last_try is None else account.last_try + SHOP_AT_ONCE - time.monotonic()
        return account.next_read - time.monotonic() if account.next_read else 0

    async def _async_scan_shop(
        self, account: ShopAccount, asked: bool, near: Mapping[str, tuple[str, str]] | None = None
    ) -> None:
        """Read an account, less often than the mails: a shop does not expect a program. Or only the parcels in `near`."""
        clock, key = time.monotonic(), account.subentry.subentry_id
        if account.error == "auth" or (near is None and self._shop_wait(account, asked) > 0):
            return  # refused: not again before a new sign-in, which reloads the integration
        account.last_try = clock
        if near is None:
            account.next_read = clock + SHOP_EVERY - 60  # the timer may be a little early
        done = self._shop_done.setdefault(key, [])
        issues = {"auth": f"shop_auth_{key}", "captcha": f"shop_captcha_{key}"}
        now = dt_util.utcnow()
        if isinstance(account.client, Amazon):
            account.client.known = {
                p.shipment: (p.url, p.order)
                for p in self.parcels.values() if p.account == key and p.shipment and not p.final
            }
        elif isinstance(account.client, PostNL):
            account.client.language = self.hass.config.language
        try:
            async with self._at_shop, shop_session(self.hass) as session:
                if near is None:
                    parcels = await account.client.async_read(session, set(done), now)
                else:
                    parcels = await account.client.async_follow(session, near, now)
        except (ShopAuthError, ShopCaptchaError) as err:
            self._forget_stops(key)
            self._set_aside(key)
            account.error = "auth" if isinstance(err, ShopAuthError) else "captcha"
            if account.error == "captcha":
                account.next_read = clock + SHOP_CAPTCHA
            _LOGGER.warning("%s could not be read: %s", account.name, err)
            ir.async_create_issue(
                self.hass, DOMAIN, issues[account.error], is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key=f"shop_{account.error}", translation_placeholders={"account": account.subentry.title},
            )
            if account.error == "auth":
                self._leave_to_carrier(key)
                for parcel in self.parcels.values():
                    if parcel.told_by == key:
                        parcel.told_more, parcel.told_by = {}, ""
            return
        except ShopError as err:
            self._forget_stops(key)
            account.error = "unreachable"
            _LOGGER.info("%s could not be read: %s", account.name, err)
            if near is None and not isinstance(err, ShopAsideError):
                silent = isinstance(err.__cause__, (aiohttp.ClientError, TimeoutError))
                self._failed(key, "no answer" if silent else str(err)[:200], not silent)
            return
        for issue in issues.values():
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        odd = self._odd_list(account, parcels, now) if near is None else ""
        self._held = {}
        try:
            # The oldest first, as with the mails.
            for told in reversed(parcels):
                await self._async_photo(told)
                await self._async_apply_shop(told, now, key)
                if told.done and told.key:
                    done.append(told.key)
            self._leave_to_carrier(key, {told.number for told in parcels if told.tells_all})
        except EngineError as err:
            self._engine_state(False, err)
            account.error, account.next_read = "engine", clock + SHOP_AT_ONCE
            return
        finally:
            self._announce_held()
            self._changed()
        del done[:-SHOP_DONE_MAX]
        account.error, account.last_scan = "", dt_util.utcnow()
        if near is None:
            account.found = len(parcels)
            if odd:
                self._failed(key, odd, True)
            else:
                self._worked(key)

    async def _async_shop_carrier(self, told: ShopParcel) -> str | None:
        """The carrier to ask about a number. None: only the shop can tell, or it is not certain."""
        if told.carrier or told.own_delivery:
            return told.carrier or None
        seen = await self.engine.detect(told.number)
        if seen.sure and seen.carrier:
            return seen.carrier
        name = told.carrier_text.lower()
        named, known = carrier_named(name, self.hass.config.country or "")
        if not known:
            named = next((k for k, c in self.carriers.items() if c["name"].lower() == name), None)
        return named if named in self.carriers and (named in seen.candidates or not seen.candidates) else None

    def _shop_twin(self, told: ShopParcel) -> Parcel | None:
        """The parcel without a number, from the mails or an earlier reading, that is surely this one."""
        waiting = [p for p in self.parcels.values() if not p.number]
        for parcel in waiting:
            if told.key and told.key in (parcel.shipment, shipment_in(parcel.url)):
                return parcel
        if told.by_carrier:
            return None  # only its number tells
        if told.shop == NAMES[VINTED_GO]:
            same = same_article(self.parcels.values(), told.contents, not told.done)
            if not told.alone or len(same) != 1 or same[0].number:
                return None
            # Finished before the first mail: an earlier purchase with the same title.
            ended, since = parse(told.ended), parse(same[0].added)
            return same[0] if not told.done or (ended and since and ended >= since) else None
        related = same_order(self.parcels.values(), told.order, set(), told.shop)
        # What stands for the whole order becomes the first of its parcels.
        ordered = [p for p in related if p.stage == ORDERED and (told.alone or not p.shipment)]
        if len(ordered) == 1:
            return ordered[0]
        if not told.alone:
            return None  # the order comes in several parcels: its number is not enough
        twin = related[0] if len(related) == 1 and not related[0].number else None
        if twin and (twin.shipment or shipment_in(twin.url)) and told.key:
            return None  # another shipment
        return None if twin and twin.final and told.stage != DELIVERED else twin

    async def _async_delivery_day(self, told: ShopParcel) -> datetime | None:
        """When its carrier delivered it, if the shop only says that it was. No answer changes nothing."""
        if not told.number or not (carrier := await self._async_shop_carrier(told)):
            return None
        extra = {"postcode": self._settings.get(CONF_POSTCODE, "")}
        try:
            async with asyncio.timeout(DELIVERY_DAY_TIMEOUT):
                data = await self.engine.track(told.number, carrier, self.hass.config.language, extra)
        except (EngineError, TimeoutError):
            return None
        result = data.get("result") or {}
        return parse(result.get("last_update")) if result.get("current_stage") == DELIVERED else None

    async def _async_apply_shop(self, told: ShopParcel, now: datetime, account: str) -> None:
        """File what an account says of a parcel. It adds to what the mails say, under the same rules."""
        parcel = self._known(told.number)
        twin = self._shop_twin(told)
        if told.number and told.number in self._ignored:
            if twin:
                self.parcels.pop(twin.id, None)  # it was this one all along: finished, or removed by the user
            return
        ordered = twin is not None and twin.stage == ORDERED
        asked = parcel.facts.get("action") if parcel else None
        if parcel is None and twin is None:
            if told.stage in (None, DELIVERED):
                if told.by_carrier and told.stage == DELIVERED:
                    self._ignored[told.number] = None  # said once: a mail read later would bring it back as on its way
                if not told.by_carrier and told.shop == NAMES[VINTED_GO] and (ended := parse(told.ended)):
                    self._finish_article(told.contents, ended)
                if told.stage == DELIVERED:
                    self._finish_order(told, now)
                return  # unknown, or finished before we ever knew about it
            if not told.number and (
                same_order(self.parcels.values(), told.order, set(), told.shop) or f"{told.shop}|{told.order}" in self._ignored
                or f"shipment:{told.key}" in self._ignored
            ):
                return  # maybe one that we know, or that the user removed
        elif parcel is None and told.shop == NAMES[AMAZON] and told.stage == DELIVERED:
            ended = parse(told.ended) or await self._async_delivery_day(told)
            if twin.number or twin.id not in self.parcels:
                return  # completed or removed by the user in the meantime
            # Known from a mail that said it was on its way. A mail of a later day contradicts that day.
            if ended and now - ended > self._keep and (parse(twin.mail_date) or ended) <= ended + timedelta(days=1):
                if told.number:
                    self._ignored[told.number] = None
                self._finish_order(told, now)
                del self.parcels[twin.id]
                return  # too old to be announced now
        carrier = None
        if told.number and (told.by_carrier or not (parcel and (parcel.carrier or parcel.followed))):
            carrier = await self._async_shop_carrier(told)
        if parcel and twin:
            self._combine(parcel, twin, now)
        elif parcel is None:
            shown = bool(twin) and self._is_shown(twin)
            parcel = twin or Parcel(added=now.isoformat(), mail_date=now.isoformat(), needs="number")
            if told.number:
                parcel.identify(told.number)
                parcel.carrier, parcel.choices = carrier, []
                parcel.needs, parcel.next_check = "", None
                if told.stage != DELIVERED:
                    parcel.mail_date = now.isoformat()  # on its way for sure, however old its mail
            self.parcels[parcel.id] = parcel
            if not twin or (told.number and (ordered or not shown)):
                self._tell(parcel, new=True)
        if told.number and not parcel.carrier:
            # No carrier to ask: the shop says where it is.
            parcel.carrier, parcel.followed = carrier, "" if carrier else told.shop
            parcel.needs, parcel.next_check, parcel.error = "", None, ""
        elif told.by_carrier and parcel.number == told.number and parcel.carrier != told.carrier and not parcel.events:
            # Guessed from its number, and that carrier never answered: this one has it.
            parcel.carrier, parcel.choices, parcel.needs, parcel.next_check, parcel.error = told.carrier, [], "", None, ""
        if told.tells_all and parcel.carrier == told.carrier:
            parcel.followed, parcel.needs, parcel.error, parcel.failures = account, "", "", 0
        if ordered:
            parcel.url = told.url or parcel.url
        self._shop_details(parcel, told, account, now)
        latest = parse(told.events[0]["time"] if told.events else told.moved) if told.by_carrier else None
        if told.tells_all and not told.events and not told.moved and now - (parse(parcel.mail_date) or now) > MAIL_AHEAD:
            latest = now  # it only says where the parcel is now: true, unless a mail has just said more
        latest = min(latest, now) if latest else None
        if parcel.advance(told.stage, now) or self._turn(parcel, told.stage, latest):
            if latest:
                parcel.updated = latest.isoformat()
                parcel.delivered = parcel.updated if parcel.stage == DELIVERED else None
            if parcel.final and (ended := parse(told.ended)) and ended <= now:
                # The real day, and the time to see it from now on.
                parcel.updated, parcel.learned = ended.isoformat(), now.isoformat()
                parcel.delivered = parcel.updated if parcel.stage == DELIVERED else None
            self._tell(parcel, new=ordered)
            parcel.mail_date = now.isoformat()  # what the shop just said is newer than what the carrier's site may show
        if told.action and parcel.facts["action"] != asked and not parcel.final:
            self._event("action_needed", parcel)

    @staticmethod
    def _turn(parcel: Parcel, stage: str | None, when: datetime | None) -> bool:
        """The account of its carrier says that it does not go as planned: delivery put off, on its way back..."""
        before = parse(parcel.updated)
        if not stage or not when or stage in (parcel.stage, REGISTERED) or parcel.final or (before and when <= before):
            return False
        parcel.stage = stage
        return True

    @callback
    def _leave_to_carrier(self, account: str, told: Collection[str] = ()) -> None:
        """What the account of a carrier no longer tells is asked to the site of this carrier again."""
        for parcel in self.parcels.values():
            if parcel.followed == account and parcel.number not in told and not parcel.final:
                parcel.followed, parcel.next_check = "", None

    @callback
    def _shop_details(self, parcel: Parcel, told: ShopParcel, account: str, now: datetime) -> None:
        follows = bool(parcel.followed) and parcel.followed in (told.shop, account)
        parcel.order = parcel.order or told.order
        if told.by_carrier:
            parcel.sender = told.shop or parcel.sender
        else:
            parcel.shop = parcel.shop or told.shop
        if not told.by_carrier:
            parcel.contents, parcel.shipment = told.contents or parcel.contents, told.key or parcel.shipment
            parcel.carrier_text, parcel.account = told.carrier_text or parcel.carrier_text, account
        if told.stops is not None or follows or not told.by_carrier:
            parcel.stops = told.stops
        if told.by_carrier:
            parcel.told_more = {k: v for k, v in (("action", told.action), ("hours", told.hours)) if v}
            parcel.told_by = account
            if told.tells_all:
                # The site of the carrier is not asked any more: what it said of the moment would stay for ever.
                parcel.more = {k: v for k, v in parcel.more.items() if k not in ("action", "note", "hours", "returning")}
        if told.url and shipment_in(parcel.url):
            parcel.url = told.url  # the page itself, not the link of a mail that leads to it
        parcel.url, parcel.order_url = parcel.url or told.url, parcel.order_url or told.order_url
        if follows:
            parcel.status, parcel.events = told.status or parcel.status, told.events[:MAX_EVENTS] or parcel.events
            if parcel.followed == told.shop:
                parcel.told_status, parcel.told_events = "", []  # the same, from before
        elif told.status or told.events:
            parcel.told_status, parcel.told_events = told.status, told.events[:MAX_EVENTS]
        if told.pickup and (told.by_carrier or not parcel.pickup_sure):
            parcel.pickup, parcel.pickup_sure = told.pickup, told.by_carrier
        parcel.pickup_until = told.pickup_until or parcel.pickup_until
        if told.expected and (follows or not parcel.expected or told.expected != parcel.told_expected):
            parcel.expect(told.expected, now, follows, told.expected_from, told.expected_until)
            parcel.told_expected = told.expected

    # --- Tracking ---

    async def async_track_due(self) -> None:
        """Query carriers for the parcels that are due."""
        async with self._tracking:
            self._clean()
            self._forget_carriers()
            now = dt_util.utcnow().isoformat()
            groups: dict[str, list[Parcel]] = {}
            for parcel in self.parcels.values():
                if (parcel.next_check or "") <= now:
                    # The browser opens one page at a time.
                    browser = parcel.carrier in BROWSER_CARRIERS or parcel.carrier == dhl.CARRIER
                    groups.setdefault("browser" if browser else parcel.carrier or "", []).append(parcel)
            slots = asyncio.Semaphore(AT_ONCE)

            async def ask(parcels: list[Parcel]) -> None:
                async with slots:
                    for parcel in parcels:
                        if self._leaving:
                            return
                        if self.parcels.get(parcel.id) is parcel:  # not removed in the meantime
                            await self._async_track_one(parcel, now)

            await asyncio.gather(*map(ask, groups.values()))

    async def _async_track_one(self, parcel: Parcel, now: str) -> None:
        """Ask what is due about this parcel. Whatever happens, the others are asked too."""
        try:
            if self._unfinished(parcel) and (parcel.next_check or "") <= now:
                await self._async_finish(parcel)
                return
            if parcel.shop_link and not parcel.number and not parcel.final and (parcel.next_check or "") <= now:
                await self._async_try_link(parcel)
            if parcel.final or not parcel.number or parcel.needs or parcel.followed or (parcel.next_check or "") > now:
                return
            if parcel.id in self.parcels:
                await self._async_track(parcel)
        except Exception as err:
            _LOGGER.warning("The answer about a parcel could not be read: %s", type(err).__name__)
            _LOGGER.debug("The parcel %s", parcel.id, exc_info=True)
            parcel.next_check = (dt_util.utcnow() + RETRY).isoformat()
            self._changed()

    @staticmethod
    def _unfinished(parcel: Parcel) -> bool:
        """Delivered according to a mail, an account or the user: its carrier knows the end of the story."""
        return (
            parcel.stage == DELIVERED and bool(parcel.number and parcel.carrier)
            and not (parcel.closed or parcel.followed or parcel.needs)
        )

    async def _async_finish(self, parcel: Parcel) -> None:
        """Ask the carrier about a delivered parcel, for its last steps and the time. Nothing is announced again."""
        now, asked = dt_util.utcnow(), (parcel.number, parcel.carrier)
        extra = dict(parcel.extra)
        extra.setdefault("postcode", self._settings.get(CONF_POSTCODE, ""))
        result: dict[str, Any] = {}
        try:
            result = combine(await self._async_ask(parcel, extra))
        except (EngineUnreachable, EngineAuthError) as err:
            self._engine_state(False, err)
            parcel.next_check = (now + timedelta(minutes=5)).isoformat()
            return
        except EngineError as err:
            _LOGGER.debug("The end of %s: %s", parcel.id, err.reason)
        if parcel.id not in self.parcels or (parcel.number, parcel.carrier) != asked:
            return
        self._plan(parcel, now, FINISH_EVERY)
        known = parse(parcel.learned or parcel.delivered) or now
        if result.get("current_stage") == DELIVERED:
            events = _events(result)
            parcel.events = events or parcel.events
            parcel.more = {**{k: v for k, v in parcel.more.items() if k.startswith("local_")}, **details(result)}
            parcel.status = _status(result, events) or parcel.status
            parcel.learned = parcel.learned or known.isoformat()  # it stays as long as announced
            if (when := parse(result.get("last_update") or (events[0]["time"] if events else None))) and when <= now:
                parcel.updated = parcel.delivered = when.isoformat()
            parcel.closed, parcel.error = True, ""
        elif now - known > timedelta(days=1):
            parcel.closed = True  # it will not say more
        self._changed()

    async def _async_track(self, parcel: Parcel) -> None:
        now = dt_util.utcnow()
        was_known, before = bool(parcel.events), parcel.stage
        try:
            if not parcel.carrier and not await self._async_choose(parcel):
                self._plan(parcel, now, None)
                self._no_longer_quiet(parcel, before)
                if parcel.needs:
                    self._event("problem", parcel)
                self._changed()
                return
            extra = dict(parcel.extra)
            extra.setdefault("postcode", self._settings.get(CONF_POSTCODE, ""))
            data = await self._async_answer(parcel, self._async_ask(parcel, extra))
        except Outdated:
            return
        except InputRequired as err:
            self._no_longer_quiet(parcel, before)
            parcel.needs, parcel.carrier, parcel.error = err.needed, err.carrier or parcel.carrier, ""
            self._engine_state(True)
            self._event("problem", parcel)
        except NotFound as err:
            self._lost(parcel, now)
            parcel.error = "" if parcel.events else "not_found"  # it was known: some carriers forget old parcels
            self._engine_state(True)
            self._plan(parcel, now, err.retry)
        except InvalidNumber:
            self._no_longer_quiet(parcel, before)
            parcel.error, parcel.needs = "invalid_number", "carrier"
            self._engine_state(True)
            self._event("problem", parcel)
        except (EngineUnreachable, EngineAuthError) as err:
            self._engine_state(False, err)
            parcel.next_check = (now + timedelta(minutes=5)).isoformat()
            self._changed()
            return
        except EngineError as err:
            _LOGGER.debug("Tracking %s: %s", parcel.id, err.reason)
            self._engine_state(True)
            parcel.error = "browser_needed" if self._lacks_browser(parcel, err) else "carrier_unavailable"
            parcel.reason = err.reason if re.fullmatch(r"[a-z_-]{1,40}|browser_[a-z]+: [\w/=.+, -]{1,400}", err.reason) else "other"
            parcel.failures += 1
            if parcel.error == "carrier_unavailable" and err.reason in CHANGED | OUT_OF_REACH:
                self._failed(f"carrier_{parcel.carrier}", err.reason, err.reason in CHANGED)
            wait = max(err.retry or 0, RETRY.total_seconds() * min(parcel.failures, 8))
            self._plan(parcel, now, wait)
        else:
            self._engine_state(True)
            told = combine(data)
            if _events(told) or told.get("current_stage") not in (None, PENDING):
                self._worked(f"carrier_{parcel.carrier}")
            else:
                self._lost(parcel, now)
            self._result(parcel, data, now, was_known)
            self._plan(parcel, now, None)
        if parcel.id in self.parcels:
            self._no_longer_quiet(parcel, before)
            self._changed()

    @callback
    def _lost(self, parcel: Parcel, now: datetime) -> None:
        """Its carrier knows nothing of it. Not a word if it never did, but it cannot forget a parcel that just moved."""
        key = f"carrier_{parcel.carrier}"
        if parcel.events and self._has_news(parcel, now):
            self._failed(key, "not_found", True)
        elif key in self.health and self.health[key].reason in OUT_OF_REACH:
            self._set_aside(key)  # it can be reached again

    @callback
    def _no_longer_quiet(self, parcel: Parcel, before: str) -> None:
        """Its carrier was asked, and the parcel is still in the list: it can be announced."""
        if not parcel.quiet:
            return
        parcel.quiet = False
        if not parcel.final:
            self._event("added", parcel)
        if parcel.stage != before and self._kind(parcel) != "status_changed":
            self._stage_event(parcel)

    async def _async_answer[T](self, parcel: Parcel, asking: Awaitable[T]) -> T:
        """Asking takes up to two minutes: the user, or a mail, may have changed the parcel in the meantime."""
        asked = parcel.number, parcel.carrier

        def outdated() -> bool:
            return parcel.final or parcel.id not in self.parcels or (parcel.number, parcel.carrier) != asked

        try:
            answer = await asking
        except EngineError:
            if outdated():
                raise Outdated from None
            raise
        if outdated():
            raise Outdated
        return answer

    async def _async_ask(self, parcel: Parcel, extra: dict[str, str]) -> dict[str, Any]:
        language = self.hass.config.language
        try:
            return await self.engine.track(parcel.number, parcel.carrier, language, extra)
        except EngineError as err:
            if parcel.carrier != dhl.CARRIER or err.reason != "challenge" or not self.browser_url:
                raise
        return await dhl.track(async_get_clientsession(self.hass), self.browser_url, parcel.number, language)

    def _lacks_browser(self, parcel: Parcel, err: EngineError) -> bool:
        """The carrier requires a browser, which the user could install."""
        return (
            self.app_versions is not None and "browser" not in self.app_versions
            and (parcel.carrier in BROWSER_CARRIERS or (parcel.carrier == dhl.CARRIER and err.reason == "challenge"))
        )

    async def _async_choose(self, parcel: Parcel) -> bool:
        """Find the carrier of a number that fits several."""
        seen = await self._async_answer(parcel, self.engine.detect(parcel.number))
        if seen.sure and seen.carrier:
            parcel.carrier = seen.carrier
        elif len(seen.candidates) == 1:
            parcel.carrier = seen.candidates[0]
        else:
            carrier, choices = await self._async_answer(parcel, self.engine.recognize(parcel.number))
            parcel.carrier = carrier
            parcel.choices = choices or list(seen.candidates)
        if not parcel.carrier:
            parcel.failures += 1
            if len(parcel.choices) > 1 or parcel.failures >= 6:
                parcel.needs = "carrier"
        return bool(parcel.carrier)

    @callback
    def _plan(self, parcel: Parcel, now: datetime, wait: float | None) -> None:
        delay = max(interval(parcel, dt_util.as_local(now)), timedelta(seconds=wait or 0))
        parcel.checked, parcel.next_check = now.isoformat(), (now + delay).isoformat()

    @callback
    def _result(self, parcel: Parcel, data: dict[str, Any], now: datetime, was_known: bool) -> None:
        result = combine(data)
        parcel.failures, parcel.error, parcel.choices = 0, "", []
        parcel.carrier = data.get("carrier") or parcel.carrier
        before = parcel.stage
        stage = result.get("current_stage") or before
        events = _events(result)
        parcel.events = events or parcel.events
        asked = parcel.facts.get("action")
        self._more(parcel, details(result), now)
        if parcel.stage != before:
            before = parcel.stage  # another entry was this parcel, further on its way: this was announced
            stage = result.get("current_stage") or before
        if (action := parcel.facts.get("action")) and action != asked and stage not in FINAL:
            self._event("action_needed", parcel)
        if point := _place(result.get("pickup_point")):
            parcel.pickup, parcel.pickup_sure = point, True
        if last_day := day_of(str(result.get("pickup_deadline") or "")):
            parcel.pickup_until = last_day.isoformat()
        said = result.get("last_update")
        if not parse(said):
            said = events[0]["time"] if events else None
        if self._late(parcel, stage, said):
            # The mail that moved the parcel is newer than what the carrier's site shows.
            parcel.status = ""
            return
        parcel.status = _status(result, events)
        parcel.updated = said or (now.isoformat() if stage != before else parcel.updated)
        if day_of(str(result.get("expected_delivery") or "")):
            day, start = str(result["expected_delivery"]), str(result.get("expected_delivery_from") or "")
            if hours := _HOURS.fullmatch(day):
                start, day = f"{hours[1]}T{hours[2]}", f"{hours[1]}T{hours[3]}"
            parcel.expect(day, now, True, start, day)
        elif result.get("expected_delivery_withdrawn") and parcel.expected_sure:  # its own day, not that of a shop
            parcel.expected, parcel.expected_said, parcel.expected_sure = None, now.isoformat(), False
            parcel.expected_from = parcel.expected_until = None
            parcel.hours_said = parcel.site = ""
        # A mail newer than the last scan ("out for delivery today") beats a mere "announced".
        if stage not in (PENDING, "registered") or before in (PENDING, SHIPPED, "registered"):
            parcel.stage = SHIPPED if stage in (PENDING, "registered") and before == SHIPPED else stage
        if parcel.final:
            parcel.closed = True
            if parcel.stage == DELIVERED:
                parcel.delivered = parcel.updated or now.isoformat()
            if self._expired(parcel, now) and parcel.mailbox and not was_known and not parcel.checked:
                # An old parcel just found in the mails: not worth announcing.
                self._forget(parcel)
                self._changed()
                return
            # The user added it, or saw it in the list: it must not vanish without a word.
            parcel.learned = now.isoformat()
        if parcel.stage != before:
            self._stage_event(parcel)

    def _more(self, parcel: Parcel, told: dict[str, Any], now: datetime) -> None:
        """What else the carrier says. The one that finishes the way stays known, even if it does not answer this time."""
        kept = {key: value for key, value in parcel.more.items() if key.startswith("local_")}
        parcel.more = {**kept, **told}
        local = told.get("local_number")
        if local and local != parcel.number:
            other = next((p for p in self.parcels.values() if p.number == local and p is not parcel), None)
            if other:
                # A mail or an account of that carrier was there first: this is one parcel.
                parcel.shop = other.shop or parcel.shop
                self._combine(parcel, other, now)

    @staticmethod
    def _late(parcel: Parcel, stage: str, said: Any) -> bool:
        """The carrier is behind a mail that said more, such as "ready for pickup"."""
        if parcel.stage in (PENDING, SHIPPED, "registered"):
            return False  # its text still says more than the mail
        moved, news = parse(parcel.updated), parse(str(said)) if said else None
        by_mail = moved and moved <= (parse(parcel.mail_date) or moved - timedelta(1))
        return bool(by_mail and news and news < moved) and RANK.get(stage, 0) < RANK.get(parcel.stage, 0)

    @property
    def _keep(self) -> timedelta:
        return timedelta(days=int(self._settings.get(CONF_KEEP_DAYS, DEFAULT_KEEP_DAYS)))

    @callback
    def _expired(self, parcel: Parcel, now: datetime) -> bool:
        when = parse(parcel.learned or parcel.delivered or parcel.updated)
        return bool(when) and now - when > self._keep

    def _overdue(self, parcel: Parcel, now: datetime) -> bool:
        """Without a number and past its day for as long as a delivered parcel is kept.

        Some shops, such as Amazon, may never say that a parcel was delivered. One to collect waits longer.
        """
        keep, day = self._keep, day_of(parcel.expected)
        if parcel.stage == ORDERED:
            keep, day = timedelta(days=ORDER_DAYS), day or day_of(parcel.mail_date)
        if parcel.stage == READY:
            keep, day = max(keep, timedelta(days=PICKUP_DAYS)), day_of(parcel.updated or parcel.mail_date)
        return bool(day) and not parcel.number and not parcel.final and dt_util.as_local(now).date() - day > keep

    def _silent(self, parcel: Parcel, now: datetime, days: int) -> bool:
        """Since the last news, or since the user added a parcel that had none for long."""
        last = max(filter(None, map(parse, (parcel.updated, parcel.mail_date, parcel.added))), default=None)
        return bool(last) and now - last > timedelta(days=days)

    @staticmethod
    def _unconfirmed(parcel: Parcel) -> bool:
        """Only a mail can say that it was delivered. An order is not concerned: it may be for something never sent."""
        return not parcel.number and not parcel.final and parcel.stage != ORDERED

    @property
    def _keeps_unconfirmed(self) -> bool:
        return bool(self._settings.get(CONF_KEEP_UNCONFIRMED, DEFAULT_KEEP_UNCONFIRMED))

    def _shop_finished(self, url: str) -> bool:
        """The shipment of this link has left the list, or the account at the shop already said that it was delivered."""
        shipment = shipment_in(url)
        return bool(shipment) and (
            f"shipment:{shipment}" in self._ignored or any(shipment in done for done in self._shop_done.values())
        )

    def _finish_order(self, told: ShopParcel, now: datetime) -> None:
        """Its only parcel was delivered: the mails so far must not bring it back, even without the link of a parcel."""
        if told.shop == NAMES[AMAZON] and told.alone and told.order:
            self._ignored[f"order:{order_mark(told.shop, told.order)}:{now.isoformat()}"] = None

    def _over(self, mail: Mail, reading: Reading, when: datetime) -> bool:
        """What this mail is about was delivered since, or removed by the user."""
        return (
            self._ignored_key(reading) in self._ignored or mail.message_id in self._ignored
            or self._shop_finished(reading.track_url) or self._order_finished(reading, when)
            or self._article_finished(reading.article, when)
        )

    def _order_finished(self, reading: Reading, when: datetime) -> bool:
        if not reading.order or shipment_in(reading.track_url):
            return False  # the link says which parcel
        start = f"order:{order_mark(reading.shop, reading.order)}:"
        return any(key.startswith(start) and key[len(start):] >= when.isoformat() for key in self._ignored)

    def _finish_article(self, title: str, ended: datetime) -> None:
        """Its mails, read again, must not bring it back. Those to come are about another article with this title."""
        if title:
            self._ignored[f"article:{fingerprint(article_mark(title))}:{ended.isoformat()}"] = None

    def _article_finished(self, title: str, when: datetime) -> bool:
        start = f"article:{fingerprint(article_mark(title))}:"
        return bool(title) and any(key.startswith(start) and key[len(start):] >= when.isoformat() for key in self._ignored)

    @callback
    def _clean(self) -> None:
        """Drop parcels finished long enough ago, those past their day, and those nothing was ever heard about."""
        now = dt_util.utcnow()
        for parcel in list(self.parcels.values()):
            if not parcel.number and not parcel.final and self._shop_finished(parcel.url):
                # Brought back by its mail, read again. The order is not forgotten: it may have other parcels.
                del self.parcels[parcel.id]
                self._changed()
                continue
            if self._unconfirmed(parcel):
                # The settings only say whether it shows: they can change. Nobody could remove it while it does not.
                if not self._is_shown(parcel) and self._silent(parcel, now, ASIDE_DAYS):
                    del self.parcels[parcel.id]
                    self._changed()
            elif self._overdue(parcel, now):
                # Not forgotten: if it is only late, the next mail of the shop brings it back.
                del self.parcels[parcel.id]
                self._changed()
            elif (parcel.final and self._expired(parcel, now)) or (
                parcel.stage != ORDERED and self._silent(parcel, now, NOT_FOUND_DAYS)
            ):
                self._forget(parcel)
                self._changed()

    @callback
    def _forget(self, parcel: Parcel, unwanted: bool = False) -> None:
        """What is known of it so far must not bring it back. `unwanted`: nor any news of its order, as the user removed it."""
        self.parcels.pop(parcel.id, None)
        if shipment := parcel.shipment or shipment_in(parcel.url):
            self._ignored[f"shipment:{shipment}"] = None
        for number in filter(None, (parcel.number, parcel.more.get("local_number"))):
            self._ignored[number] = None
        if unwanted and (key := self._ignored_key(parcel)):
            self._ignored[key] = None
        elif parcel.order:
            # The order may come in several parcels: only its mails so far are about this one.
            last = max(filter(None, (parcel.delivered, parcel.mail_date, parcel.shown_date)), default=dt_util.utcnow().isoformat())
            self._ignored[f"order:{order_mark(parcel.shop, parcel.order)}:{last}"] = None
        if parcel.shop in ("Vinted", NAMES[VINTED_GO]):
            self._finish_article(parcel.contents, parse(parcel.delivered) or dt_util.utcnow())
        # Even with a number: given by the user, it is not in the mail, which would bring the parcel back.
        for ident in filter(None, (parcel.message_id, parcel.shown_id)):
            self._ignored[ident] = None

    # --- What the user sees ---

    @property
    def _show_unnumbered(self) -> bool:
        return bool(self._settings.get(CONF_SHOW_UNNUMBERED, DEFAULT_SHOW_UNNUMBERED))

    def _is_shown(self, parcel: Parcel) -> bool:
        if parcel.stage == ORDERED:
            return bool(self._settings.get(CONF_SHOW_ORDERED, DEFAULT_SHOW_ORDERED))
        if parcel.number:
            return True
        if self._show_unnumbered and self._unconfirmed(parcel) and not self._keeps_unconfirmed:
            now = dt_util.utcnow()
            return not self._overdue(parcel, now) and not self._silent(parcel, now, NOT_FOUND_DAYS)
        return self._show_unnumbered

    @property
    def shown(self) -> list[Parcel]:
        """The parcels to show. Those that the settings leave out stay known: they show with their number, or once they ship."""
        return [p for p in self.parcels.values() if self._is_shown(p)]

    def expected_day(self, parcel: Parcel) -> date | None:
        """The day to expect it. Out for delivery means that very day, whatever was announced before."""
        day = day_of(parcel.expected)
        if parcel.stage != OUT_FOR_DELIVERY:
            return day
        today = dt_util.now().date()
        out = day_of(parcel.updated) or today
        return out if day is None or out >= min(day, today) else day

    # --- Events ---

    @staticmethod
    def _kind(parcel: Parcel) -> str:
        return {
            ORDERED: "ordered", OUT_FOR_DELIVERY: "out_for_delivery", READY: "ready_for_pickup", DELIVERED: "delivered",
        }.get(parcel.stage, "problem" if parcel.stage in PROBLEMS else "status_changed")

    @callback
    def _stage_event(self, parcel: Parcel) -> None:
        if parcel.id in self.parcels:
            self._event(self._kind(parcel), parcel)

    @callback
    def _event(self, kind: str, parcel: Parcel) -> None:
        if self._stopped or parcel.quiet or not self._is_shown(parcel):
            return
        data = self._summary(parcel)
        self.hass.bus.async_fire(EVENT_PARCEL, {"type": kind, **self.veiled(data)})
        async_dispatcher_send(self.hass, f"{self.signal}_event", kind, data)
        self.notices.note(kind, parcel)

    def carrier_name(self, carrier: str | None) -> str:
        return self.carriers.get(carrier or "", {}).get("name", carrier or "")

    def _name_on_parcel(self, carrier: str | None) -> str:
        """The name of the carrier alone. The list to choose from keeps the longer one, easier to find."""
        return CARRIER_NAMES.get(carrier or "") or self.carrier_name(carrier)

    def _carrier_page(self, carrier: str | None, number: str) -> str:
        template = self.carriers.get(carrier or "", {}).get("url", "")
        if number and template and re.findall(r"{(\w+)}", template) == ["trackingNumber"]:
            return template.replace("{trackingNumber}", number)
        return ""

    def tracking_url(self, parcel: Parcel) -> str:
        """The page of the carrier that brings it, which knows more, or else of the first one."""
        local = self._carrier_page(parcel.more.get("local_carrier"), parcel.more.get("local_number") or "")
        return local or self._carrier_page(parcel.carrier, parcel.number) or (parcel.url if parcel.url.startswith("https://") else "")

    def mail_url(self, parcel: Parcel) -> str:
        """Opens the latest mail about this parcel, if the provider allows it."""
        return self._mail_address(
            parcel.mailbox, parcel.shown_id or parcel.message_id, parcel.mail_thread, parcel.mail_link
        )

    def _mail_address(self, mailbox: str, message_id: str, thread: str, link: str) -> str:
        """`link`: the one given by Microsoft, which alone knows it."""
        for box in self.mailboxes.values():
            if box.subentry.title == mailbox:
                data = box.subentry.data
                if data[CONF_PROVIDER] == "outlook":
                    return link if box.link_token else ""
                return mail_url(data[CONF_PROVIDER], data[CONF_EMAIL], message_id, thread)
        return ""

    def history(self, parcel: Parcel) -> tuple[list[dict[str, Any]], str]:
        """The steps and the last status, from the carrier and from the account that lists the parcel.

        A shop repeats the steps of the carrier in its own words: only those before or after are added.
        """
        own, told = parcel.events, parcel.told_events
        if not own:
            return told, parcel.status or parcel.told_status
        times = [_minute(e["time"]) for e in own]
        if not told or None in times:
            return own, parcel.status
        first, last = min(times), max(times)
        after = [] if parcel.closed else [e for e in told if (when := _minute(e["time"])) and when > last]
        before = [e for e in told if (when := _minute(e["time"])) and when < first]
        status = after[0]["text"] if after else parcel.status
        ahead = RANK.get(parcel.stage, 0) >= RANK["in_transit"] and all(e["stage"] in (PENDING, REGISTERED) for e in own)
        if ahead and not after:
            # The carrier only knows that it is coming, while it already left a centre of the shop.
            status = next((e["text"] for e in told if e["text"]), "") or status
        return [*after, *own, *before][:MAX_EVENTS], status

    @staticmethod
    def _collected(parcel: Parcel, events: list[dict[str, Any]]) -> bool:
        """Delivered because someone went to get it: it waited there last, or its pickup point is known."""
        if parcel.stage != DELIVERED:
            return False
        steps = [e["stage"] for e in events if e["stage"] in (READY, OUT_FOR_DELIVERY)]
        # Missing from the steps of some carriers. Out for delivery after that: brought home in the end.
        return steps[0] == READY if READY in steps else bool(parcel.pickup or parcel.pickup_until)

    def summary(self, parcel: Parcel) -> dict[str, Any]:
        """A parcel as the entities and the events tell it."""
        return self.veiled(self._summary(parcel))

    def whole(self, parcel: Parcel) -> dict[str, Any]:
        """The same with what its mails give, for whoever asks: the card, and the answers of the actions."""
        return self._named(self._summary(parcel))

    def _summary(self, parcel: Parcel) -> dict[str, Any]:
        """All that is known, whatever the gift mode: only for `veiled`."""
        events, status = self.history(parcel)
        facts = parcel.facts
        expected, day = parcel.expected, self.expected_day(parcel)
        if day and day != day_of(expected):
            expected = day.isoformat()
        # Out for delivery on another day, or no longer to be delivered: its window means nothing.
        window = expected == parcel.expected and not parcel.final and parcel.stage != READY
        return {
            "id": parcel.id,
            "title": parcel.title,
            "name": parcel.name,
            "number": parcel.number,
            "carrier": parcel.carrier,
            "carrier_name": self._name_on_parcel(parcel.carrier) or parcel.carrier_text,
            "shop": parcel.shop or parcel.sender,
            "order": parcel.order,
            "contents": parcel.contents,
            "stage": parcel.stage,
            "collected": self._collected(parcel, events),
            "status": status,
            "expected": expected,
            "expected_day": day.isoformat() if day else None,
            "expected_from": parcel.expected_from if window else None,
            "expected_until": parcel.expected_until if window else None,
            "updated": parcel.updated,
            "delivered": parcel.delivered,
            "place": events[0]["place"] if events else "",
            "pickup_point": parcel.pickup,
            "pickup_until": parcel.pickup_until,
            "pickup_hours": opening(facts.get("hours"), dt_util.now().date()) if parcel.stage == READY else [],
            "delivery_carrier": facts.get("local_carrier"),
            "delivery_carrier_name": self._name_on_parcel(facts.get("local_carrier")),
            "delivery_number": facts.get("local_number") or "",
            "charges": facts.get("charges"),
            "action": "" if parcel.final else facts.get("action", ""),
            "returning": not parcel.final and bool(facts.get("returning")),
            "signature": not parcel.final and bool(facts.get("signature")),
            "note": facts.get("note", ""),
            "stops": parcel.stops if parcel.stage == OUT_FOR_DELIVERY else None,
            "photo": parcel.photo,
            "needs": parcel.needs,
            "choices": [{"id": c, "name": self.carrier_name(c)} for c in parcel.choices],
            "error": parcel.error,
            "mailbox": parcel.mailbox,
            "subject": parcel.subject,
            "mail_url": self.mail_url(parcel),
            "mail_trashed": parcel.mail_trashed,
            "url": self.tracking_url(parcel),
            "order_url": parcel.order_url,
            "sender": parcel.sender,
        }

    @property
    def _gift_mode(self) -> bool:
        return bool(self._settings.get(CONF_GIFT_MODE, DEFAULT_GIFT_MODE))

    @property
    def _shop_hidden(self) -> bool:
        return self._gift_mode and bool(self._settings.get(CONF_GIFT_HIDE_SHOP, DEFAULT_GIFT_HIDE_SHOP))

    def steps(self, parcel: Parcel) -> list[dict[str, Any]]:
        """The history to show."""
        events = self.history(parcel)[0]
        if not self._shop_hidden:
            return events
        names = (parcel.shop, parcel.sender)
        return [{**e, "text": _unnamed(e["text"], names), "place": _unnamed(e["place"], names)} for e in events]

    def veiled(self, data: dict[str, Any]) -> dict[str, Any]:
        """What may be told of a summary to everyone and everything that reads the states and the events.

        A link in a mail may open an order without signing in, and the subject of a mail may hold a code: they are only
        given on request, see `whole`. The page of the carrier only needs the tracking number.
        """
        told = {k: v for k, v in self._named(data).items() if k not in FROM_MAILS}
        return {**told, "url": self._own_page(told)}

    def _named(self, data: dict[str, Any]) -> dict[str, Any]:
        """A summary under the gift mode, with one name for the parcel: the user's, or what was bought, or else its shop."""
        data = self._without_secrets(data)
        if data.get("title") and data["title"] == data.get("subject"):
            data["title"] = data.get("carrier_name") or "Parcel Butler"
        if data.get("subject"):
            data["subject"] = without_code(data["subject"])
        name = data.get("name") or shorten(data.get("contents") or "", MAX_NAME) or data.get("title") or ""
        return {**data, "display_name": name}

    def _own_page(self, data: dict[str, Any]) -> str:
        """The page of the carrier itself, the one that brings the parcel first."""
        return self._carrier_page(data.get("delivery_carrier"), data.get("delivery_number") or "") or self._carrier_page(
            data.get("carrier"), data.get("number") or ""
        )

    def _without_secrets(self, data: dict[str, Any]) -> dict[str, Any]:
        """A summary, without what tells the contents of the parcel when the gift mode is on, nor its shop if asked.

        All of it stays known here, as it links the mails to the parcels. The name that the user gave stays too. The
        mail, the order and the page of a shop show what was bought: of the links, only the carrier's own page is left.
        """
        sender, data = data.get("sender") or "", {k: v for k, v in data.items() if k != "sender"}
        if not self._gift_mode:
            return data
        shop, title = data.get("shop") or "", data.get("title")
        unnamed = not title or title == data.get("subject")
        if self._shop_hidden:
            names = (shop, sender)
            unnamed = unnamed or title in names
            for key in ("status", "place", "pickup_point", "note"):
                data[key] = _unnamed(data.get(key) or "", names)
            # Compared with the longer names, which tell the shop better.
            carrier = self.carrier_name(data.get("carrier")) or data.get("carrier_name") or ""
            if _unnamed(carrier, names) != carrier or any(_unnamed(n, (carrier,)) != n for n in names):
                data["carrier"], data["carrier_name"] = None, ""  # the shop delivers it itself
            delivery = self.carrier_name(data.get("delivery_carrier"))
            if _unnamed(delivery, names) != delivery:
                data["delivery_carrier"], data["delivery_carrier_name"] = None, ""
            data["photo"] = False  # its name is often on the box
            # The numbers of the orders of a shop are easy to recognize.
            data["shop"] = data["order"] = ""
        if unnamed:
            data["title"] = data.get("number") or data.get("carrier_name") or "Parcel Butler"
        if charges := data.get("charges"):
            data["charges"] = {**charges, "url": ""}
        return {**data, "contents": "", "subject": "", "mail_url": "", "order_url": "", "url": self._own_page(data)}

    async def async_photo(self, parcel: Parcel) -> bytes | None:
        """The photo of its delivery, unless the gift mode hides it."""
        return await self.photos.async_read(parcel.id) if self.summary(parcel)["photo"] else None

    # --- User actions ---

    def get(self, key: str) -> Parcel:
        """A parcel, by its identifier or number."""
        wanted = _number(key)
        for parcel in self.parcels.values():
            if parcel.id == key.strip() or parcel.has(wanted):
                return parcel
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_parcel")

    def _check_carrier(self, carrier: str | None) -> str | None:
        """Accept a carrier's identifier or name."""
        if not carrier:
            return None
        if carrier in self.carriers:
            return carrier
        for key, value in self.carriers.items():
            if carrier.strip().lower() in (value["name"].lower(), CARRIER_NAMES.get(key, "").lower()):
                return key
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_carrier")

    async def _async_input(self, text: str) -> tuple[str, str | None, list[str], str]:
        """A number or link given by the user."""
        try:
            seen = await self.engine.detect(text)
        except EngineError as err:
            self._engine_state(False, err)
            if "/" in text:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="engine_unreachable") from err
            return _number(text), None, [], ""
        self._engine_state(True)
        number = seen.number or ("" if "/" in text else _number(text))
        if not 4 <= len(number) <= 80:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_number")
        carrier = seen.carrier if seen.sure else (seen.candidates[0] if len(seen.candidates) == 1 else None)
        return number, carrier, list(seen.candidates), seen.url

    async def async_add(
        self, text: str, name: str = "", carrier: str | None = None, postcode: str = ""
    ) -> Parcel:
        number, detected, choices, url = await self._async_input(text)
        carrier = self._check_carrier(carrier)
        if self._known(number):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="already_tracked")
        self._ignored.pop(number, None)
        parcel = Parcel(
            number=number, carrier=carrier or detected, choices=[] if carrier or detected else choices, name=name.strip(),
            url=url, added=dt_util.utcnow().isoformat(), extra={"postcode": postcode} if postcode else {},
        )
        self.parcels[parcel.id] = parcel
        self._event("added", parcel)
        self.notices.drop(parcel)
        self._changed()
        self._track_soon()
        return parcel

    async def async_update(
        self, key: str, *, number: str | None = None, name: str | None = None, carrier: str | None = None,
        extra: dict[str, str] | None = None,
    ) -> Parcel:
        parcel = self.get(key)
        recheck = False
        chosen = self._check_carrier(carrier)
        if number:
            value, detected, choices, url = await self._async_input(number)
            twin = self._known(value)
            if twin and twin is not parcel:
                # The carrier had already written too: these are not two parcels.
                self._combine(twin, parcel, dt_util.utcnow())
                parcel = twin
            else:
                self._ignored.pop(value, None)
                if not detected and parcel.carrier in choices:
                    detected = parcel.carrier  # the one the mail named
                self._start_afresh(parcel)
                parcel.identify(value)
                parcel.carrier, parcel.followed = detected, ""
                parcel.choices, parcel.url = [] if detected else choices, url or parcel.url
                parcel.checked = dt_util.utcnow().isoformat()  # known to the user, whatever its carrier says
                recheck = True
        if chosen:
            if chosen != parcel.carrier and not number:
                self._start_afresh(parcel)
            parcel.carrier, parcel.choices, parcel.followed, recheck = chosen, [], "", True
        if name is not None:
            parcel.name = name.strip()
        if extra:
            parcel.extra.update(extra)
            recheck = True
        if recheck and parcel.number:
            parcel.needs, parcel.error, parcel.failures, parcel.next_check = "", "", 0, None
            self._track_soon()
        self._changed()
        return parcel

    @staticmethod
    def _start_afresh(parcel: Parcel) -> None:
        """Another number or another carrier: what the former one said was about the parcel of someone else."""
        if parcel.events or parcel.learned:
            parcel.stage, parcel.updated, parcel.delivered, parcel.learned = PENDING, None, None, None
        parcel.events, parcel.status, parcel.closed, parcel.more = [], "", False, {}
        if parcel.expected_sure:
            parcel.expected = parcel.expected_from = parcel.expected_until = None
            parcel.hours_said = parcel.site = ""
        if parcel.pickup_sure:
            parcel.pickup, parcel.pickup_until = "", None
        parcel.expected_sure = parcel.pickup_sure = False

    @callback
    def async_remove(self, key: str) -> None:
        """Remove a parcel. A mail mentioning it again will not bring it back."""
        parcel = self.get(key)
        # Tidying the list once it has arrived says nothing against the next parcel of its order.
        self._forget(parcel, unwanted=not parcel.final)
        self._changed()

    @callback
    def async_mark_delivered(self, key: str) -> None:
        parcel, now = self.get(key), dt_util.utcnow()
        parcel.needs = "" if parcel.number else parcel.needs
        if parcel.advance(DELIVERED, now):
            self._stage_event(parcel)
        self.notices.drop(parcel)
        self._changed()

    @callback
    def _track_soon(self) -> None:
        self.entry.async_create_background_task(self.hass, self.async_track_due(), f"{DOMAIN}_track")

    async def async_refresh(self) -> None:
        """Read mailboxes and ask again about every parcel."""
        for parcel in self.parcels.values():
            if parcel.number:
                parcel.next_check = None  # a shop that has no number yet keeps its own pace
        await self.async_scan(asked=True)
        await self.async_track_due()

    async def async_reread(self, box: Mailbox) -> None:
        """Read the mails of a mailbox again, as far back as when it was added. Known parcels are only completed."""
        async with self._reading:
            box.again = True
            self._cursors.pop(box.subentry.subentry_id, None)
            await self._async_scan_box(box)
            async_dispatcher_send(self.hass, self.signal)
            if box.error:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_placeholders={"account": box.subentry.title},
                    translation_key={"auth": "account_auth", "engine": "engine_unreachable"}.get(box.error, "account_unreachable"),
                )
        await self.async_track_due()

    async def async_read_account(self, account: ShopAccount) -> None:
        """Read one account now, and say why when it is not possible: pressing again must not get it blocked."""
        async with self._reading:
            if account.error not in ("auth", "captcha") and self._shop_wait(account, asked=True) > 0:
                raise self._account_error(account, "account_too_soon")
            try:
                await self._async_scan_shop(account, asked=True)
            finally:
                async_dispatcher_send(self.hass, self.signal)
            if account.error:
                raise self._account_error(account, {
                    "auth": "account_auth", "captcha": "account_captcha", "engine": "engine_unreachable",
                }.get(account.error, "account_unreachable"))
        await self.async_track_due()

    def _account_error(self, account: ShopAccount, key: str) -> HomeAssistantError:
        """What to tell the user who asked to read an account."""
        minutes = max(1, math.ceil(self._shop_wait(account, asked=True) / 60))
        return HomeAssistantError(
            translation_domain=DOMAIN, translation_key=key,
            translation_placeholders={"account": account.subentry.title, "minutes": str(minutes)},
        )

    async def async_retry(self) -> None:
        """Ask again now about the parcels whose carrier could not be reached."""
        await self._async_load_carriers()  # a newer engine may know more of them
        for parcel in self.parcels.values():
            if parcel.error in UNAVAILABLE or (self._ask_again and parcel.error == "not_found"):
                parcel.failures, parcel.next_check = 0, None
        self._ask_again = False
        await self.async_track_due()

    @callback
    def async_listen(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        from homeassistant.helpers.dispatcher import async_dispatcher_connect  # noqa: PLC0415

        return async_dispatcher_connect(self.hass, self.signal, update)


def _events(result: dict[str, Any]) -> list[dict[str, Any]]:
    """The steps in an answer of the engine, the latest first."""
    events = [
        {
            "time": e.get("instant") or e.get("time"),
            "text": str(e.get("description") or "")[:300],
            "place": str(e.get("location") or "")[:120],
            "stage": e.get("stage"),
        }
        for e in result.get("events") or []
        if isinstance(e, dict)
    ]
    dated = [e for e in events if e["time"]]
    oldest = datetime.min.replace(tzinfo=dt_util.UTC)
    return (sorted(dated, key=lambda e: parse(str(e["time"])) or oldest, reverse=True) or events)[:MAX_EVENTS]


def _place(value: Any) -> str:
    """The name and the address of a pickup point, on one line."""
    lines = value.splitlines() if isinstance(value, str) else []
    return ", ".join(line for part in lines if (line := " ".join(part.split()).strip(" ,")))[:200]


def _unnamed(text: str, names: Collection[str]) -> str:
    """A text without the names of the shop. A short name is only recognized as it is written: it can be a word."""
    for name in filter(None, names):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "…", text, flags=0 if len(name) < 4 else re.IGNORECASE)
    return text


def _status(result: dict[str, Any], events: list[dict[str, Any]]) -> str:
    return str(result.get("last_status_text") or (events[0]["text"] if events else ""))[:300]


def _minute(value: Any) -> datetime | None:
    """A shop does not give the seconds."""
    when = parse(str(value)) if value else None
    return when and when.replace(second=0, microsecond=0)


def _number(text: str) -> str:
    return re.sub(r"[\s.\-]", "", text).upper()
