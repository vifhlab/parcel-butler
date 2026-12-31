"""A part of the manager: telling the user when a source that worked can no longer be read."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from urllib.parse import urlencode

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN, ISSUES_URL
from .health import ONLINE, Health
from .parcels import Parcel
from .shops import ShopParcel
from .sources import ShopAccount
from .times import parse

_LOGGER = logging.getLogger(__name__)

RECENT = timedelta(days=10)  # a parcel with news since then should still be known where it was


class Watching:
    """Uses what `Manager` holds."""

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
        self.async_save_soon()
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
