"""A reading that stops halfway announces nothing: only the later mails tell what became of an old order."""

from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import EngineError

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_integration import press_reread
from .test_notifications import bell, later, notified, said, wants  # noqa: F401
from .test_orders import box
from .test_shops import again, amazon_parcel, new_shop, no_pause, told  # noqa: F401


def mail(subject: str, text: str, days_ago: float, sender: str = "Shop <info@shop.example>") -> bytes:
    return raw(sender, subject, text, when=dt_util.utcnow() - timedelta(days=days_ago))


ORDER = "N° de commande\n171-7654321-1234567\n"
AMAZON = "Amazon.fr <confirmation-commande@amazon.fr>"
OLD = (
    mail("Commandé : « La Cage »", f"Merci pour votre commande.\n{ORDER}", 6, AMAZON),
    mail("Votre commande a été expédiée", "Commande n° 2212345678. Votre colis est en route.", 5),
    mail("Votre colis est en route", f"Commande n° 2212345678. Numéro de suivi : {UPS}", 4),
    mail("Votre commande a été annulée", ORDER, 3, AMAZON),
)
STEPS = ("ordered", "number_missing", "added")


@pytest.fixture
def cut(engine):
    """The engine stops answering at the first number."""
    return lambda: patch.object(engine, "detect", AsyncMock(side_effect=EngineError("engine_busy")))


def kinds(events) -> list[str]:
    found = [e.data["type"] for e in events]
    events.clear()
    return found


async def test_mails_read_again_halfway(hass, engine, inbox, bell, notified, cut) -> None:  # noqa: F811
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await notified(wants(*STEPS), box=True)
    inbox.return_value = box(*OLD)
    with cut(), pytest.raises(HomeAssistantError):
        await press_reread(hass)
    await later(hass, entry, 40)
    assert (said(bell), kinds(events)) == ([], [])
    # The next reading goes to the end.
    await entry.runtime_data.async_scan()
    await entry.runtime_data.async_track_due()
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, entry)
    assert [message for _, message in said(bell)] == ["New parcel to follow"]
    assert "ordered" not in (told_of := kinds(events)) and "number_missing" not in told_of


async def test_a_restart_goes_on_with_it(hass, engine, inbox, bell, notified, cut) -> None:  # noqa: F811
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await notified(wants(*STEPS), box=True)
    inbox.return_value = box(*OLD)
    await press_reread(hass)  # all of them are known from now on
    kinds(events)
    entry.runtime_data.parcels.clear()
    with cut(), pytest.raises(HomeAssistantError):
        await press_reread(hass)
    with cut():
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert kinds(events) == []
    (source,) = entry.runtime_data.mailboxes.values()
    assert source.again and len(source.held) == 2
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    (source,) = entry.runtime_data.mailboxes.values()
    assert not source.again and not source.held
    assert [p.number for p in entry.runtime_data.parcels.values()] == [UPS]
    assert "ordered" not in (told_of := kinds(events)) and "number_missing" not in told_of


async def test_new_mails_are_told_without_waiting(hass, engine, inbox, bell, notified, cut) -> None:  # noqa: F811
    """They are news, even when the engine stops after them."""
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await notified(wants(*STEPS), box=True)
    inbox.return_value = box(*OLD[1:3])
    with cut():
        await entry.runtime_data.async_scan()
        await hass.async_block_till_done(wait_background_tasks=True)
    assert kinds(events) == ["number_missing"]


async def test_an_account_read_halfway_for_the_first_time(hass, engine, new_shop, told, cut) -> None:  # noqa: F811
    events = async_capture_events(hass, "parcel_butler_event")
    told.return_value = [amazon_parcel(key="SHIP2", number=UPS, order="404-7654321-7654321"), amazon_parcel()]  # the latest first
    with cut():
        entry = await new_shop()
    (account,) = entry.runtime_data.accounts.values()
    assert (account.error, len(account.held), kinds(events)) == ("engine", 1, [])
    await entry.runtime_data._async_load_carriers()  # done every minute: the engine answers again
    await again(hass, entry)
    assert (account.error, account.held) == ("", {})
    assert sorted(kinds(events)).count("added") == 1


async def test_what_the_carrier_says_meanwhile_is_not_lost(hass, engine, inbox, new_entry, cut) -> None:
    """Its number is known before the end: what it asks is told with the rest."""
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = box(OLD[2], mail("Votre colis est en route", "Numéro de suivi : 1Z999AA10123456795", 1))
    known, asked = engine.detect, []

    async def one_only(text: str):
        asked.append(text)
        if len(asked) > 1:
            raise EngineError("engine_busy")
        return await known(text)

    engine.answer = {"carrier": "ups", "result": {"current_stage": "customs", "import_charges": {"paid": False, "customs": 5, "currency": "EUR"}}}
    with patch.object(engine, "detect", one_only):
        entry = await new_entry(MAILBOX)
        await entry.runtime_data.async_track_due()
    (source,) = entry.runtime_data.mailboxes.values()
    assert kinds(events) == [] and [*source.held.values()] == [["new", "action_needed"]]
    inbox.return_value = box(OLD[2])
    await entry.runtime_data.async_scan()
    assert kinds(events) == ["added", "action_needed"]


@pytest.fixture
def moves(hass):
    """Each value that the counts take, from now on."""
    seen: list[tuple[str, str]] = []

    def note(event) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if new and old and old.state != new.state and new.entity_id.startswith("sensor.parcel_butler_"):
            seen.append((new.entity_id.removeprefix("sensor.parcel_butler_"), new.state))

    hass.bus.async_listen("state_changed", note)
    return seen


def refreshing(engine, manager):
    """The entities are written at each number asked, as when a carrier answers during the reading."""
    known = engine.detect

    async def detect(text: str):
        manager._changed()
        return await known(text)

    return patch.object(engine, "detect", detect)


async def test_nothing_moves_while_mails_are_read_again(hass, engine, inbox, new_entry, moves) -> None:
    unnumbered = mail("Votre commande a été expédiée", "Commande n° 2212345679. Votre colis est en route.", 5)
    known = unnumbered, mail("Votre colis a été livré", "Commande n° 2212345679. Votre colis a été livré.", 1)
    inbox.return_value = box(*known)
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    (parcel,) = manager.parcels.values()
    assert parcel.stage == "delivered"
    moves.clear()
    inbox.return_value = box(*known, *OLD)
    during = []
    with refreshing(engine, manager):
        filing = manager.async_apply

        async def apply(*args):
            why = await filing(*args)
            manager._changed()
            during.append(([p.id for p in manager.shown], hass.states.get("sensor.parcel_butler_to_complete").state))
            return why

        with patch.object(manager, "async_apply", apply):
            await press_reread(hass)
    assert len(during) == 6 and all(seen == ([parcel.id], "0") for seen in during)
    assert moves == [("in_progress", "1")]  # the one with a number, still on its way
    assert not any(p.unsettled for p in manager.parcels.values())


async def test_what_is_already_over_never_shows(hass, engine, inbox, new_entry, moves) -> None:
    """The account said that it was delivered: its mail, read again, brings it back for a moment."""
    inbox.return_value = box()
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    inbox.return_value = box(OLD[1])
    with patch.object(manager, "_shop_finished", side_effect=lambda url: not manager._reading.locked() or manager._held is None), \
            patch.object(manager, "_over", return_value=False):
        await press_reread(hass)
    assert (manager.parcels, moves) == ({}, [])


async def test_an_old_number_waits_for_its_carrier(hass, engine, inbox, new_entry, moves) -> None:
    inbox.return_value = box()
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    inbox.return_value = box(mail("Votre colis est en route", f"Numéro de suivi : {UPS}", 15))
    with patch.object(manager, "async_track_due", AsyncMock()):
        await press_reread(hass)
    (parcel,) = manager.parcels.values()
    assert parcel.quiet and parcel.unsettled and manager.shown == [] and not moves
    await manager.async_track_due()
    assert not parcel.unsettled and manager.shown == [parcel]


async def test_a_parcel_whose_mailbox_is_gone_shows(hass, engine, inbox, new_entry, cut) -> None:
    inbox.return_value = box()
    entry = await new_entry(MAILBOX)
    inbox.return_value = box(*OLD[1:3])
    with cut(), pytest.raises(HomeAssistantError):
        await press_reread(hass)
    manager = entry.runtime_data
    (parcel,) = manager.parcels.values()
    assert parcel.unsettled and manager.shown == []
    (source,) = manager.mailboxes.values()
    source.held, source.again = {}, False
    inbox.return_value = box()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [p.id for p in entry.runtime_data.shown] == [parcel.id]


async def test_marked_as_delivered_while_its_mails_are_read_again(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = box(OLD[1])
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    (parcel,) = manager.parcels.values()
    known = manager.async_apply

    async def apply(*args):
        manager.async_mark_delivered(parcel.id)
        assert [p.stage for p in manager.shown] == ["delivered"]
        return await known(*args)

    with patch.object(manager, "async_apply", apply):
        await press_reread(hass)
    assert parcel.stage == "delivered"


async def test_a_finished_order_whose_numbered_mail_is_gone(hass, engine, inbox, new_entry) -> None:
    """The mail with the number is deleted, or its folder is no longer read: the first one must not bring the parcel back."""
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    parcel = await manager.async_add(UPS)
    manager.async_remove(parcel.id)  # only its number is known
    inbox.return_value = box(*OLD[1:3])
    await press_reread(hass)
    assert not manager.parcels
    kinds(events)
    inbox.return_value = box(OLD[1])
    await press_reread(hass)
    assert (manager.parcels, kinds(events)) == ({}, [])
    # The rest of the order leaves later: this is another parcel.
    rest = mail("Votre commande a été expédiée", "Commande n° 2212345678. Le reste de votre commande est en route.", 1)
    inbox.return_value = box(OLD[1], rest)
    await press_reread(hass)
    assert (len(manager.parcels), kinds(events)) == (1, ["number_missing"])
