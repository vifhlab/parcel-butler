"""A parcel, and the parcel list. Nothing here depends on Home Assistant."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
from typing import Any
import uuid

from .const import DELIVERED, FINAL, OUT_FOR_DELIVERY, PENDING, RANK, READY, SHIPPED

MAX_EVENTS = 40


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
    order: str = ""
    stage: str = PENDING
    status: str = ""
    expected: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    url: str = ""
    extra: dict[str, str] = field(default_factory=dict)
    """What else the carrier asks for, given by the user (postcode, phoneDigits...)."""
    needs: str = ""
    """What is missing: number, carrier, or a field the carrier asks for."""
    mailbox: str = ""
    subject: str = ""
    mail_date: str | None = None
    message_id: str = ""
    """The first mail about this parcel, in `mailbox`."""
    added: str = ""
    updated: str | None = None
    delivered: str | None = None
    checked: str | None = None
    next_check: str | None = None
    failures: int = 0
    error: str = ""
    reason: str = ""
    """Why the carrier could not be reached, in the engine's word: challenge, timeout..."""

    @classmethod
    def load(cls, data: dict[str, Any]) -> Parcel:
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})

    def dump(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def final(self) -> bool:
        return self.stage in FINAL

    @property
    def title(self) -> str:
        return self.name or self.shop or self.number or self.subject

    def advance(self, stage: str | None, now: datetime) -> bool:
        """Move the parcel forward from a mail. A mail never moves it backwards."""
        if not stage or RANK.get(stage, 0) <= RANK.get(self.stage, 0):
            return False
        self.stage = stage
        self.updated = now.isoformat()
        if stage == DELIVERED:
            self.delivered = now.isoformat()
        return True


def interval(parcel: Parcel, now: datetime) -> timedelta:
    """When to ask the carrier again. The closer the parcel, the more often."""
    if parcel.stage == OUT_FOR_DELIVERY:
        return timedelta(minutes=15)
    if parcel.expected and parcel.expected[:10] == now.date().isoformat():
        return timedelta(minutes=30)
    if parcel.stage in (PENDING, SHIPPED, "registered"):
        added = datetime.fromisoformat(parcel.added)
        return timedelta(hours=2 if now - added < timedelta(days=3) else 6)
    if parcel.stage == READY:
        return timedelta(hours=2)
    return timedelta(hours=1)


def find_twin(
    parcels: list[Parcel], *, order: str, shop: str, text: str, from_carrier: bool, now: datetime, numbered: bool | None,
    day: str = "",
) -> Parcel | None:
    """The parcel a mail is about, when its number is not enough to tell.

    The order first. Else the shop, but only if a single parcel fits: when in doubt, nothing is merged.
    `numbered`: only look among those with (True) or without (False) a number, or all of them (None).
    `day`: the delivery day given by the mail, to tell apart several parcels of the same shop.
    """
    pool = [p for p in parcels if numbered is None or bool(p.number) == numbered]
    if order:
        for parcel in pool:
            if parcel.order == order:
                return parcel
    # An old mail read again cannot be about a parcel announced after it.
    recent = [
        p for p in pool
        if not p.final and datetime.fromisoformat(p.added) <= now
        and now - datetime.fromisoformat(p.mail_date or p.added) < timedelta(days=10)
    ]
    if from_carrier:
        lowered = text.lower()
        same = [p for p in recent if len(p.shop) >= 3 and p.shop.lower() in lowered]
    else:
        same = [p for p in recent if p.shop and p.shop == shop and not (order and p.order)]
    if len(same) > 1 and from_carrier and day:
        same = [p for p in same if (p.expected or "")[:10] == day]
    return same[0] if len(same) == 1 else None
