"""Accounts at shops and carriers: what they say of the parcels on their way, on top of the mails."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

AMAZON = "amazon"
VINTED_GO = "vinted_go"
DHL = "dhl"
INPOST = "inpost"
POSTNL = "postnl"
SWISS_POST = "swiss_post"
AIRMEE = "airmee"
INSTABOX = "instabox"
NAMES = {
    AMAZON: "Amazon", VINTED_GO: "Vinted Go", DHL: "DHL", INPOST: "InPost", POSTNL: "PostNL", SWISS_POST: "Swiss Post",
    AIRMEE: "Airmee", INSTABOX: "Instabox",
}

CONF_MARKET = "market"


class ShopError(Exception):
    """The shop could not be read: try again later."""


class ShopAuthError(ShopError):
    """The shop refuses the sign-in, or no longer accepts the one that was saved."""


class ShopCodeError(ShopAuthError):
    """What the user just entered is refused: the code, or the address or number to send it to."""


class ShopCaptchaError(ShopError):
    """The shop asks to prove that a person is there. We stop: this check is never bypassed."""


class ShopAsideError(ShopError):
    """Not read, but nothing says that the shop changed: a single odd page, or terms that the user must accept first."""


def check_fields(name: str, listed: list[dict[str, Any]], *fields: str) -> None:
    """Parcels that all lack a field: the shop changed its answer. Without this, it would look like an empty list."""
    if listed and not any(all(field in raw for field in fields) for raw in listed):
        raise ShopError(f"{name} answered with parcels without {' and '.join(fields)}")


@dataclass(frozen=True)
class ShopParcel:
    """A parcel as the account shows it."""

    key: str
    """What identifies it at the shop, from one reading to the next."""
    shop: str
    """Its name. For an account at a carrier, the sender's, if there is one."""
    number: str = ""
    carrier: str = ""
    """The carrier's identifier in the engine's catalog, when it is certain."""
    carrier_text: str = ""
    """The carrier's name, as the shop writes it."""
    own_delivery: bool = False
    """The shop delivers it itself: no carrier's site knows its number."""
    order: str = ""
    alone: bool = False
    """The only parcel of its order, or on its way with this title at Vinted Go."""
    contents: str = ""
    stage: str | None = None
    """None: unknown."""
    done: bool = False
    """Nothing more to expect from the shop."""
    ended: str = ""
    """When it finished, if the shop says it."""
    moved: str = ""
    """When it came to this stage, for an account at a carrier that gives no steps."""
    status: str = ""
    expected: str | None = None
    expected_from: str = ""
    """With `expected_until`, the window of the delivery: hours of one day, or several days. Alone, the hour."""
    expected_until: str = ""
    pickup: str = ""
    """Where to collect it: the name of the pickup point, then its address."""
    pickup_until: str = ""
    """The last day to collect it."""
    events: list[dict[str, Any]] = field(default_factory=list)
    hours: dict[str, Any] = field(default_factory=dict)
    """The opening hours of the pickup point, as the engine writes them."""
    action: str = ""
    """What the carrier waits for, one of `answers.ACTIONS`."""
    stops: int | None = None
    """How many stops its driver has left before this one."""
    photo: str = ""
    """The address of the photo taken at the delivery. It does not live long."""
    order_url: str = ""
    url: str = ""
    by_carrier: bool = False
    """The account is at the carrier itself."""
    tells_all: bool = False
    """This carrier's account gives every step: its site does not need to be asked too."""
