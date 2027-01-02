"""A part of the manager: reading the accounts at shops and carriers, and filing what they say."""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
import logging
import time
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import (
    CONF_POSTCODE,
    CONF_SHOP,
    CONF_SITE,
    CONF_TOKEN,
    DELIVERED,
    DOMAIN,
    ORDERED,
    OUT_FOR_DELIVERY,
    REGISTERED,
)
from .engine import EngineError
from .mail.parse import carrier_named
from .parcels import MAX_EVENTS, Parcel, same_article, same_order
from .photos import async_download
from .shops import (
    AMAZON,
    NAMES,
    VINTED_GO,
    ShopAsideError,
    ShopAuthError,
    ShopCaptchaError,
    ShopError,
    ShopParcel,
)
from .shops.amazon import Amazon, shipment_in
from .shops.postnl import PostNL
from .sources import ShopAccount, shop_session
from .times import parse

_LOGGER = logging.getLogger(__name__)

SHOP_EVERY = 30 * 60  # seconds between two readings of an account at a shop: as few requests as is useful
SHOP_NEAR = 10 * 60  # the same, only for the parcels whose driver is near
SHOP_AT_ONCE = 5 * 60  # the same, when the user asks for it
SHOP_CAPTCHA = 6 * 3600  # how long a shop that asks for a CAPTCHA is left alone
SHOP_DONE_MAX = 300
SHOP_MISSED = 4  # readings in a row: then the site of the carrier is asked instead of its account
MAIL_AHEAD = timedelta(hours=1)  # how long a mail may know more than an account
DELIVERY_DAY_TIMEOUT = 30  # seconds: accounts and mails wait for this answer


class AccountReading:
    """Uses what `Manager` holds."""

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

    def _shop_due(self, account: ShopAccount, asked: bool) -> bool:
        """Whether to read it now."""
        if account.error == "auth":
            return False  # refused: not again before a new sign-in, which reloads the integration
        if account.error == "engine" and not self.engine_ok and not asked:
            return False  # what it says could not be filed: the shop is not asked for nothing
        return self._shop_wait(account, asked) <= 0

    @callback
    def _call_account(self, parcel: Parcel) -> None:
        """A mail has just moved this parcel: the account that lists it, or should, is read without waiting for its turn.

        It may have the number that the mail does not give, the stops left or the photo.
        """
        lists = {parcel.account, parcel.followed, parcel.told_by} - {""}
        if lists or parcel.number:
            called = [a for key, a in self.accounts.items() if key in lists]
        else:
            site = (urlsplit(parcel.url).hostname or "").removeprefix("www.")
            shops = {NAMES[AMAZON]: AMAZON, NAMES[VINTED_GO]: VINTED_GO, "Vinted": VINTED_GO}
            called = [a for a in self.accounts.values() if a.data[CONF_SHOP] == shops.get(parcel.shop)]
            called = [a for a in called if a.data.get(CONF_SITE) == site] or called
        for account in called:
            if account.error not in ("auth", "captcha"):
                account.awaited.add(parcel.id)
                account.next_read = min(account.next_read, (account.last_try or 0) + SHOP_AT_ONCE)

    def awaits_account(self, parcel: Parcel) -> bool:
        """An account is about to be read because of this parcel."""
        return any(parcel.id in account.awaited for account in self.accounts.values())

    def _accounts_asked(self) -> dict[str, dict[str, Any]]:
        """When each account was asked, and until when it is left alone: a restart or a change of settings is no reason to insist."""
        now, clock = dt_util.utcnow(), time.monotonic()
        return {
            key: {
                "signed_in": a.data.get("signed_in"), "at": (now - timedelta(seconds=clock - a.last_try)).isoformat(),
                "until": (now + timedelta(seconds=a.next_read - clock)).isoformat() if a.error == "captcha" else "",
                "last_scan": a.last_scan.isoformat() if a.last_scan else "", "found": a.found,
            }
            for key, a in self.accounts.items() if a.last_try is not None and a.error != "auth"
        }

    def _resume_accounts(self, asked: dict[str, dict[str, Any]]) -> None:
        now, clock = dt_util.utcnow(), time.monotonic()
        for key, known in asked.items():
            account, at = self.accounts.get(key), parse(known["at"])
            if not account or not at or at > now or known["signed_in"] != account.data.get("signed_in"):
                continue  # signed in again since: read it at once
            account.last_try = clock - (now - at).total_seconds()
            account.last_scan, account.found = parse(known["last_scan"]), known["found"]
            if (until := parse(known["until"])) and until > now:
                account.error, account.next_read = "captcha", clock + (until - now).total_seconds()
                self._tell_captcha(account)
            elif self._shop_wait(account, True) > 0:
                account.next_read = account.last_try + SHOP_AT_ONCE

    async def _async_scan_shop(
        self, account: ShopAccount, asked: bool, near: Mapping[str, tuple[str, str]] | None = None
    ) -> None:
        """Read an account, less often than the mails: a shop does not expect a program. Or only the parcels in `near`."""
        clock, key = time.monotonic(), account.subentry.subentry_id
        if account.error == "auth" or (near is None and not self._shop_due(account, asked)):
            return
        account.last_try = clock
        if near is None:
            account.awaited.clear()
            account.next_read = clock + SHOP_EVERY - 60  # the timer may be a little early
        done = self._shop_done.setdefault(key, [])
        now = dt_util.utcnow()
        if isinstance(account.client, Amazon):
            account.client.known = {
                p.shipment: (p.url, p.order)
                for p in self.parcels.values() if p.account == key and p.shipment and not p.final
            }
            account.client.mailed = {
                shipment: p.order for p in self.parcels.values()
                if not (p.account or p.number or p.final) and p.order and account.client.is_here(p.url)
                and (shipment := shipment_in(p.url))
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
            self._shop_refuses(account, err, clock)
            return
        except ShopError as err:
            self._forget_stops(key)
            account.error = "unreachable"
            _LOGGER.info("%s could not be read: %s", account.name, err)
            if near is None:
                self._missed(account)
            if near is None and not isinstance(err, ShopAsideError):
                silent = isinstance(err.__cause__, (aiohttp.ClientError, TimeoutError))
                self._failed(key, "no answer" if silent else str(err)[:200], not silent)
            return
        ir.async_delete_issue(self.hass, DOMAIN, f"shop_captcha_{key}")
        odd = self._odd_list(account, parcels, now) if near is None else ""
        whole, complete = bool(account.held) or (near is None and not done), False
        self._held = account.held
        try:
            # The oldest first, as with the mails.
            for told in reversed(parcels):
                try:
                    await self._async_photo(told)
                    await self._async_apply_shop(told, now, key)
                except EngineError:
                    raise
                except Exception as err:  # one parcel must not hide the others, for ever
                    odd = type(err).__name__
                    _LOGGER.debug("A parcel of %s could not be read", account.name, exc_info=True)
                    continue
                if told.done and told.key:
                    done.append(told.key)
            self._leave_to_carrier(key, {told.number for told in parcels if told.tells_all})
            complete = near is None
        except EngineError as err:
            self._engine_state(False, err)
            account.error, account.next_read = "engine", clock + SHOP_NEAR
            return
        finally:
            self._end_reading(account, complete or not whole)
            self._changed()
        del done[:-SHOP_DONE_MAX]
        account.error, account.last_scan = "", dt_util.utcnow()
        if near is None:
            account.found, account.missed = len(parcels), 0
            if odd:
                self._failed(key, odd, True)
            else:
                self._worked(key)

    @callback
    def _missed(self, account: ShopAccount) -> None:
        """An account that cannot be read for long must not leave its parcels without news. It takes them back once it is read."""
        account.missed += 1
        if account.missed >= SHOP_MISSED:
            self._leave_to_carrier(account.subentry.subentry_id)

    def _tell_captcha(self, account: ShopAccount) -> None:
        ir.async_create_issue(
            self.hass, DOMAIN, f"shop_captcha_{account.subentry.subentry_id}", is_fixable=False,
            severity=ir.IssueSeverity.WARNING, translation_key="shop_captcha",
            translation_placeholders={"account": account.label},
        )

    def _shop_refuses(self, account: ShopAccount, err: ShopAuthError | ShopCaptchaError, clock: float) -> None:
        """Only the user can help: sign in again, or answer the CAPTCHA."""
        key = account.subentry.subentry_id
        self._forget_stops(key)
        self._set_aside(key)
        account.error = "auth" if isinstance(err, ShopAuthError) else "captcha"
        if account.error == "captcha":
            account.next_read = clock + SHOP_CAPTCHA
        _LOGGER.warning("%s could not be read: %s", account.name, err)
        if account.error == "captcha":
            self._tell_captcha(account)
            self.async_save_soon()
        else:
            ir.async_delete_issue(self.hass, DOMAIN, f"shop_captcha_{key}")
            self.async_ask_sign_in()
        self._leave_to_carrier(key)
        if account.error == "auth":
            for parcel in self.parcels.values():
                if parcel.told_by == key:
                    parcel.told_more, parcel.told_by = {}, ""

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
                self._forget(twin)  # it was this one all along: finished, or removed by the user
            return
        ordered = twin is not None and twin.stage == ORDERED
        asked = parcel.facts.get("action") if parcel else None
        if parcel is None and twin is None:
            if not self._shop_brings(told, now):
                return
        elif parcel is None and told.shop == NAMES[AMAZON] and told.stage == DELIVERED:
            if await self._async_long_over(told, twin, now):
                return
        carrier = None
        if told.number and (told.by_carrier or not (parcel and (parcel.carrier or parcel.followed))):
            carrier = await self._async_shop_carrier(told)
        if parcel and twin:
            self._combine(parcel, twin, now)
        elif parcel is None:
            parcel = self._shop_parcel(told, twin, carrier, now)
        self._shop_follows(parcel, told, carrier, account)
        if ordered:
            parcel.url = told.url or parcel.url
        self._shop_about(parcel, told, account)
        self._shop_way(parcel, told, account, now)
        self._shop_stage(parcel, told, ordered, now)
        if told.action and parcel.facts["action"] != asked and not parcel.final:
            self._event("action_needed", parcel)

    def _shop_brings(self, told: ShopParcel, now: datetime) -> bool:
        """Whether a parcel that only the account knows is a new one, on its way."""
        if told.stage in (None, DELIVERED):
            # Unknown, or finished before we ever knew about it.
            if told.by_carrier and told.stage == DELIVERED:
                self._ignored[told.number] = None  # said once: a mail read later would bring it back as on its way
            if not told.by_carrier and told.shop == NAMES[VINTED_GO] and (ended := parse(told.ended)):
                self._finish_article(told.contents, ended)
            if told.stage == DELIVERED:
                self._finish_order(told, now)
            return False
        # Without a number, maybe one that we know, or that the user removed.
        return bool(told.number) or not (
            same_order(self.parcels.values(), told.order, set(), told.shop) or f"{told.shop}|{told.order}" in self._ignored
            or f"shipment:{told.key}" in self._ignored
        )

    async def _async_long_over(self, told: ShopParcel, twin: Parcel, now: datetime) -> bool:
        """Whether a parcel that a mail said to be on its way was delivered too long ago to be announced now."""
        ended = parse(told.ended) or await self._async_delivery_day(told)
        if twin.number or twin.id not in self.parcels:
            return True  # completed or removed by the user in the meantime
        # A mail of a later day contradicts that day.
        if not ended or now - ended <= self._keep or (parse(twin.mail_date) or ended) > ended + timedelta(days=1):
            return False
        if told.number:
            self._ignored[told.number] = None
        self._finish_order(told, now)
        del self.parcels[twin.id]
        return True

    def _shop_parcel(self, told: ShopParcel, twin: Parcel | None, carrier: str | None, now: datetime) -> Parcel:
        """The parcel of a number seen for the first time: `twin`, or a new one."""
        ordered, shown = twin is not None and twin.stage == ORDERED, twin is not None and self.is_shown(twin)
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
        return parcel

    @staticmethod
    def _shop_follows(parcel: Parcel, told: ShopParcel, carrier: str | None, account: str) -> None:
        """Who is asked about this parcel from now on: its carrier, or this account."""
        if told.number and not parcel.carrier:
            # No carrier to ask: the shop says where it is.
            parcel.carrier, parcel.followed = carrier, "" if carrier else told.shop
            parcel.needs, parcel.next_check, parcel.error = "", None, ""
        elif told.by_carrier and parcel.number == told.number and parcel.carrier != told.carrier and not parcel.events:
            # Guessed from its number, and that carrier never answered: this one has it.
            parcel.carrier, parcel.choices, parcel.needs, parcel.next_check, parcel.error = told.carrier, [], "", None, ""
        if told.tells_all and parcel.carrier == told.carrier:
            parcel.followed, parcel.needs, parcel.error, parcel.failures = account, "", "", 0

    def _shop_stage(self, parcel: Parcel, told: ShopParcel, ordered: bool, now: datetime) -> None:
        """Move the parcel to where the account says that it is."""
        latest = parse(told.events[0]["time"] if told.events else told.moved) if told.by_carrier else None
        if told.tells_all and not told.events and not told.moved and now - (parse(parcel.mail_date) or now) > MAIL_AHEAD:
            latest = now  # it only says where the parcel is now: true, unless a mail has just said more
        latest = min(latest, now) if latest else None
        if not parcel.advance(told.stage, now) and not self._turn(parcel, told.stage, latest):
            return
        if latest:
            parcel.updated = latest.isoformat()
            parcel.delivered = parcel.updated if parcel.stage == DELIVERED else None
        if parcel.final and (ended := parse(told.ended)) and ended <= now:
            # The real day, and the time to see it from now on.
            parcel.updated, parcel.learned = ended.isoformat(), now.isoformat()
            parcel.delivered = parcel.updated if parcel.stage == DELIVERED else None
        self._tell(parcel, new=ordered)
        parcel.mail_date = now.isoformat()  # what the shop just said is newer than what the carrier's site may show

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

    @staticmethod
    def _shop_about(parcel: Parcel, told: ShopParcel, account: str) -> None:
        """What an account says of the purchase, and what the carrier asks for."""
        parcel.order = parcel.order or told.order
        if told.by_carrier:
            parcel.sender = told.shop or parcel.sender
            parcel.told_more = {k: v for k, v in (("action", told.action), ("hours", told.hours)) if v}
            parcel.told_by = account
            if told.tells_all:
                # The site of the carrier is not asked any more: what it said of the moment would stay for ever.
                parcel.more = {k: v for k, v in parcel.more.items() if k not in ("action", "note", "hours", "returning")}
        else:
            parcel.shop = parcel.shop or told.shop
            parcel.contents, parcel.shipment = told.contents or parcel.contents, told.key or parcel.shipment
            parcel.carrier_text, parcel.account = told.carrier_text or parcel.carrier_text, account
        if told.url and shipment_in(parcel.url):
            parcel.url = told.url  # the page itself, not the link of a mail that leads to it
        parcel.url, parcel.order_url = parcel.url or told.url, parcel.order_url or told.order_url

    @staticmethod
    def _shop_way(parcel: Parcel, told: ShopParcel, account: str, now: datetime) -> None:
        """What an account says of the way: the steps, where to collect the parcel, and when it arrives."""
        follows = bool(parcel.followed) and parcel.followed in (told.shop, account)
        if told.stops is not None or follows or not told.by_carrier:
            parcel.stops = told.stops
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
