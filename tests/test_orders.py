"""Orders that have not shipped yet: from the mail that confirms them to the parcel."""

from datetime import timedelta

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.mail.parse import open_mail

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_integration import act, count, parcels, press_reread, read
from .test_shops import amazon_parcel, again, new_shop, shipped_mail, told, vinted_parcel  # noqa: F401

ORDER = "404-1234567-1234567"


def mail(subject: str, ident: str, days_ago: float, text: str = "", sender: str = "Amazon.fr <confirmation-commande@amazon.fr>"):
    return raw(sender, subject, text or f"{subject}\nN° de commande\n{ORDER}", ident=f"<{ident}@test>",
               when=dt_util.utcnow() - timedelta(days=days_ago))


ORDERED = mail("Commandé : « Lampe »", "ordered", 3)
SHIPPED = mail("Expédié : « Lampe »", "shipped", 1)
NUMBERED = mail("Expédié : « Lampe »", "numbered", 1, f"Votre colis a été expédié.\nN° de commande\n{ORDER}\nNuméro de suivi : {UPS}")
CANCELLED = mail("Votre commande a été annulée", "cancelled", 1, f"N° de commande\n{ORDER}")


def box(*mails):
    return read(*map(open_mail, mails))


def kinds(events) -> list[str]:
    return [e.data["type"] for e in events]


async def test_an_order_becomes_a_parcel(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = box(ORDERED)
    await new_entry(MAILBOX)
    (order,) = await parcels(hass)
    assert (order["stage"], order["needs"], order["order"]) == ("ordered", "", ORDER)
    assert (count(hass, "to_complete"), kinds(events)) == (0, ["ordered"])

    inbox.return_value = box(SHIPPED)
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["id"], parcel["stage"], parcel["needs"]) == (order["id"], "shipped", "number")
    assert kinds(events) == ["ordered", "number_missing"]


async def test_an_order_that_ships_with_its_number(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = box(ORDERED)
    await new_entry(MAILBOX)
    inbox.return_value = box(NUMBERED)
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["stage"], parcel["needs"]) == (UPS, "in_transit", "")
    assert kinds(events)[:2] == ["ordered", "added"]


@pytest.mark.parametrize("news", [SHIPPED, NUMBERED])
async def test_a_confirmation_read_last_changes_nothing(hass, engine, inbox, new_entry, news) -> None:
    inbox.return_value = box(news)
    await new_entry(MAILBOX)
    (before,) = await parcels(hass)
    inbox.return_value = box(ORDERED)
    await act(hass, "refresh")
    (after,) = await parcels(hass)
    assert {k: after[k] for k in ("id", "stage", "number", "subject")} == {k: before[k] for k in ("id", "stage", "number", "subject")}


async def test_orders_kept_aside(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = box(ORDERED)
    entry = await new_entry(MAILBOX, show_ordered=False)
    assert (await parcels(hass), kinds(events), len(entry.runtime_data.parcels)) == ([], [], 1)
    inbox.return_value = box(SHIPPED)
    await act(hass, "refresh")
    assert [p["stage"] for p in await parcels(hass)] == ["shipped"]
    assert kinds(events) == ["number_missing"]


async def test_a_cancelled_order_leaves(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = box(ORDERED)
    await new_entry(MAILBOX)
    inbox.return_value = box(CANCELLED)
    await act(hass, "refresh")
    assert await parcels(hass) == []


async def test_a_cancellation_does_not_touch_what_has_left(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = box(SHIPPED, CANCELLED)
    await new_entry(MAILBOX)
    assert [p["stage"] for p in await parcels(hass)] == ["shipped"]


async def test_an_order_that_never_ships_leaves(hass, engine, inbox, new_entry) -> None:
    """Even when unconfirmed parcels are kept. If it ships after all, it comes back."""
    inbox.return_value = box(ORDERED)
    entry = await new_entry(MAILBOX)
    (order,) = entry.runtime_data.parcels.values()
    order.expected, order.mail_date = None, (dt_util.utcnow() - timedelta(days=29)).isoformat()
    entry.runtime_data._clean()
    assert len(await parcels(hass)) == 1
    order.mail_date = (dt_util.utcnow() - timedelta(days=32)).isoformat()
    entry.runtime_data._clean()
    assert await parcels(hass) == []
    inbox.return_value = box(SHIPPED)
    await act(hass, "refresh")
    assert [p["stage"] for p in await parcels(hass)] == ["shipped"]


async def test_mails_read_again(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = box(ORDERED, SHIPPED)
    await new_entry(MAILBOX)
    events = async_capture_events(hass, "parcel_butler_event")
    await press_reread(hass)
    assert [(p["stage"], p["needs"]) for p in await parcels(hass)] == [("shipped", "number")]
    assert not events


async def test_a_removed_order_stays_away(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = box(ORDERED)
    await new_entry(MAILBOX)
    (order,) = await parcels(hass)
    await act(hass, "remove_parcel", parcel=order["id"])
    await press_reread(hass)
    assert await parcels(hass) == []


# --- With the accounts ---


async def test_the_account_follows_the_order(hass, new_shop, told) -> None:  # noqa: F811
    """The same order in the mail and in the account, whose shipment changes when it leaves."""
    told.return_value = [amazon_parcel(stage="ordered", key="EARLY", url="https://www.amazon.fr/x?shipmentId=EARLY")]
    entry = await new_shop(ORDERED)
    (order,) = await parcels(hass)
    assert (order["stage"], order["contents"]) == ("ordered", "A lamp")
    told.return_value = [amazon_parcel(number=UPS)]
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["id"], parcel["number"]) == (order["id"], UPS)
    assert "SHIP1" in entry.runtime_data.parcels[parcel["id"]].url


async def test_an_order_in_several_parcels(hass, new_shop, told) -> None:  # noqa: F811
    waiting = {"alone": False, "stage": "ordered"}
    told.return_value = [amazon_parcel(**waiting), amazon_parcel(key="SHIP2", **waiting)]
    entry = await new_shop(ORDERED)
    assert len(await parcels(hass)) == 1
    told.return_value = [
        amazon_parcel(alone=False, number=UPS), amazon_parcel(alone=False, key="SHIP2", number="FR123456789", own_delivery=True),
    ]
    await again(hass, entry)
    assert {p["number"] for p in await parcels(hass)} == {UPS, "FR123456789"}
    assert len(await parcels(hass)) == 2


async def test_the_account_alone(hass, new_shop, told) -> None:  # noqa: F811
    told.return_value = [amazon_parcel(stage="ordered")]
    entry = await new_shop()
    assert [(p["stage"], p["needs"]) for p in await parcels(hass)] == [("ordered", "")]
    told.return_value = [amazon_parcel(stage="shipped")]
    await again(hass, entry)
    assert [(p["stage"], p["needs"]) for p in await parcels(hass)] == [("shipped", "number")]


async def test_a_confirmation_read_after_the_delivery(hass, inbox, new_shop, told) -> None:  # noqa: F811
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True)]
    await new_shop()
    inbox.return_value = box(ORDERED)
    await act(hass, "refresh")
    assert await parcels(hass) == []


async def test_a_purchase_on_vinted(hass, new_shop, told) -> None:  # noqa: F811
    receipt = mail("Ton reçu pour la commande « Pin's d'été »", "receipt", 2, "Ton paiement a été reçu.", "Vinted <no-reply@vinted.fr>")
    entry = await new_shop(receipt)
    (order,) = await parcels(hass)
    assert (order["stage"], order["contents"]) == ("ordered", "Pin's d'été")
    told.return_value = [vinted_parcel()]
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["id"], parcel["number"]) == (order["id"], "1795000000000067")


async def test_a_delivered_order_read_again_is_not_announced(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    """Its mails say that it was ordered, then sent. The account already said that this shipment, one of several, was delivered."""
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True, alone=False)]
    await new_shop(show_unnumbered=True, keep_unconfirmed=True)
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = box(ORDERED, shipped_mail(order=ORDER))
    await press_reread(hass)
    assert (await parcels(hass), kinds(events)) == ([], [])
