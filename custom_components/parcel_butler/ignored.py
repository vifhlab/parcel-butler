"""The list of the mails that gave no parcel, to find out why one was missed. The user turns it on or off.

It stays in the `.storage` folder of Home Assistant, and so in its backups. It is apart from the diagnostics on purpose:
the subject of a mail is personal.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import timedelta
import hashlib
from http import HTTPStatus
import json
import re
from typing import Any

from aiohttp import web

from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, MAX_IGNORED_MAILS
from .mail.codes import without_code
from .mail.parse import Mail
from .mail.senders import carrier_of, known_shop

URL = f"/api/{DOMAIN}/ignored_mails"
LINK_LIFETIME = timedelta(minutes=10)
# Four digits or more, also in groups or among a few capitals: the number of a parcel, an order, a phone...
_NUMBER = re.compile(r"\d(?:[ ./-]?[A-Z]{0,3}\d){3,}")
_ADDRESS = re.compile(r"[\w.+%=-]+@[\w-]+(?:\.[\w-]+)+")


def _masked(subject: str) -> str:
    """Without its codes and addresses, and with zeros in place of the numbers, whose shape matters."""
    text = _ADDRESS.sub("…", without_code(subject))
    return _NUMBER.sub(lambda number: re.sub(r"\d", "0", number[0]), text)


def _sender(address: str) -> str:
    """In full for a shop or a carrier that is known. Anyone else may be a person: only where they write from."""
    if known_shop(address) or carrier_of(address):
        return address
    return f"…@{address.rsplit('@', 1)[1]}" if "@" in address else ""


def _key(mail: Mail) -> str:
    told = mail.message_id or f"{mail.sender}|{mail.subject}|{mail.when}"
    return hashlib.sha256(told.encode("utf-8", "replace")).hexdigest()[:16]


class IgnoredMails:
    """The most recent ones, each once."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._lock = asyncio.Lock()

    @property
    def _store(self) -> Store[dict[str, dict[str, Any]]]:
        """A new one each time: nothing written before can come back from its memory once the file is deleted."""
        return Store(self._hass, 1, f"{DOMAIN}.ignored_mails", private=True)

    async def async_list(self) -> list[dict[str, Any]]:
        """From the first noted to the last."""
        return list((await self._store.async_load() or {}).values())

    async def async_note(self, ignored: Iterable[tuple[Mail, str]], understood: Iterable[Mail], mailbox: str) -> None:
        """Add these mails, with why they were ignored. Those that are understood, now that they are read again, leave."""
        async with self._lock:
            before = await self._store.async_load() or {}
            mails = dict(before)
            for mail in understood:
                mails.pop(_key(mail), None)
            for mail, reason in ignored:
                mails[_key(mail)] = {
                    "date": mail.when.isoformat() if mail.when else None,
                    "mailbox": mailbox,
                    "sender": _sender(mail.sender),
                    "subject": _masked(mail.subject),
                    "reason": reason,
                }
            if mails != before:
                await self._store.async_save(dict(list(mails.items())[-MAX_IGNORED_MAILS:]))

    async def async_clear(self) -> None:
        async with self._lock:
            await self._store.async_remove()


_LIST: HassKey[IgnoredMails] = HassKey(f"{DOMAIN}_ignored_mails")


@callback
def ignored_mails(hass: HomeAssistant) -> IgnoredMails:
    """The same for everyone, so that two changes never cross."""
    if _LIST not in hass.data:
        hass.data[_LIST] = IgnoredMails(hass)
    return hass.data[_LIST]


@callback
def async_download_link(hass: HomeAssistant) -> str:
    """A signed address: it opens in a new tab without signing in again, for ten minutes."""
    return async_sign_path(hass, URL, LINK_LIFETIME)


class IgnoredMailsView(HomeAssistantView):
    """The list as a file, for administrators only."""

    url = URL
    name = f"api:{DOMAIN}:ignored_mails"

    async def get(self, request: web.Request) -> web.Response:
        if not request[KEY_HASS_USER].is_admin:
            return self.json_message("For administrators only", HTTPStatus.FORBIDDEN)
        hass = request.app[KEY_HASS]
        mails = await ignored_mails(hass).async_list()
        version = str((await async_get_integration(hass, DOMAIN)).version)
        return web.Response(
            body=json.dumps({"version": version, "count": len(mails), "mails": mails}, ensure_ascii=False, indent=2),
            content_type="application/json",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="ignored_mails_{dt_util.now():%Y-%m-%d_%H-%M}.json"',
                "Cache-Control": "no-store",
            },
        )
