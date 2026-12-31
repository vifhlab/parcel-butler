"""A part of the manager: what the entities, the card and the events show."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace
from datetime import date, datetime
import re
from typing import Any

from homeassistant.const import CONF_EMAIL
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .answers import opening
from .const import (
    CARRIER_NAMES,
    CONF_GIFT_HIDE_SHOP,
    CONF_GIFT_MODE,
    CONF_PROVIDER,
    CONF_SHARE_MAILS,
    CONF_SHOW_ORDERED,
    CONF_SHOW_UNNUMBERED,
    DEFAULT_GIFT_HIDE_SHOP,
    DEFAULT_GIFT_MODE,
    DEFAULT_SHARE_MAILS,
    DEFAULT_SHOW_ORDERED,
    DEFAULT_SHOW_UNNUMBERED,
    DELIVERED,
    EVENT_PARCEL,
    IN_TRANSIT,
    ORDERED,
    OUT_FOR_DELIVERY,
    PENDING,
    PROBLEMS,
    RANK,
    READY,
    REGISTERED,
)
from .mail.codes import without_code
from .mail.items import shorten
from .mail.providers import mail_url
from .parcels import MAX_EVENTS, Parcel
from .sources import NEW, Mailbox, ShopAccount
from .times import day_of, parse
from .tracking import NOT_FOUND_DAYS

FROM_MAILS = frozenset({"subject", "mail_url", "mail_trashed", "order_url"})  # of a summary, only given on request
MAX_NAME = 160  # a list of articles can be long


class Display:
    """Uses what `Manager` holds."""

    @property
    def _show_unnumbered(self) -> bool:
        return bool(self._settings.get(CONF_SHOW_UNNUMBERED, DEFAULT_SHOW_UNNUMBERED))

    def is_shown(self, parcel: Parcel) -> bool:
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
        """The parcels to show. Those that the settings leave out stay known: they show with their number, or once they ship.

        While mails are read again, each one stays where it was, and those that they bring wait for the end.
        """
        return [p for p in map(self._before_reading, self.parcels.values()) if not p.unsettled and self.is_shown(p)]

    def _before_reading(self, parcel: Parcel) -> Parcel:
        if parcel.id not in self._redone:
            return parcel
        stage, delivered = self._redone[parcel.id]
        return replace(parcel, stage=stage, delivered=delivered)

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
    def kind(parcel: Parcel) -> str:
        return {
            ORDERED: "ordered", OUT_FOR_DELIVERY: "out_for_delivery", READY: "ready_for_pickup", DELIVERED: "delivered",
        }.get(parcel.stage, "problem" if parcel.stage in PROBLEMS else "status_changed")

    @callback
    def _stage_event(self, parcel: Parcel) -> None:
        if parcel.id in self.parcels:
            self._event(self.kind(parcel), parcel)

    @callback
    def _event(self, kind: str, parcel: Parcel) -> None:
        if self._stopped or parcel.quiet or not self.is_shown(parcel):
            return
        for source in (*self.mailboxes.values(), *self.accounts.values()):
            if (held := source.held.get(parcel.id)) is not None:
                # Its mailbox or account is not all read: told at the end, with where it is then.
                if kind in ("action_needed", "problem") and kind not in held:
                    held.append(kind)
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

    def mailbox_label(self, mailbox: str) -> str:
        """The mailbox of a parcel, without its address. Also of an event kept by a version that gave it."""
        return next((b.label for b in self.mailboxes.values() if mailbox in (b.subentry.title, b.label)), "")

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
        ahead = RANK.get(parcel.stage, 0) >= RANK[IN_TRANSIT] and all(e["stage"] in (PENDING, REGISTERED) for e in own)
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

    @property
    def shares_mails(self) -> bool:
        """May the users who are not administrators see the subject and the links of the mails?"""
        return bool(self._settings.get(CONF_SHARE_MAILS, DEFAULT_SHARE_MAILS))

    def without_mails(self, parcel: Parcel) -> dict[str, Any]:
        """The same keys as `whole`, for a user who may not see what the mails give."""
        return {**dict.fromkeys(FROM_MAILS, ""), "mail_trashed": False, **self.summary(parcel)}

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
            "mailbox": self.mailbox_label(parcel.mailbox),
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
        events = [{**e, "text": without_code(e["text"])} for e in self.history(parcel)[0]]
        if not self._shop_hidden:
            return events
        names = (parcel.shop, parcel.sender)
        return [{**e, "text": _unnamed(e["text"], names), "place": _unnamed(e["place"], names)} for e in events]

    def latest_step(self, parcel: Parcel, now: datetime) -> tuple[str, str]:
        """The moment and the words of the latest step at the stage of the parcel. One of another stage is late, or not sure."""
        found = [
            (when.isoformat(), e["text"]) for e in self.steps(parcel)
            if e["stage"] in (None, parcel.stage) and (when := parse(str(e["time"] or ""))) and when <= now
        ]
        return max(found, key=lambda step: step[0], default=("", ""))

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
        for key in ("status", "note"):
            data[key] = without_code(data.get(key) or "")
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

    @callback
    def _end_reading(self, source: Mailbox | ShopAccount, tell: bool) -> None:
        """Announce what a reading found, or keep it until one gets to the end."""
        self._held = None
        if not tell:
            self.async_save_soon()
            return
        held, source.held = source.held, {}
        brought = [p for key in held if (p := self.parcels.get(key)) and p.unsettled]
        if brought:
            self._clean()  # before they show: some are already over
        for parcel in brought:
            parcel.unsettled = False
        for key, kinds in held.items():
            # Brought back by its mails, read again, although the account said that it was delivered: about to be dropped.
            if (parcel := self.parcels.get(key)) and (parcel.number or parcel.final or not self._shop_finished(parcel.url)):
                self._announce(parcel, NEW in kinds)
                for kind in kinds:
                    if kind != NEW and not parcel.final and kind != self.kind(parcel):
                        self._event(kind, parcel)
        for parcel in brought:
            parcel.unsettled = parcel.quiet  # until its carrier answers

    @callback
    def _announce(self, parcel: Parcel, new: bool) -> None:
        """Say where a parcel is after a reading, and not each step it went through before."""
        now = dt_util.utcnow()
        if parcel.final and self._expired(parcel, now):
            return
        kind = self.kind(parcel)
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
            kinds = self._held.setdefault(parcel.id, [])
            if new and NEW not in kinds:
                kinds.append(NEW)


def _unnamed(text: str, names: Collection[str]) -> str:
    """A text without the names of the shop. A short name is only recognized as it is written: it can be a word."""
    for name in filter(None, names):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "…", text, flags=0 if len(name) < 4 else re.IGNORECASE)
    return text


def _minute(value: Any) -> datetime | None:
    """A shop does not give the seconds."""
    when = parse(str(value)) if value else None
    return when and when.replace(second=0, microsecond=0)
