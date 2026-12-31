"""How the features combine: what one brings must not be undone, repeated or lost by another."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import Mock, patch

import pytest
from pytest_homeassistant.common import async_capture_events, async_fire_time_changed

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import Engine, EngineError, EngineUnreachable, InputRequired, NotFound
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError
from custom_components.parcel_butler.parcels import Parcel, same_order
from custom_components.parcel_butler.shops import instabox, swiss_post

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails, track
from .test_carrier_accounts import add
from .test_integration import about, act, parcels, read
from .test_nordic_swiss_accounts import INSTABOX, SWISS, door, instabox_answers, swiss, swiss_access
from .test_shops import again, amazon_parcel, new_shop, no_pause, shipped_mail, told  # noqa: F401


def ago(**time) -> str:
    return (dt_util.utcnow() - timedelta(**time)).isoformat()


def kinds(fired) -> list[str]:
    return [e.data["type"] for e in fired]


async def test_a_reading_does_not_outlive_a_change_of_settings(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    old, waiting, go = entry.runtime_data, asyncio.Event(), asyncio.Event()

    async def slow(*_):
        waiting.set()
        await go.wait()
        return {"carrier": "ups", "result": {"current_stage": "delivered"}}

    fired = async_capture_events(hass, "parcel_butler_event")
    with patch.object(engine, "track", slow):
        old.get(UPS).next_check = None
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=2))
        await asyncio.wait_for(waiting.wait(), 5)
        hass.config_entries.async_update_entry(entry, options={"keep_days": 5})
        for _ in range(50):
            await asyncio.sleep(0)
        go.set()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.runtime_data is not old
    assert kinds(fired).count("delivered") == 1, "the former one still announces"


async def test_the_engine_answers_again_without_any_parcel(hass, engine, inbox, new_entry) -> None:
    engine.down = EngineUnreachable("starting")
    entry = await new_entry(MAILBOX)
    registry = ir.async_get(hass)
    assert registry.async_get_issue("parcel_butler", "engine_unreachable")
    engine.down = None
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not registry.async_get_issue("parcel_butler", "engine_unreachable")
    assert entry.runtime_data.carriers and entry.runtime_data.engine_ok


async def test_the_next_parcel_of_an_order_comes_after_the_first_left_the_list(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped_mail(ident="<one@test>"))
    (first,) = entry.runtime_data.parcels.values()
    entry.runtime_data.async_mark_delivered(first.id)
    first.delivered = first.updated = ago(days=20)
    await entry.runtime_data.async_track_due()
    assert not entry.runtime_data.parcels
    await mails(hass, entry, inbox, shipped_mail("SHIP2", "<two@test>", when=dt_util.utcnow()))
    assert len(await parcels(hass)) == 1


async def test_the_account_tells_the_next_parcel_of_an_order(hass, engine, new_shop, told) -> None:  # noqa: F811
    told.return_value = [amazon_parcel(stage="in_transit")]
    entry = await new_shop()
    (first,) = entry.runtime_data.parcels.values()
    entry.runtime_data.async_mark_delivered(first.id)
    first.delivered = first.updated = ago(days=20)
    await entry.runtime_data.async_track_due()
    assert not entry.runtime_data.parcels
    told.return_value = [amazon_parcel(key="SHIP2", alone=False)]
    await again(hass, entry)
    assert len(await parcels(hass)) == 1


async def test_a_missed_delivery_at_instabox(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    now = dt_util.utcnow()
    states = [("OnRouteDelivery", 5), ("Miss", 3), ("ReturnedToTerminal", 1)]
    fired = async_capture_events(hass, "parcel_butler_event")
    entry = None
    seen = []
    for state, hours in states:
        aioclient_mock.clear_requests()
        instabox_answers(aioclient_mock, ["DOOR1"])
        aioclient_mock.get(f"{instabox.TRACKING}/box/DOOR1", status=404)
        page = door(state)
        page["status"]["date"] = (now - timedelta(hours=hours)).isoformat()
        aioclient_mock.get(f"{instabox.TRACKING}/v3/orders/DOOR1", json=page)
        if entry is None:
            entry = await add(hass, inbox, new_entry, INSTABOX)
        else:
            await again(hass, entry)
        seen.append((await parcels(hass))[0]["stage"])
    assert seen == ["out_for_delivery", "failed_attempt", "in_transit"]
    assert "problem" in kinds(fired)


async def test_what_a_removed_account_asked_for(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    engine.answer = {"carrier": "swiss-post", "result": {"current_stage": "in_transit"}}
    swiss_access(aioclient_mock)
    aioclient_mock.post(swiss_post.SERVICE.revoke)
    aioclient_mock.get(swiss_post.LIST, json={"inProgress": [swiss(hasOpenImportPayment=True)]})
    entry = await add(hass, inbox, new_entry, SWISS)
    await again(hass, entry)
    assert (await parcels(hass))[0]["action"] == "duties"
    sub = next(s for s in entry.subentries.values() if s.subentry_type == "carrier")
    hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await parcels(hass))[0]["action"] == ""


async def test_an_action_is_announced_even_when_the_carrier_is_late(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = read(about("Votre colis est disponible en point relais", 0, "1"))
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", "last_update": ago(days=1)}}
    entry = await new_entry(MAILBOX)
    fired = async_capture_events(hass, "parcel_butler_event")
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", "last_update": ago(days=1), "events": [
        {"time": ago(days=1), "stage": "in_transit", "status_text": "Pay", "recipient_action": "duties"}]}}
    await track(hass, entry)
    assert (await parcels(hass))[0]["action"] == "duties"
    assert kinds(fired) == ["action_needed"]


async def test_a_handover_to_a_known_parcel_is_announced_once(hass, engine, new_entry) -> None:
    entry = await new_entry()
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit"}}
    await act(hass, "add_parcel", number="YT2600000000000001", carrier="la-poste")
    await act(hass, "add_parcel", number=UPS)
    local = entry.runtime_data.get(UPS)
    local.stage, local.updated = "out_for_delivery", ago(minutes=5)
    fired = async_capture_events(hass, "parcel_butler_event")
    result = {"current_stage": "out_for_delivery", "events": [{"time": ago(minutes=5), "stage": "out_for_delivery", "status_text": "x"}]}
    engine.answer = {"carrier": "la-poste", "source": "la-poste", "result": {"current_stage": "in_transit", "events": [
        {"time": ago(minutes=90), "stage": "in_transit", "status_text": "y"}]},
        "handoff": {"carrier": "ups", "number": UPS, "basis": "partner", "confirmed": True, "result": result}}
    first = entry.runtime_data.get("YT2600000000000001")
    first.next_check, local.next_check = None, ago(minutes=-60)
    await entry.runtime_data.async_track_due()
    assert len(entry.runtime_data.parcels) == 1
    assert kinds(fired) in ([], ["out_for_delivery"]), kinds(fired)


async def test_two_shops_with_the_same_short_number(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)

    def mail(shop: str, host: str) -> bytes:
        text = "Your order #10234 has shipped.\nOrder number: 10234"
        return raw(f"{shop} <orders@{host}>", "Your order has shipped", text, ident=f"<{host}@test>", when=dt_util.utcnow())

    await mails(hass, entry, inbox, mail("Blue Lamps", "blue-lamps.example"), mail("Red Shoes", "red-shoes.example"))
    assert sorted(p["shop"] for p in await parcels(hass)) == ["Blue Lamps", "Red Shoes"]


async def test_another_carrier_starts_afresh(hass, engine, new_entry) -> None:
    entry = await new_entry()
    engine.answer = {"carrier": "ups", "result": {"current_stage": "delivered", "last_update": ago(hours=2), "events": [
        {"time": ago(hours=2), "stage": "delivered", "description": "Of someone else"}], "pickup_point": "Shop"}}
    await act(hass, "add_parcel", number="123456789012", carrier="ups")
    assert (await parcels(hass))[0]["stage"] == "delivered"
    engine.answer = NotFound("not_found")
    await act(hass, "update_parcel", parcel="123456789012", carrier="la-poste")
    (parcel,) = await parcels(hass)
    assert not parcel["events"] and not parcel["pickup_point"] and parcel["stage"] != "delivered"
    engine.answer = {"carrier": "la-poste", "result": {"current_stage": "in_transit", "last_update": ago(hours=1)}}
    await track(hass, entry)
    assert (await parcels(hass))[0]["stage"] == "in_transit"


async def test_another_number_starts_afresh(hass, engine, new_entry) -> None:
    await new_entry()
    engine.answer = {"carrier": "ups", "result": {"current_stage": "delivered", "last_update": ago(hours=2)}}
    await act(hass, "add_parcel", number="123456789012", carrier="ups")
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", "last_update": ago(hours=1)}}
    await act(hass, "update_parcel", parcel="123456789012", number=UPS)
    assert (await parcels(hass))[0]["stage"] == "in_transit"


@pytest.mark.parametrize(("one", "other", "found"), [
    ("Blue Lamps", "Blue Lamps Shop", 1), ("Blue Lamps", "", 1), ("Blue Lamps", "Red Shoes", 0),
])
def test_a_short_number_is_that_of_one_shop(one, other, found) -> None:
    assert len(same_order([Parcel(shop=one, order="10234")], "10234", set(), other)) == found
    assert len(same_order([Parcel(shop=one, order="404-1234567")], "404-1234567", set(), other)) == 1


async def test_the_expected_day_is_a_local_day(hass, engine, new_entry, freezer) -> None:
    await hass.config.async_set_time_zone("America/New_York")
    freezer.move_to("2026-12-31T03:00:00Z")  # still the 30th there
    entry = await new_entry()
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", "expected_delivery": "2026-12-30"}}
    await act(hass, "add_parcel", number=UPS)
    parcel = entry.runtime_data.get(UPS)
    assert dt_util.parse_datetime(parcel.next_check) - dt_util.utcnow() == timedelta(minutes=30)


async def test_tidying_the_list_does_not_hide_the_next_parcel(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped_mail(ident="<one@test>", when=dt_util.utcnow() - timedelta(days=2)))
    (first,) = entry.runtime_data.parcels.values()
    await act(hass, "mark_delivered", parcel=first.id)
    await act(hass, "remove_parcel", parcel=first.id)
    await act(hass, "refresh")
    assert not await parcels(hass)
    await mails(hass, entry, inbox, shipped_mail("SHIP2", "<two@test>", when=dt_util.utcnow()))
    (second,) = await parcels(hass)
    # Not wanted, on the contrary: no news of this order any more.
    await act(hass, "remove_parcel", parcel=second["id"])
    await mails(hass, entry, inbox, shipped_mail("SHIP3", "<three@test>", when=dt_util.utcnow()))
    assert not await parcels(hass)


async def test_a_parcel_that_left_the_list_does_not_come_back(hass, engine, inbox, new_entry) -> None:
    """Its mails are read again, those in between included."""
    received = [
        shipped_mail(ident="<one@test>", when=dt_util.utcnow() - timedelta(days=30)),
        shipped_mail(ident="<two@test>", when=dt_util.utcnow() - timedelta(days=29)),
        shipped_mail(ident="<three@test>", when=dt_util.utcnow() - timedelta(days=28)),
    ]
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, *received)
    (first,) = entry.runtime_data.parcels.values()
    await act(hass, "mark_delivered", parcel=first.id)
    first.delivered = first.updated = ago(days=27)
    await entry.runtime_data.async_track_due()
    assert not entry.runtime_data.parcels
    (box,) = entry.runtime_data.mailboxes.values()
    await entry.runtime_data.async_reread(box)
    assert not entry.runtime_data.parcels


@pytest.mark.parametrize(("asked", "needs"), [
    ("the recipient postcode", "postcode"), ("the delivery ZIP code", "postcode"), ("a postcode or shipping date", "postcode"),
    ("its complete tracking URL", "trackingUrl"), ("trackingUrl", "trackingUrl"), ("phoneDigits", "phoneDigits"),
    ("houseNumber", "houseNumber"), ("recipient verification", ""),
])
async def test_what_a_carrier_asks_for_can_be_answered(hass, aioclient_mock, asked, needs) -> None:
    """Many carriers describe the field instead of naming it. The card and the action need its name."""
    aioclient_mock.post("http://engine:8080/v1/track", status=400, json={"error": "x", "field": asked, "hint": {"kind": "input_required"}})
    with pytest.raises(EngineError) as refusal:
        await Engine(async_get_clientsession(hass), "http://engine:8080").track("1", "mondial-relay", "fr", {})
    assert getattr(refusal.value, "needed", "") == needs
    assert isinstance(refusal.value, InputRequired) is bool(needs)


async def test_a_question_kept_as_the_carrier_worded_it(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    entry.runtime_data.get(UPS).needs = "the recipient postcode"
    hass.config_entries.async_update_entry(entry, options={"keep_days": 5})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await parcels(hass))[0]["needs"] == "postcode"


async def test_reading_the_mails_again_says_why_it_fails(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    (box,) = entry.runtime_data.mailboxes.values()
    for error, key in ((MailAuthError("no"), "account_auth"), (MailError("no"), "account_unreachable")):
        inbox.side_effect = error
        with pytest.raises(HomeAssistantError) as refusal:
            await entry.runtime_data.async_reread(box)
        assert refusal.value.translation_key == key


async def test_changing_the_settings_while_the_mails_are_read_again(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped_mail())
    old, waiting, go = entry.runtime_data, asyncio.Event(), asyncio.Event()

    async def slow(*_):
        waiting.set()
        await go.wait()
        raise EngineUnreachable("stopped")

    (box,) = old.mailboxes.values()
    with patch.object(old, "_async_read_mails", slow):
        reading = hass.async_create_task(old.async_reread(box))
        await asyncio.wait_for(waiting.wait(), 5)
        hass.config_entries.async_update_entry(entry, options={"keep_days": 5})
        while entry.runtime_data is old:
            await asyncio.sleep(0)
        go.set()
        with pytest.raises(HomeAssistantError):
            await reading
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [p["stage"] for p in await parcels(hass)] == ["shipped"]


async def test_what_the_edit_button_needs(hass, engine, new_entry) -> None:
    await new_entry()
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    (parcel,) = await parcels(hass)
    assert (parcel["name"], parcel["title"]) == ("Shoes", "Shoes")
    await act(hass, "update_parcel", parcel=parcel["id"], name="")
    (parcel,) = await parcels(hass)
    assert (parcel["name"], parcel["title"]) == ("", UPS)
    messages = []
    connection = Mock(send_result=lambda _, result: messages.append(result))
    handler, _ = hass.data["websocket_api"]["parcel_butler/carriers"]
    handler(hass, connection, {"id": 1, "type": "parcel_butler/carriers"})
    assert messages == [[{"id": "la-poste", "name": "La Poste"}, {"id": "ups", "name": "UPS"}]]
