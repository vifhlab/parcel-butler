"""The mailboxes and the accounts at shops and carriers, and how to open them."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
import logging
import re
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .const import CONF_FOLDERS, CONF_PROVIDER, CONF_SHOP, CONF_SITE
from .mail.imap import Account
from .mail.providers import PROVIDERS, usernames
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
    ShopError,
)
from .shops.airmee import Airmee
from .shops.amazon import Amazon
from .shops.dhl_account import DhlAccount
from .shops.inpost import InPost
from .shops.instabox import Instabox
from .shops.postnl import PostNL
from .shops.swiss_post import SwissPost
from .shops.vinted_go import VintedGo

_LOGGER = logging.getLogger(__name__)


class Outdated(Exception):
    """The carrier's answer is about what the parcel no longer is."""


NEW = "new"


@dataclass
class Mailbox:
    """The state of a mailbox."""

    subentry: ConfigSubentry
    last_scan: datetime | None = None
    error: str = ""
    found: int = 0
    again: bool = False
    """Read the mails again, even those already read."""
    rereading: bool = False
    """The user asked for it, and it is not over: this takes minutes, and has to show."""
    held: dict[str, list[str]] = field(default_factory=dict)
    """The parcels to announce once a reading gets to the end, with what else to say of each: `NEW`, or an event."""
    label: str = ""
    """What everyone may read: its title is the address of the user. See `label`."""
    link_token: dict[str, Any] | None = None
    """To ask Microsoft for the address of a mail. Empty if the user has not allowed it, None before it is asked."""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    retry: float = 0
    """On the monotonic clock: when to read it again, after the engine did not answer."""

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
    label: str = ""
    """What everyone may read: its title may be the address or the phone number of the user. See `label`."""
    next_read: float = 0
    """On the monotonic clock."""
    last_try: float | None = None
    """The same, for the last time the account was asked, whatever it answered."""
    missed: int = 0
    """How many readings failed in a row."""
    awaited: set[str] = field(default_factory=set)
    """The parcels that a mail has just told something about, and that the next reading may complete."""
    held: dict[str, list[str]] = field(default_factory=dict)
    """As for a mailbox."""

    @property
    def name(self) -> str:
        """For the logs and the public reports: its title has the address or the phone number of the user."""
        name, site = NAMES[self.data[CONF_SHOP]], self.data.get(CONF_SITE)
        return f"{name} ({site})" if site else name


def label(sources: Iterable[Mailbox | ShopAccount]) -> None:
    """Name them after their provider, with a number from the second of the same one."""
    seen: Counter[str] = Counter()
    for source in sources:
        seen[source.name] += 1
        source.label = source.name if seen[source.name] == 1 else f"{source.name} {seen[source.name]}"


@dataclass(frozen=True)
class Found:
    number: str
    carrier: str | None
    choices: tuple[str, ...]
    url: str = ""


type Client = Amazon | VintedGo | DhlAccount | InPost | PostNL | SwissPost | Airmee | Instabox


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
