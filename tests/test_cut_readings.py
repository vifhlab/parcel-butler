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
