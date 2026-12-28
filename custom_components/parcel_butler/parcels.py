"""A parcel, and the parcel list. Nothing here depends on Home Assistant."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta
import re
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
    parcels: list[Parcel], *, order: str, shop: str, text: str, from_carrier: bool, now: datetime, numbered: bool | None
) -> Parcel | None:
    """The parcel a mail is surely about, when its number does not tell. When in doubt: none.

    The order number tells, in the mail of a shop as in the one of any carrier. The name of the shop in the mail of a
    carrier does not, even with a single parcel on its way: it may be about another one, whose mail we never saw.
    `numbered`: only look among those with (True) or without (False) a number, or all of them (None).
    """
    pool = [p for p in parcels if numbered is None or bool(p.number) == numbered]
    if order or from_carrier:
        words = set(re.findall(r"[A-Z0-9][A-Z0-9_/-]*[A-Z0-9]", text.upper())) if from_carrier else set()
        same = [p for p in pool if p.order and (p.order == order or (len(p.order) >= 8 and p.order in words))]
    else:
        # A shop that never gives an order number, such as Vinted, and a single parcel from it.
        # An old mail read again cannot be about a parcel announced after it.
        same = [
            p for p in pool
            if p.shop and p.shop == shop and not p.order and not p.final
            and datetime.fromisoformat(p.added) <= now
            and now - datetime.fromisoformat(p.mail_date or p.added) < timedelta(days=10)
        ]
    return same[0] if len(same) == 1 else None
