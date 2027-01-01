"""A part of the manager: reading the mailboxes."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
import logging
import time
from typing import Any

from homeassistant.const import CONF_EMAIL
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_LOG_IGNORED,
    CONF_LOOKBACK_DAYS,
    CONF_PROVIDER,
    CONF_TENANT,
    CONF_TOKEN,
    DEFAULT_LOOKBACK_DAYS,
    DOMAIN,
    PENDING,
    RANK,
    UNSET_LOG_IGNORED,
)
from .engine import Detection, EngineError
from .ignored import ignored_mails
from .mail.imap import Account, MailAuthError, MailError, MailFolderError, Scan, scan, trashed
from .mail.parse import Mail, read_mail, why_ignored
from .microsoft import Microsoft
from .parcels import Parcel
from .signin import SignInAuthError, SignInError, is_fresh
from .sources import Mailbox, ShopAccount, account_from

_LOGGER = logging.getLogger(__name__)

ENGINE_RETRY = 5 * 60  # seconds before reading again the mails that the engine could not help with
SHOP_LINK_TRIES = 8  # then the link of a shop is given up: after about 9 days


class MailReading:
    """Uses what `Manager` holds."""

    async def async_scan(self, asked: bool = False) -> None:
        """Read every mailbox, then every account at a shop, one after the other. `asked`: by the user, now."""
        self._scanning = True
        try:
            async with self._reading:
                # Refused: a new sign-in loads the integration again, and trying for ever could block the account.
                await self._async_read_sources([b for b in self.mailboxes.values() if b.error != "auth" or asked], False)
                # Chosen after the mails, that may call for an account.
                await self._async_read_sources([a for a in self.accounts.values() if self._shop_due(a, asked)], asked)
        finally:
            self._scanning = False
        self.async_ask_sign_in()

    async def _async_catch_up(self) -> None:
        """Every minute: read what does not wait for the next reading of the mailboxes, which may be hours away.

        The mails that the engine could not help with, now that it answers, and the accounts whose turn has come.
        """
        clock = time.monotonic()
        async with self._reading:
            await self._async_read_sources(
                [b for b in self.mailboxes.values() if b.error == "engine" and self.engine_ok and b.retry <= clock], False
            )
            # Those never read yet are for the first run, after the mails.
            await self._async_read_sources([a for a in self.accounts.values() if a.next_read and self._shop_due(a, False)], False)

    async def _async_read_sources(self, sources: Sequence[Mailbox | ShopAccount], asked: bool) -> None:
        for source in sources:
            if self._leaving:
                return
            try:
                if isinstance(source, Mailbox):
                    await self._async_scan_box(source)
                else:
                    await self._async_scan_shop(source, asked)
            except Exception as err:  # one broken source must not stop the others
                if source.error != "unknown":
                    _LOGGER.exception("Could not read %s", source.name)
                source.error = "unknown"
                self._failed(source.subentry.subentry_id, type(err).__name__, True)
                if isinstance(source, ShopAccount):
                    self._missed(source)
            async_dispatcher_send(self.hass, self.signal)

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
        """Old mails are only right together: the later ones tell what became of an order. So what they say waits for the last one."""
        whole = box.again or bool(box.held) or box.subentry.subentry_id not in self._cursors
        self._held, complete = box.held, False
        try:
            complete = await self._async_scan_folders(box)
        finally:
            self._end_reading(box, complete or not whole)

    async def _async_scan_folders(self, box: Mailbox) -> bool:
        """Returns whether it got to the end."""
        key = box.subentry.subentry_id
        folder_issue = f"mailbox_folder_{key}"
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
                self.async_ask_sign_in()
                return False
            except (MailError, SignInError) as err:
                if isinstance(err, MailFolderError) and err.folder.upper() != "INBOX":
                    # Renamed or deleted since: it would stay unread without a word.
                    ir.async_create_issue(
                        self.hass, DOMAIN, folder_issue, is_fixable=False, severity=ir.IssueSeverity.ERROR,
                        translation_key="mailbox_folder",
                        translation_placeholders={"mailbox": box.label, "folder": err.folder},
                    )
                    self._set_aside(key)
                else:
                    # What the server says may name the user.
                    self._failed(key, "the mail server cannot be read", False)
                box.error = "unreachable"
                _LOGGER.info("%s could not be read: %s", box.name, box.told(err))
                return False
            ir.async_delete_issue(self.hass, DOMAIN, folder_issue)
            try:
                await self._async_read(scans, box)
            except EngineError as err:
                # The cursor stays put: these mails are read again once the engine answers.
                self._engine_state(False, err)
                box.error, box.retry = "engine", time.monotonic() + ENGINE_RETRY
                return False
            before, self._cursors[key] = cursors, {folder: result.cursor for folder, result in scans.items()}
            box.error, box.last_scan = "", dt_util.utcnow()
            if self._cursors[key] != before or any(result.mails for result in scans.values()):
                self._changed()
            if not any(result.more for result in scans.values()):
                box.again = False
                self._worked(key)
                await self._async_find_trashed(box, account)
                await self._async_find_links(box)
                return True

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
            self._forget(parcel)  # it was this one all along: finished, or removed by the user
        elif twin := self._known(first.number):
            self._combine(twin, parcel, now)
        else:
            shown = self.is_shown(parcel)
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
