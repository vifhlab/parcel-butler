"""The gift mode: what is in the parcels shows nowhere."""

from __future__ import annotations

from datetime import timedelta
import json

from pytest_homeassistant.common import async_capture_events, mock_restore_cache_with_extra_data

from homeassistant.core import State
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.mail.parse import open_mail

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails
from .test_integration import act, links, parcels

ORDER = "123-1234567-1234567"
SECRET = "Surprise lamp"


def shipped():
    day = dt_util.now() + timedelta(days=2)
    return raw(
        "Amazon <shipment-tracking@amazon.com>", f'Shipped: "{SECRET}"',
        f"Your package has shipped.\nOrder {ORDER}\nArriving {day:%B %d}", ident="<gift@test>",
    )


def everything(hass) -> str:
    return json.dumps([s.as_dict() for s in hass.states.async_all()], default=str)


async def calendar(hass) -> str:
    start = dt_util.now()
    return str(await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": hass.states.async_entity_ids("calendar")[0], "start_date_time": start - timedelta(days=9), "end_date_time": start + timedelta(days=9)},
        blocking=True, return_response=True,
    ))


async def test_nothing_shows_it(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX, gift_mode=True)
    await mails(hass, entry, inbox, shipped())
    (parcel,) = await parcels(hass)
    assert (parcel["title"], parcel["shop"], parcel["order"], parcel["needs"]) == ("Amazon", "Amazon", ORDER, "number")
    assert [parcel[k] for k in ("contents", "subject", "mail_url", "order_url", "url")] == [""] * 5
    assert events
    assert await links(hass) == {parcel["id"]: {"subject": "", "mail_url": "", "order_url": "", "url": "", "mail_trashed": False}}
    shown = [everything(hass), str(parcel), str([e.data for e in events]), await calendar(hass)]
    assert "Amazon" in shown[3]
    assert not any(SECRET in text for text in shown)
    # Still known, to link the mails to the parcels.
    assert next(iter(entry.runtime_data.parcels.values())).contents == SECRET
    assert (await async_get_config_entry_diagnostics(hass, entry))["gift_mode"] is True


async def test_off_by_default_and_nothing_is_lost(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    assert (await parcels(hass))[0]["contents"] == SECRET
    for on in (True, False):
        hass.config_entries.async_update_entry(entry, options={"gift_mode": on})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert ((await parcels(hass))[0]["contents"] == "") is on
        # The last event, restored after the reload, included.
        assert (SECRET in everything(hass)) is not on


async def test_the_names_given_and_the_page_of_the_carrier_stay(hass, engine, new_entry) -> None:
    await new_entry(gift_mode=True)
    await act(hass, "add_parcel", number=UPS, name="For Alex")
    (parcel,) = await parcels(hass)
    assert (parcel["title"], parcel["url"]) == ("For Alex", f"https://ups.example/{UPS}")


async def test_a_parcel_known_by_its_subject_only(hass, engine, new_entry) -> None:
    entry = await new_entry(gift_mode=True)
    parcel = open_mail(shipped())
    veiled = entry.runtime_data.veiled({"title": parcel.subject, "subject": parcel.subject, "carrier_name": ""})
    assert veiled["title"] == "Parcel Butler"


async def test_the_last_event_before_a_restart(hass, engine, new_entry) -> None:
    now = dt_util.utcnow().isoformat()
    mock_restore_cache_with_extra_data(hass, [(
        State("event.parcel_butler_parcel", now),
        {"last_event_type": "ordered", "last_event_attributes": {"title": "Amazon", "contents": SECRET, "subject": SECRET}},
    )])
    await new_entry(gift_mode=True)
    state = hass.states.get("event.parcel_butler_parcel")
    assert (state.attributes["event_type"], state.attributes["title"]) == ("ordered", "Amazon")
    assert SECRET not in everything(hass)


async def test_the_shop_too(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX, gift_mode=True, gift_hide_shop=True)
    await mails(hass, entry, inbox, shipped())
    (known,) = entry.runtime_data.parcels.values()
    known.told_events = [{"time": None, "text": "Left the AMAZON centre", "place": "Amazon Paris", "stage": None}]
    known.told_status = "Left the AMAZON centre"
    known.carrier_text = "Amazon Logistics"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    (parcel,) = await parcels(hass)
    assert (parcel["title"], parcel["shop"], parcel["order"], parcel["carrier_name"]) == ("Parcel Butler", "", "", "")
    assert (parcel["status"], parcel["events"][0]["place"]) == ("Left the … centre", "… Paris")
    for text in (everything(hass), str(parcel), str([e.data for e in events]), await calendar(hass)):
        assert "amazon" not in text.lower() and ORDER not in text and SECRET not in text
    known.number, known.carrier, known.carrier_text = UPS, "ups", ""
    (parcel,) = await parcels(hass)
    assert (parcel["title"], parcel["carrier_name"], parcel["url"]) == (UPS, "UPS", f"https://ups.example/{UPS}")
    known.name = "For Alex"
    assert (await parcels(hass))[0]["title"] == "For Alex"


async def test_the_shop_only_hides_with_the_gift_mode(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, gift_hide_shop=True)
    await mails(hass, entry, inbox, shipped())
    (parcel,) = await parcels(hass)
    assert (parcel["shop"], parcel["contents"]) == ("Amazon", SECRET)


async def test_it_does_not_matter_when_it_was_turned_on(hass, engine, inbox, new_entry) -> None:
    """A parcel that arrived with the gift mode on shows whole once it is off, the last event included, and back."""
    entry = await new_entry(MAILBOX, gift_mode=True, gift_hide_shop=True)
    await mails(hass, entry, inbox, shipped())
    assert SECRET not in everything(hass) and "Amazon" not in everything(hass)
    for options in ({}, {"gift_mode": True}, {"gift_mode": True, "gift_hide_shop": True}, {}):
        hass.config_entries.async_update_entry(entry, options=options)
        await hass.async_block_till_done(wait_background_tasks=True)
        event = hass.states.get("event.parcel_butler_parcel").attributes
        assert (event["contents"], event["shop"]) == (
            "" if options else SECRET, "" if "gift_hide_shop" in options else "Amazon")
        assert "sender" not in event and "sender" not in (await parcels(hass))[0]
        assert (SECRET in everything(hass)) is not options.get("gift_mode", False)


async def test_the_history_never_keeps_it(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    for state in hass.states.async_all():
        left_out = (state.state_info or {}).get("unrecorded_attributes", frozenset())
        kept = str({k: v for k, v in state.attributes.items() if k not in left_out})
        assert SECRET not in kept and "Amazon" not in kept and ORDER not in kept, state.entity_id
