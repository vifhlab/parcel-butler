"""The core: reads mailboxes, tracks parcels, reports changes."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta
from functools import partial
import logging
import math
import re
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .account_reading import AccountReading
from .const import (
    ACCOUNTS,
    CARRIER_NAMES,
    CONF_BROWSER,
    CONF_ENGINE_APP,
    CONF_ENGINE_TOKEN,
    CONF_ENGINE_URL,
    CONF_POSTAL_UNION,
    CONF_POSTCODE,
    CONF_SCAN_MINUTES,
    DEFAULT_SCAN_MINUTES,
    DELIVERED,
    DOMAIN,
    PENDING,
    SHOP_LINKS_PORT,
    SUBENTRY_MAILBOX,
    SUBENTRY_NOTIFICATION,
)
from .display import Display
from .engine import Engine, EngineError, field_named
from .health import Health
from .mail_filing import MailFiling
from .mail_reading import MailReading
from .notices import Notices
from .parcels import Parcel
from .photos import Photos
from .shops import NAMES
from .sources import Mailbox, ShopAccount, label, shop_client
from .tracking import Tracking
from .watching import Watching

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 5
SEEN_MAX = 3000
IGNORED_MAX = 1000
SETTLE_TIMEOUT = 20  # seconds: a change of settings waits for the account being read

# What the engine says when it cannot ask a carrier.
UNAVAILABLE = frozenset({"carrier_unavailable", "browser_needed"})


type ParcelButlerEntry = ConfigEntry[Manager]


class Manager(MailReading, MailFiling, AccountReading, Tracking, Watching, Display):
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
        label(self.mailboxes.values())
        label(self.accounts.values())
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
        self._held: dict[str, list[str]] | None = None
        """While a mailbox or an account is read: its parcels to announce at the end."""
        self._unsubs: list[CALLBACK_TYPE] = []
        self._leaving = False
        """About to be replaced: nothing new is started."""
        self._stopped = False
        """Replaced: what is still running must not write nor announce anything."""
        self._at_shop = asyncio.Lock()
        """While an account is read."""
        self._tracking = asyncio.Lock()
        self._reading = asyncio.Lock()
        self._scanning = False
        """Every mailbox is being read, or about to be."""
        self._refreshing = asyncio.Lock()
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
        for key, box in self.mailboxes.items():
            box.again = key in data.get("again", [])
        for key, source in (self.mailboxes | self.accounts).items():
            source.held = dict(data.get("held", {}).get(key, {}))
        waiting = {key for source in (*self.mailboxes.values(), *self.accounts.values()) for key in source.held}
        for parcel in self.parcels.values():
            # Its mailbox may have been removed since: nothing would ever settle it.
            parcel.unsettled = parcel.unsettled and (parcel.quiet or parcel.id in waiting)
        self.notices.load(data.get("notices", {}))
        self.links = Counter(data.get("links", {}))
        self._seen = dict.fromkeys(data.get("seen", []))
        self._ignored = dict.fromkeys(data.get("ignored", []))
        self.carriers = data.get("carriers", {})
        # Turned on since, they may find what no carrier knew.
        self._linked = data.get("last_resorts", {}).get(CONF_BROWSER, False)
        self._ask_again = any(self._last_resorts[k] and not v for k, v in data.get("last_resorts", {}).items() if k in self._last_resorts)
        postcode = self._settings.get(CONF_POSTCODE, "")
        for parcel in self.parcels.values():
            self._put_right(parcel, bool(postcode) and data.get("postcode") != postcode)
        self._addresses = data.get("addresses", {})
        self._shop_done = {k: v for k, v in data.get("shop_done", {}).items() if k in self.accounts}
        known = {k: Health.load(v) for k, v in data["health"].items()} if "health" in data else self._worked_before()
        self.health = {
            k: v for k, v in known.items() if k in self.mailboxes or k in self.accounts or k.startswith("carrier_")
        }
        self._withdraw_issues()
        self._resume_accounts(data.get("accounts_asked", {}))

    def _put_right(self, parcel: Parcel, new_postcode: bool) -> None:
        """What a parcel kept, and that the accounts or the settings changed since."""
        if parcel.followed and parcel.followed not in self.accounts and parcel.followed not in NAMES.values():
            parcel.followed, parcel.next_check = "", None  # by the account of a carrier, removed since
        if parcel.told_more and parcel.told_by not in self.accounts:
            parcel.told_more, parcel.told_by = {}, ""  # nobody tells it any more
        if parcel.stops is not None and not {parcel.account, parcel.followed} & self.accounts.keys():
            parcel.stops = None
        if parcel.needs not in ("", "number", "carrier"):
            parcel.needs = field_named(parcel.needs)  # kept as the carrier had worded it, until 0.4.0-beta.2
        if new_postcode and parcel.needs == "postcode" and not parcel.extra.get("postcode"):
            parcel.needs, parcel.next_check = "", None  # the answer to the carriers that asked for it

    def _withdraw_issues(self) -> None:
        """Those about a mailbox, an account or a notification that was removed."""
        for domain, issue in list(ir.async_get(self.hass).issues):
            about = issue.rsplit("_", 1)[-1]
            if domain == DOMAIN and (
                (issue.startswith("mailbox_") and about not in self.mailboxes)
                or (issue.startswith("shop_") and about not in self.accounts)
                or (issue.startswith("notification_") and about not in self.notices.subentries)
            ):
                ir.async_delete_issue(self.hass, DOMAIN, issue)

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
            await self._async_catch_up()
        if not self._reading.locked():
            await self._async_near()
        if not self._tracking.locked():
            await self.async_track_due()

    async def _async_scan_tick(self, _: datetime) -> None:
        # Another reading may be going on, such as an account on its turn: wait for it, as the next time may be hours away.
        if not self._scanning:
            await self.async_scan()

    def _data(self) -> dict[str, Any]:
        return {
            "parcels": [p.dump() for p in self.parcels.values()],
            "cursors": self._cursors,
            "links": dict(self.links),
            "again": [key for key, box in self.mailboxes.items() if box.again],
            "held": {key: source.held for key, source in (self.mailboxes | self.accounts).items() if source.held},
            "seen": list(self._seen)[-SEEN_MAX:],
            "ignored": list(self._ignored)[-IGNORED_MAX:],
            "carriers": self.carriers,
            "addresses": self._addresses,
            "shop_done": self._shop_done,
            "accounts_asked": self._accounts_asked(),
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
        self._redone.pop(parcel.id, None)  # whatever its mails, being read again, say
        if parcel.advance(DELIVERED, now):
            self._stage_event(parcel)
        self.notices.drop(parcel)
        self._changed()

    @callback
    def _track_soon(self) -> None:
        self.entry.async_create_background_task(self.hass, self.async_track_due(), f"{DOMAIN}_track")

    async def async_refresh(self) -> None:
        """Read mailboxes and ask again about every parcel."""
        if self._refreshing.locked():
            async with self._refreshing:
                return  # pressed twice: everything has just been asked
        async with self._refreshing:
            for parcel in self.parcels.values():
                if parcel.number:
                    parcel.next_check = None  # a shop that has no number yet keeps its own pace
            await self.async_scan(asked=True)
            await self.async_track_due()

    @property
    def refused(self) -> list[Mailbox | ShopAccount]:
        """The mailboxes and the accounts that wait for a new sign-in."""
        return [s for s in (*self.mailboxes.values(), *self.accounts.values()) if s.error == "auth"]

    @callback
    def async_ask_sign_in(self) -> None:
        """Have Home Assistant ask for a new sign-in, or stop asking for one that is no longer needed."""
        if self._leaving or self._stopped:
            return
        refused = self.refused
        for flow in list(self.entry.async_get_active_flows(self.hass, {SOURCE_REAUTH})):
            if flow["context"].get("title_placeholders", {}).get("name") not in [s.label for s in refused]:
                self.hass.config_entries.flow.async_abort(flow["flow_id"])
        if refused:
            self.entry.async_start_reauth(self.hass, {"title_placeholders": {"name": refused[0].label}})

    def _check_read(self, box: Mailbox) -> None:
        """Tell the user who asked to read a mailbox why it could not be read."""
        self.async_ask_sign_in()
        if box.error:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_placeholders={"account": box.label},
                translation_key={"auth": "account_auth", "engine": "engine_unreachable"}.get(box.error, "account_unreachable"),
            )

    async def async_read_new_mails(self, box: Mailbox) -> None:
        """Read what has arrived in a mailbox since its last reading, now."""
        if box.rereading:
            return  # the new mails are read with the old ones
        async with self._reading:
            try:
                await self._async_scan_box(box)
            finally:
                async_dispatcher_send(self.hass, self.signal)
        self._check_read(box)
        await self.async_track_due()

    async def async_reread(self, box: Mailbox) -> None:
        """Read the mails of a mailbox again, as far back as when it was added. Known parcels are only completed."""
        if box.rereading:
            return  # pressed twice
        box.rereading = True
        async_dispatcher_send(self.hass, self.signal)
        try:
            async with self._reading:
                box.again = True
                self._cursors.pop(box.subentry.subentry_id, None)
                await self._async_scan_box(box)
            self._check_read(box)
        finally:
            box.rereading = False
            async_dispatcher_send(self.hass, self.signal)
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
            translation_placeholders={"account": account.label, "minutes": str(minutes)},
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
        return async_dispatcher_connect(self.hass, self.signal, update)


def _number(text: str) -> str:
    return re.sub(r"[\s.\-]", "", text).upper()
