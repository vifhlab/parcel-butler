"""A part of the manager: filing what a mail says, with the parcel it is surely about."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from .const import DELIVERED, ORDERED, OUT_FOR_DELIVERY, PENDING, RANK
from .engine import Detection, ShopLinks
from .mail.parse import CANCELLED, LABEL, LINK, PATTERN, Candidate, Mail, Reading, is_shared_page
from .parcels import Parcel, beside, references, same_article, same_order, whole
from .photos import MAX_BYTES, async_download, image_type
from .shops.amazon import shipment_in
from .sources import Found, shop_session
from .times import day_of, parse


@dataclass(frozen=True)
class _Said:
    """A mail, with what goes with it all along its filing."""

    mail: Mail
    reading: Reading
    mailbox: str
    when: datetime
    words: set[str]
    again: bool
    """It was read before, and is only about one parcel: what it lists replaces what an earlier version understood."""

    @property
    def moving(self) -> bool:
        return self.reading.stage not in (None, DELIVERED)


def _likely(seen: Detection, reading: Reading) -> str | None:
    """The carrier of a number: a certain one, or the only possible one that the mail names."""
    if seen.sure and seen.carrier:
        return seen.carrier
    if reading.carrier and reading.carrier in seen.candidates:
        return reading.carrier
    same = [c for c in seen.candidates if c in reading.family]
    return same[0] if len(same) == 1 else None  # the only one of this brand that has such numbers


def _number_in(candidate: Candidate, seen: Detection, reading: Reading, found: Collection[str]) -> Found | None:
    """The number that a mail gives in one place, if it is surely one. `found`: those that it already gave."""
    number = seen.number if candidate.kind == LINK or seen.number else candidate.text
    if not number or number in found:
        return None
    choices, carrier = seen.candidates, _likely(seen, reading)
    if candidate.kind == LINK:
        # A carrier link carries its number. A help or home page link gives none.
        if not seen.from_link or not seen.sure:
            return None
    elif candidate.kind == PATTERN:
        # A bare number can be anything: only a certain one, or one shaped like its sender's, counts.
        if not seen.sure and (found or not (reading.from_carrier and carrier)):
            return None
    elif not carrier and not choices:
        carrier = reading.carrier
    if candidate.kind in (LABEL, PATTERN) and any(number in other or other in number for other in found):
        return None
    if not carrier and len(choices) == 1:
        carrier = choices[0]
    return Found(number, carrier, choices if not carrier else (), seen.url)


class MailFiling:
    """Uses what `Manager` holds."""

    async def _async_numbers(self, reading: Reading) -> list[Found]:
        """Have the engine confirm the possible numbers."""
        found: dict[str, Found] = {}
        for candidate in reading.candidates:
            if len(found) >= 6:
                break
            seen = await self.engine.detect(candidate.text)
            if one := _number_in(candidate, seen, reading, found):
                found[one.number] = one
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
        # Most of these mails only lead to a page that asks to sign in: they have links, and none is to be opened.
        self.links["mails_with_tracking_page"] += bool(told.opened or found)
        self.links["mails_with_number"] += bool(found)
        self._count_links(told)
        return list(found.values()), told

    def _count_links(self, told: ShopLinks) -> None:
        if not told.answered:
            self.links["not_answered"] += 1
        self.links.update(f"page: {page}" for page in told.opened)

    async def async_apply(self, mail: Mail, reading: Reading, mailbox: str) -> str:
        """File what a mail says. Returns why nothing was made of it, empty if something was."""
        now = dt_util.utcnow()
        when = dt_util.as_utc(mail.when) if mail.when and mail.when.tzinfo else now
        when = min(when, now)
        if reading.stage in (ORDERED, CANCELLED):
            return self._apply_order(mail, reading, mailbox, when, now)
        numbers = await self._async_numbers(reading)
        words = references(f"{mail.subject} {mail.text[:3000]}") if reading.from_carrier else set()
        said = _Said(mail, reading, mailbox, when, words, mail.message_id in self._seen and len(numbers) < 2)
        if reading.photo:
            await self._async_mail_photo(said, numbers)
        related = self._related(said, bool(numbers))
        # Delivered before this mail announces the next one: the order comes in several parcels.
        incomplete = [
            p for p in related if not p.number and not (said.moving and p.final and when > (parse(p.delivered) or when))
        ]

        later = ShopLinks()
        if not numbers and reading.shop_links and not any(p.number for p in related) and not self._over(mail, reading, when):
            numbers, later = await self._async_linked(reading)
        if not incomplete and mail.message_id:
            # The parcel this mail brought when it gave no number, now that it is read again.
            incomplete = [p for p in self.parcels.values() if p.message_id == mail.message_id and not p.number and not p.final]

        if numbers:
            # Several at once: only the first one can be the parcel that was waited for.
            twins = [incomplete[0] if len(incomplete) == 1 else None, *[None] * (len(numbers) - 1)]
            why = [self._file_number(said, found, twin) for found, twin in zip(numbers, twins, strict=True)]
            return "" if "" in why else why[-1]
        if reading.stage is None:
            return self._file_day(said, related)
        return self._file_unnumbered(said, related, later, now)

    async def _async_mail_photo(self, said: _Said, numbers: list[Found]) -> None:
        """Keep the photo of the delivery, before it is announced. Only when it is surely the one of this parcel."""
        if len(numbers) > 1:
            return
        parcel = self._known(numbers[0].number) if numbers else None
        if not parcel:
            if numbers and numbers[0].number in self._ignored:
                return
            related = [p for p in self._related(said, bool(numbers)) if not (numbers and p.number)]
            parcel = related[0] if len(related) == 1 else None
        if not parcel or parcel.photo:
            return
        photo: bytes | str | None = said.reading.photo
        if isinstance(photo, str):
            async with shop_session(self.hass) as session:
                photo = await async_download(session, photo, only_there=True)
        if photo and len(photo) <= MAX_BYTES and image_type(photo):
            await self.photos.async_save(parcel.id, photo)
            parcel.photo = True
            self._changed()

    def _related(self, said: _Said, numbered: bool) -> list[Parcel]:
        """The parcels that this mail may be about, by its order or by the title of the article."""
        reading = said.reading
        related = same_order(self.parcels.values(), reading.order, said.words, reading.shop)
        if shipment := shipment_in(reading.track_url):
            # Amazon says which parcel of the order: this one if we know it, and never another one.
            theirs = {p.id: p.shipment or shipment_in(p.url) for p in related}
            related = [p for p in related if theirs[p.id] == shipment] or [
                p for p in related if not theirs[p.id] or p.stage == ORDERED
            ]
        if not related and reading.article:
            related = same_article(self.parcels.values(), reading.article, said.moving)
            if numbered and any(p.number for p in related):
                related = []  # another number for this title: another purchase
        return related

    def _file_number(self, said: _Said, found: Found, twin: Parcel | None) -> str:
        """One number of a mail. `twin`: the parcel without a number that it surely is. Returns why it was left out."""
        reading, when = said.reading, said.when
        if found.number in self._ignored:
            if twin:
                # It was this one all along: finished, or removed by the user. The mail that brought it has no number,
                # and would bring it back for good once this one is deleted, or its folder no longer read.
                self._forget(twin)
            return "removed_or_finished"
        parcel = self._known(found.number)
        if parcel and twin:
            self._combine(parcel, twin, when)
        if parcel:
            self._mail_carrier(parcel, found, reading)
        elif reading.stage == DELIVERED:
            # Delivered before we ever knew about it: nothing to track.
            if twin:
                twin.identify(found.number)
                twin.carrier, twin.needs = found.carrier or twin.carrier, ""
                twin.url = twin.url or found.url
                self._follow_mail(twin, said)
            self._ignored[found.number] = None
            return "" if twin else "already_delivered"
        else:
            parcel = self._numbered(said, found, twin)
        self._complete(parcel, reading, said.words, said.again)
        parcel.url = parcel.url or found.url
        self._follow_mail(parcel, said)
        return ""

    def _numbered(self, said: _Said, found: Found, twin: Parcel | None) -> Parcel:
        """The parcel of a number seen for the first time: `twin`, or a new one."""
        if not twin:
            parcel = self._new(said.mail, said.reading, said.mailbox, said.when)
            parcel.number, parcel.carrier, parcel.choices = found.number, found.carrier, list(found.choices)
            self.parcels[parcel.id] = parcel
            self._tell(parcel, new=True)
            return parcel
        ordered, shown = twin.stage == ORDERED, self.is_shown(twin)
        if ordered:
            twin.contents = said.reading.contents or twin.contents  # it may be only a part of the order
        twin.identify(found.number)
        twin.carrier, twin.choices = found.carrier, list(found.choices)
        twin.needs, twin.next_check = "", None
        if ordered or not shown:
            self._tell(twin, new=True)  # nobody has heard of it until now
        return twin

    def _file_day(self, said: _Said, related: list[Parcel]) -> str:
        """A mail that says nothing new on where the parcel is, but maybe on when it arrives."""
        if len(related) != 1 or related[0].final:
            return "no_parcel_for_it"
        self._complete(related[0], said.reading, said.words, said.again)
        if said.reading.expected:
            self._mail_day(related[0], said.reading.expected, said.reading, said.when)
        return ""

    def _file_unnumbered(self, said: _Said, related: list[Parcel], later: ShopLinks, now: datetime) -> str:
        """A mail without a number: either a parcel we know, or one to complete by hand."""
        mail, reading, when = said.mail, said.reading, said.when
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
                parcel.carrier = parcel.carrier or reading.carrier
                if not parcel.url or (shipment_in(reading.track_url) and not (parcel.shipment or shipment_in(parcel.url))):
                    parcel.url = reading.track_url  # the page of the parcel, rather than any other of the shop
            self._complete(parcel, reading, said.words, said.again)
            self._ask_later(parcel, later)
            self._follow_mail(parcel, said)
            return ""
        if reading.stage == DELIVERED:
            return "already_delivered"
        if self._over(mail, reading, when):
            return "removed_or_finished"
        parcel = self._new(mail, reading, said.mailbox, when)
        if self._overdue(replace(parcel, stage=reading.stage), now):
            return "too_old"
        parcel.carrier, parcel.needs = reading.carrier, "number"
        parcel.url = reading.track_url
        self._complete(parcel, reading, said.words, said.again)
        self._ask_later(parcel, later)
        self._mail_stage(parcel, reading, when)
        self.parcels[parcel.id] = parcel
        self._tell(parcel, new=True)
        return ""

    def _follow_mail(self, parcel: Parcel, said: _Said) -> None:
        """Where the mail says that the parcel is, and the mail to open."""
        self._mail_link(parcel, said.mail, said.reading, said.mailbox, said.when)
        self._mail_stage(parcel, said.reading, said.when)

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
            self._complete(parcel, reading, set(), mail.message_id in self._seen)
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
        self._complete(parcel, reading, set(), mail.message_id in self._seen)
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
    def _complete(parcel: Parcel, reading: Reading, words: set[str], again: bool) -> None:
        """Whatever a mail adds, to be found by the next one."""
        parcel.shop = parcel.shop or reading.shop
        parcel.carrier_text = parcel.carrier_text or reading.carrier_text
        parcel.order = parcel.order or reading.order
        told = reading.article or reading.contents
        if (
            again and not parcel.account and len(told) > len(parcel.contents)
            and (reading.stage != ORDERED or parcel.stage == ORDERED)  # the order can have more than this parcel
        ):
            # An earlier version may have missed an article.
            parcel.contents = told
        parcel.contents = whole(parcel.contents, told)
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
        parcel.unsettled = parcel.unsettled and other.unsettled
        if other.photo and not parcel.photo:
            parcel.photo = True
            self.hass.async_create_task(self.photos.async_move(other.id, parcel.id))
        if parcel.absorb(other, when):
            self._tell(parcel)

    @staticmethod
    def _ignored_key(reading: Reading | Parcel) -> str:
        return f"{reading.shop}|{reading.order}" if reading.order else ""

    def _new(self, mail: Mail, reading: Reading, mailbox: str, when: datetime) -> Parcel:
        return Parcel(
            shop=reading.shop, order=reading.order, mailbox=mailbox, subject=mail.subject[:160],
            mail_date=when.isoformat(), added=when.isoformat(), message_id=mail.message_id,
            mail_thread=mail.thread, shown_id=mail.message_id, shown_date=when.isoformat() if reading.stage else "",
            expected=reading.expected.isoformat() if reading.expected else None,
            expected_said=when.isoformat() if reading.expected else "",
            unsettled=any(box.again and box.subentry.title == mailbox for box in self.mailboxes.values()),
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
        if parcel.advance(reading.stage, when):
            self._call_account(parcel)
            if RANK.get(parcel.stage, 0) > known:
                self._tell(parcel, new=ordered)
        parcel.mail_date = max(parcel.mail_date or "", when.isoformat())
