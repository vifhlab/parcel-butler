"""What a setting does never depends on when the parcels arrived: it can change at any time."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import NotFound

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails
from .test_integration import act, parcels

ORDER = "123-1234567-1234567"


async def change(hass, entry, **options) -> None:
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.async_block_till_done(wait_background_tasks=True)


def amazon(subject: str, text: str):
    return raw("Amazon <shipment-tracking@amazon.com>", subject, f"{text}\nOrder {ORDER}", ident=f"<{subject}@test>".replace(" ", "-"))


async def test_parcels_that_arrived_while_hidden(hass, engine, inbox, new_entry) -> None:
    hidden = {"show_ordered": False, "show_unnumbered": False}
    entry = await new_entry(MAILBOX, **hidden)
    await mails(hass, entry, inbox, amazon("Your Amazon.com order", "Thank you for your order."))
    for stage in ("ordered", "shipped"):
        assert not await parcels(hass)
        await change(hass, entry)
        assert [p["stage"] for p in await parcels(hass)] == [stage]
        await change(hass, entry, **hidden)
        await mails(hass, entry, inbox, amazon("Your package has shipped", "Your package has shipped."))


async def test_an_unconfirmed_parcel_comes_back(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, keep_unconfirmed=False)
    await mails(hass, entry, inbox, amazon("Your package has shipped", "Your package has shipped."))
    (parcel,) = entry.runtime_data.parcels.values()
    for expected in ((dt_util.now() - timedelta(days=60)).date().isoformat(), None):  # past its day, or without news
        parcel.expected = expected
        parcel.updated = parcel.mail_date = parcel.added = (dt_util.utcnow() - timedelta(days=60)).isoformat()
        await act(hass, "refresh")
        assert not await parcels(hass)
        await change(hass, entry, keep_unconfirmed=True)
        assert len(await parcels(hass)) == 1
        await change(hass, entry, keep_unconfirmed=False)
        assert not await parcels(hass)
        (parcel,) = entry.runtime_data.parcels.values()


async def test_a_last_resort_turned_on_asks_again(hass, engine, new_entry) -> None:
    entry = await new_entry(postal_union=False)
    engine.answer = NotFound("not_found")
    await act(hass, "add_parcel", number=UPS)
    for options, again in (({"postal_union": False, "keep_days": 6}, False), ({"postal_union": True}, True), ({"postal_union": False}, False)):
        engine.asked.clear()
        await change(hass, entry, **options)
        await entry.runtime_data.async_retry()  # done once the engine has its new settings
        assert bool(engine.asked) is again
