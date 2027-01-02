"""A part of the manager: asking the carriers about the parcels, and dropping those that are over."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from datetime import datetime, timedelta
import logging
import re
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import dhl
from .answers import combine, details
from .const import (
    BROWSER_CARRIERS,
    CONF_KEEP_DAYS,
    CONF_KEEP_UNCONFIRMED,
    CONF_POSTCODE,
    DEFAULT_KEEP_DAYS,
    DEFAULT_KEEP_UNCONFIRMED,
    DELIVERED,
    FINAL,
    ORDERED,
    PENDING,
    RANK,
    READY,
    REGISTERED,
    SHIPPED,
)
from .engine import (
    EngineAuthError,
    EngineError,
    EngineUnreachable,
    InputRequired,
    InvalidNumber,
    NotFound,
)
from .mail.parse import Mail, Reading
from .parcels import MAX_EVENTS, Parcel, article_mark, fingerprint, interval, order_mark
from .shops import AMAZON, NAMES, VINTED_GO, ShopParcel
from .shops.amazon import shipment_in
from .sources import Outdated
from .times import day_of, parse

_LOGGER = logging.getLogger(__name__)

NOT_FOUND_DAYS = 45
PICKUP_DAYS = 15  # how long a pickup point may keep a parcel
ASIDE_DAYS = 90  # how long a parcel that the settings leave out can come back, by changing them
ORDER_DAYS = 30  # how long an order is waited for, after its day or else its last news
RETRY = timedelta(minutes=30)
AT_ONCE = 3  # carriers asked at the same time, each about one parcel after the other
FINISH_EVERY = 6 * 3600  # seconds between two questions about the end of a delivered parcel, for a day

# What the engine says when a carrier answered, but not as expected, and when it may only be out of reach.
CHANGED = frozenset({"schema", "challenge"})
OUT_OF_REACH = frozenset({"transport", "maintenance", "budget"})

# Chronopost gives its hours after the day: 2027-01-06 08:00–13:00.
_HOURS = re.compile(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)\s*[-–]\s*(\d\d:\d\d)")


class Tracking:
    """Uses what `Manager` holds."""

    async def async_track_due(self) -> None:
        """Query carriers for the parcels that are due."""
        async with self._tracking:
            self._clean()
            self._forget_carriers()
            self._hasten()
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

    @callback
    def _hasten(self) -> None:
        """A mail, an account or a new day may bring a parcel closer: its carrier is then asked as often as this deserves.

        Until here, it kept the pace of its last answer, up to 6 hours, even once out for delivery.
        """
        now = dt_util.now()
        for parcel in self.parcels.values():
            if not parcel.number or parcel.final or not parcel.next_check or not (checked := parse(parcel.checked)):
                continue
            try:
                soonest = max((checked + interval(parcel, now)).isoformat(), parcel.not_before)
            except (ValueError, TypeError):
                continue  # a day that cannot be read keeps its pace: the other parcels are still asked about
            parcel.next_check = min(parcel.next_check, soonest)

    @staticmethod
    def _put_off(parcel: Parcel, now: datetime, wait: timedelta) -> None:
        """Nobody could be asked: not again before this, whatever is learned in the meantime."""
        parcel.next_check = parcel.not_before = (now + wait).isoformat()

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
            self._put_off(parcel, dt_util.utcnow(), RETRY)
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
            self._put_off(parcel, now, timedelta(minutes=5))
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
        parcel.quiet = parcel.unsettled = False
        if not parcel.final:
            self._event("added", parcel)
        if parcel.stage != before and self.kind(parcel) != "status_changed":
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
        parcel.not_before = (now + timedelta(seconds=wait)).isoformat() if wait else ""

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
        self._site_day(parcel, result, now)
        # A mail newer than the last scan ("out for delivery today") beats a mere "announced".
        if stage not in (PENDING, REGISTERED) or before in (PENDING, SHIPPED, REGISTERED):
            parcel.stage = SHIPPED if stage in (PENDING, REGISTERED) and before == SHIPPED else stage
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

    @staticmethod
    def _site_day(parcel: Parcel, result: dict[str, Any], now: datetime) -> None:
        """The day that the carrier gives, or that it withdraws."""
        if day_of(str(result.get("expected_delivery") or "")):
            day, start = str(result["expected_delivery"]), str(result.get("expected_delivery_from") or "")
            if hours := _HOURS.fullmatch(day):
                start, day = f"{hours[1]}T{hours[2]}", f"{hours[1]}T{hours[3]}"
            parcel.expect(day, now, True, start, day)
        elif result.get("expected_delivery_withdrawn") and parcel.expected_sure:  # its own day, not that of a shop
            parcel.expected, parcel.expected_said, parcel.expected_sure = None, now.isoformat(), False
            parcel.expected_from = parcel.expected_until = None
            parcel.hours_said = parcel.site = ""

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
        if parcel.stage in (PENDING, SHIPPED, REGISTERED):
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
                if not self.is_shown(parcel) and self._silent(parcel, now, ASIDE_DAYS):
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


def _status(result: dict[str, Any], events: list[dict[str, Any]]) -> str:
    return str(result.get("last_status_text") or (events[0]["text"] if events else ""))[:300]
