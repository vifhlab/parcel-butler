"""A parcel, and the parcel list. Nothing here depends on Home Assistant."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
import hashlib
import re
from typing import Any
import uuid

from .const import DELIVERED, FINAL, ORDERED, OUT_FOR_DELIVERY, PENDING, RANK, READY, REGISTERED, SHIPPED
from .mail.items import trim

MAX_EVENTS = 40
MAX_REFERENCES = 100
MIN_REFERENCE = 8  # shorter, it could be anything


# A mail that comes with the shipping one and names the parcel too, but is about its insurance. Not what is quoted: an article.
_BESIDE = re.compile(r"insurance|assurance|versicherung|\bseguro d(?:el?|[ao])\b|assicurazione|verzekering|ubezpieczeni|f[öo]rs[äa]kring|forsikring", re.IGNORECASE)
_QUOTED = re.compile(r"[\"“”«„].*")


def beside(subject: str) -> bool:
    """Is this mail about something else than where the parcel is?"""
    return bool(_BESIDE.search(_QUOTED.sub("", subject)))


@dataclass
class Parcel:
    """A parcel. Without `number`, it is only known from a mail and waits to be completed."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    number: str = ""
    carrier: str | None = None
    choices: list[str] = field(default_factory=list)
    """Possible carriers, when the number fits more than one."""
    name: str = ""
    shop: str = ""
    sender: str = ""
    """Who sent it, as the account at its carrier says: often a company or a warehouse, so any name of the shop is better."""
    order: str = ""
    contents: str = ""
    """What is in it, as the account at the shop says."""
    shipment: str = ""
    """What identifies it at the shop, from the account."""
    followed: str = ""
    """The shop whose account says where it is, when no carrier can: a shop that delivers it itself.
    Or the account at its carrier, by its identifier here, when it tells every step."""
    carrier_text: str = ""
    """The carrier's name, as the shop writes it."""
    references: list[str] = field(default_factory=list)
    """Fingerprints of the references in the mails of its carrier: one may be the order number of a mail still to come."""
    stage: str = PENDING
    status: str = ""
    expected: str | None = None
    expected_from: str | None = None
    """With `expected_until`, the window of the delivery, when it is known: hours of one day, or several days. Alone, the hour."""
    expected_until: str | None = None
    expected_said: str = ""
    """When we were told, as the latest word counts."""
    expected_sure: bool = False
    """Told by what follows the parcel, which knows better than a mail or a shop."""
    hours_said: str = ""
    """When a mail gave the window. Empty if it comes from elsewhere."""
    site: str = ""
    """The last day and window that what follows the parcel gave, and since when: the same again is not news."""
    site_since: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    told_events: list[dict[str, Any]] = field(default_factory=list)
    """The history in an account that does not follow it: the one of its carrier may be shorter, late or missing."""
    told_status: str = ""
    told_expected: str = ""
    """The last day this account gave: only a change is news."""
    account: str = ""
    """The account at a shop that lists it, by its identifier here."""
    pickup: str = ""
    """Where to collect it: the name of the pickup point, then its address."""
    pickup_sure: bool = False
    """Told by its carrier, which knows better than a mail."""
    pickup_until: str | None = None
    """The last day to collect it."""
    url: str = ""
    order_url: str = ""
    """The page of the order, at the shop."""
    shop_link: str = ""
    """A link of the shop that will lead to the number, once the shop has one."""
    shop_session: str = ""
    shop_tries: int = 0
    extra: dict[str, str] = field(default_factory=dict)
    """What else the carrier asks for, given by the user (postcode, phoneDigits...)."""
    more: dict[str, Any] = field(default_factory=dict)
    """What else its carrier said last: duties, what it asks for, the carrier that finishes the way (see answers.py)."""
    told_more: dict[str, Any] = field(default_factory=dict)
    """The same, as the account at its carrier says it."""
    told_by: str = ""
    """This account, by its identifier here."""
    stops: int | None = None
    """How many stops the driver has left before this one, when the account at the shop says it."""
    photo: bool = False
    """The photo of the delivery was kept (see photos.py)."""
    needs: str = ""
    """What is missing: number, carrier, or a field the carrier asks for."""
    mail_date: str | None = None
    message_id: str = ""
    """The first mail about this parcel, by which it is recognized when the mails are read again."""
    shown_id: str = ""
    """The mail that "Open the mail" opens, in `mailbox`: the latest that says where the parcel is."""
    shown_date: str = ""
    mailbox: str = ""
    subject: str = ""
    mail_thread: str = ""
    """Its conversation, at Gmail."""
    mail_link: str = ""
    """Its address, that only Microsoft gives."""
    mail_trashed: bool = False
    """On a phone, Gmail has another address for the mails in the trash."""
    added: str = ""
    updated: str | None = None
    delivered: str | None = None
    learned: str | None = None
    """When its carrier told us that it was finished, to leave the time to see it."""
    closed: bool = False
    """Its carrier was asked for the end of its history, or gave it."""
    quiet: bool = False
    """Found in an old mail, it may have been delivered since: announced once its carrier says that it was not."""
    unsettled: bool = False
    """Brought by mails read again, whose later ones may tell that it is over: it only shows once this is known."""
    notified: str = ""
    """Its steps in the last notification, not to tell them twice."""
    notified_day: str = ""
    step: str = ""
    """The moment of its latest step that the notifications know, told or not. Empty: none yet, so the next one is no news."""
    reminded: str = ""
    """The last day to collect it that was reminded: another one is reminded again."""
    checked: str | None = None
    not_before: str = ""
    """Until when the carrier, or the engine, is to be left alone, even if the parcel gets closer."""
    next_check: str | None = None
    failures: int = 0
    error: str = ""
    reason: str = ""
    """Why the carrier could not be reached, in the engine's word: challenge, timeout..."""

    @classmethod
    def load(cls, data: dict[str, Any]) -> Parcel:
        known = {f.name for f in fields(cls)}
        parcel = cls(**{k: v for k, v in data.items() if k in known})
        parcel.contents = trim(parcel.contents)  # up to 1,000 characters until 0.5.0-beta.2
        return parcel

    def dump(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def final(self) -> bool:
        return self.stage in FINAL

    @property
    def title(self) -> str:
        return self.name or self.shop or self.sender or self.number or self.subject

    @property
    def told_on(self) -> str:
        """When the mail that "Open the mail" opens said where the parcel is. Empty: any mail that says it is better."""
        return "" if beside(self.subject) else self.shown_date

    @property
    def facts(self) -> dict[str, Any]:
        """What else is known beside its stage, from its carrier and from the account."""
        return {**self.told_more, **self.more}

    def has(self, number: str) -> bool:
        """Is it its number, or the one it has at the carrier that finishes the way?"""
        return bool(number) and number in (self.number, self.more.get("local_number"))

    def identify(self, number: str) -> None:
        """Give it its number: an order that has one is a parcel."""
        self.number = number
        if self.stage == ORDERED:
            self.stage = PENDING

    def note(self, words: set[str]) -> None:
        """Keep the references of a carrier's mail."""
        new = sorted(fingerprint(w) for w in words if w != self.number)
        self.references = list(dict.fromkeys([*self.references, *new]))[-MAX_REFERENCES:]

    def absorb(self, other: Parcel, now: datetime) -> bool:
        """Take what `other`, surely the same parcel, knows more. Returns whether the stage moved."""
        self.name = self.name or other.name
        self.shop, self.order = other.shop or self.shop, other.order or self.order
        self.sender = self.sender or other.sender
        self.step = max(self.step, other.step)
        self.carrier = self.carrier or other.carrier
        self.contents, self.shipment = whole(self.contents, other.contents), self.shipment or other.shipment
        self.carrier_text, self.account = self.carrier_text or other.carrier_text, self.account or other.account
        if other.expected and (
            not self.expected or (other.expected_sure, other.expected_said) > (self.expected_sure, self.expected_said)
        ):
            self.expected, self.expected_said, self.expected_sure = other.expected, other.expected_said, other.expected_sure
            self.expected_from, self.expected_until = other.expected_from, other.expected_until
            self.hours_said, self.site, self.site_since = other.hours_said, other.site, other.site_since
        if not self.told_events and not self.told_status:
            self.told_events, self.told_status = other.told_events, other.told_status
            self.told_expected = self.told_expected or other.told_expected
            if other.followed and not self.told_events:
                self.told_events, self.told_status = other.events, other.status
        if other.pickup and (not self.pickup or other.pickup_sure > self.pickup_sure):
            self.pickup, self.pickup_sure = other.pickup, other.pickup_sure
        self.pickup_until = self.pickup_until or other.pickup_until
        self.told_more, self.more = {**other.told_more, **self.told_more}, {**other.more, **self.more}
        self.told_by = self.told_by or other.told_by
        self.url = self.url or other.url
        if not self.shop_link:
            self.shop_link, self.shop_session, self.shop_tries = other.shop_link, other.shop_session, other.shop_tries
        self.order_url = self.order_url or other.order_url
        self.extra = {**other.extra, **self.extra}
        self.references = list(dict.fromkeys([*self.references, *other.references]))[-MAX_REFERENCES:]
        self.added = min(self.added, other.added)
        self.mail_date = max(self.mail_date or "", other.mail_date or "") or None
        if not self.message_id or other.told_on > self.told_on:
            self.shown_id, self.shown_date = other.shown_id or other.message_id, other.shown_date
            self.mailbox, self.subject = other.mailbox, other.subject
            self.mail_thread, self.mail_trashed = other.mail_thread, other.mail_trashed
            self.mail_link = other.mail_link
        self.message_id = self.message_id or other.message_id
        if not self.notified:
            self.notified, self.notified_day = other.notified, other.notified_day
        self.reminded = self.reminded or other.reminded
        return self.advance(other.stage, now)

    def expect(
        self, day: str | None, said: datetime, sure: bool = False, start: str | None = None, end: str | None = None
    ) -> None:
        """Take the day that a source gives, and its window: the carrier's while it answers, or else the latest one."""
        if not day or (self.expected_sure and self.expected and not self.error and not sure):
            return
        if sure:
            told, news = f"{day}|{start or ''}|{end or ''}", False
            if told != self.site:
                self.site, self.site_since, news = told, said.isoformat(), True
            if self.hours_said and (not news or _within(self.expected_from, self.expected_until, start, end)):
                # A mail said better, and the site has nothing new to say.
                self.expected_said, self.expected_sure = said.isoformat(), True
                return
        if sure or not self.expected or said.isoformat() >= self.expected_said:
            self.hours_said = ""
            self.expected, self.expected_said, self.expected_sure = day, said.isoformat(), sure
            self.expected_from, self.expected_until = (None, None) if not start or start == end else (start, end or None)

    def hear(self, day: str, said: datetime, hours: tuple[str, str] | None, same: bool, carrier: bool) -> None:
        """Take the day that a mail gives, and its hours. `same`: it is the day already expected.

        The site of a carrier often gives half a day, when its own mail of the morning gives two hours.
        """
        before, before_said = (self.expected_from, self.expected_until), self.hours_said
        self.expect(day, said)
        if not same and self.expected != day:
            return  # what follows the parcel gives another day
        moment = said.isoformat()
        if hours and moment >= before_said and (
            not self.expected_sure or not self.expected_from
            or (carrier and (moment >= self.site_since or _within(*hours, self.expected_from, self.expected_until)))
        ) and (self.expected_sure or moment >= self.expected_said):
            (self.expected_from, self.expected_until), self.hours_said = hours, moment
            if self.expected and len(self.expected) > 10:
                self.expected = hours[1]
        elif same and not self.expected_from:
            # This mail only repeats the day.
            (self.expected_from, self.expected_until), self.hours_said = before, before_said

    def advance(self, stage: str | None, now: datetime) -> bool:
        """Move the parcel forward from a mail. A mail never moves it backwards."""
        if not stage or RANK.get(stage, 0) <= RANK.get(self.stage, 0):
            return False
        if stage == ORDERED and self.number:
            return False
        if not self.number:
            self.needs = "" if stage == ORDERED else "number"  # nothing to complete before it leaves
        self.stage = stage
        self.updated = now.isoformat()
        if stage == DELIVERED:
            self.delivered = now.isoformat()
        return True


def _within(start: str | None, end: str | None, wide_start: str | None, wide_end: str | None) -> bool:
    """Whether this window is inside the other one. A time without a zone is in the zone of the others."""
    if not (start and end and wide_start and wide_end) or min(map(len, (start, end, wide_start, wide_end))) <= 10:
        return False
    try:
        moments = [datetime.fromisoformat(value) for value in (wide_start, start, end, wide_end)]
    except ValueError:
        return False
    zone = next((m.tzinfo for m in moments if m.tzinfo), None)
    first, *others = (m if m.tzinfo else m.replace(tzinfo=zone) for m in moments)
    return first <= others[0] and others[1] <= others[2]


def _local_day(value: str, now: datetime) -> str:
    """The day of a date or time, in the time zone of `now`."""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value[:10]
    return (moment.astimezone(now.tzinfo) if moment.tzinfo and now.tzinfo else moment).date().isoformat()


def interval(parcel: Parcel, now: datetime) -> timedelta:
    """When to ask the carrier again. The closer the parcel, the more often. `now`: in the time zone of the user."""
    if parcel.stage == OUT_FOR_DELIVERY:
        return timedelta(minutes=15)
    if parcel.expected and _local_day(parcel.expected, now) == now.date().isoformat():
        return timedelta(minutes=30)
    if parcel.stage in (PENDING, SHIPPED, REGISTERED):
        added = datetime.fromisoformat(parcel.added)
        return timedelta(hours=2 if now - added < timedelta(days=3) else 6)
    if parcel.stage == READY:
        return timedelta(hours=2)
    return timedelta(hours=1)


def references(text: str) -> set[str]:
    """What could be an order number in the mail of a carrier, which does not say what its references are."""
    words = re.findall(r"[A-Z0-9][A-Z0-9_/-]*[A-Z0-9]", text.upper())
    return {w for w in words if len(w) >= MIN_REFERENCE and any(c.isdigit() for c in w)}


def fingerprint(reference: str) -> str:
    """Enough to recognize a reference later, without keeping it."""
    return hashlib.sha256(reference.upper().encode()).hexdigest()[:16]


def whole(contents: str, told: str) -> str:
    """The contents already known, unless `told` has the rest: until 0.4.0-beta.6 they were cut at 160 characters."""
    return told if not contents or (158 <= len(contents) <= 160 and told.startswith(contents)) else contents


def article_mark(title: str) -> str:
    """The title of an article, however it is spaced or cut in lines."""
    return " ".join(title.split()).casefold()


def same_article(parcels: Iterable[Parcel], title: str, moving: bool) -> list[Parcel]:
    """The parcels of an article bought on Vinted, whose mails give no order number.

    The seller's whole title is the same in the mails of Vinted, those of Vinted Go and the account. An article is sold
    once, but two can have the same title: the caller does nothing when there are several. `moving`: it is not delivered
    yet, so a delivered one with this title is another purchase.
    """
    if not (mark := article_mark(title)):
        return []
    return [
        p for p in parcels
        if p.shop in ("Vinted", "Vinted Go") and mark == article_mark(p.contents)
        and not (moving and p.final)
    ]


def order_mark(shop: str, order: str) -> str:
    """What stands for an order once its parcel has left the list. A short number says nothing without its shop."""
    return fingerprint(order if len(order) >= MIN_REFERENCE else f"{shop}|{order}")


def _another_shop(one: str, other: str) -> bool:
    """Certainly not the same one. A shop does not always write its name in the same way."""
    first, second = ("".join(c for c in name.casefold() if c.isalnum()) for name in (one, other))
    return bool(first and second) and first not in second and second not in first


def same_order(parcels: Iterable[Parcel], order: str, words: set[str], shop: str = "") -> list[Parcel]:
    """The parcels of the order a mail is about.

    Only the order number tells, in the mail of a shop as in the one of any carrier, whichever came first. The name of
    the shop does not, even with a single parcel on its way: the mail may be about another one, that we never saw.
    `words`: the references in the mail, when a carrier wrote it. `shop`: many shops count their orders from 1000, so a
    short number is that of one shop only.
    """
    mark = fingerprint(order) if len(order) >= MIN_REFERENCE else ""
    return [
        p for p in parcels
        if (p.order and p.order == order and (len(order) >= MIN_REFERENCE or not _another_shop(p.shop, shop)))
        or (p.order and p.order.upper() in words) or (mark and mark in p.references)
    ]
