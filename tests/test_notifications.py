"""The notifications: who is told, of what, and only once it is sure."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import string
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.answers import ACTIONS
from custom_components.parcel_butler.const import DEFAULT_EVENTS, DOMAIN, NOTICE_ORDER
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.notice_texts import TEXTS
from custom_components.parcel_butler.notices import targets, wording
from custom_components.parcel_butler.parcels import Parcel

from .conftest import MAILBOX, URL
from .samples import UPS, raw
from .test_all_sources import mails
from .test_gift_mode import SECRET, shipped
from .test_integration import act

BELL = "service:bell"
LINK = "deep-link://homeassistant://navigate/parcel-butler?server=test%20home"  # the name of the home in the tests


def wants(*events: str, to: tuple[str, ...] = (BELL,), reminder: bool = False) -> dict[str, Any]:
    return {"targets": list(to), "events": list(events or DEFAULT_EVENTS), "reminder": reminder}


@pytest.fixture
def bell(hass):
    return async_mock_service(hass, "notify", "bell")


@pytest.fixture
def notified(hass):
    """Adds the integration with these notifications."""

    async def add(*notifications: dict[str, Any], box: bool = False, **options: Any) -> MockConfigEntry:
        subentries = [{"data": n, "subentry_type": "notification", "title": "Bell", "unique_id": None} for n in notifications]
        if box:
            subentries.append({"data": MAILBOX, "subentry_type": "mailbox", "title": MAILBOX["email"], "unique_id": MAILBOX["email"]})
        entry = MockConfigEntry(domain=DOMAIN, title="Parcel Butler", data={"engine_url": URL}, options=options, subentries_data=subentries)
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        return entry

    return add


def the(entry) -> Parcel:
    (parcel,) = entry.runtime_data.parcels.values()
    return parcel


def move(entry, stage: str, **more: Any) -> Parcel:
    """Its carrier says where it is, and will not be asked before long."""
    parcel, now = the(entry), dt_util.utcnow()
    parcel.stage, parcel.updated, parcel.checked = stage, now.isoformat(), now.isoformat()
    parcel.next_check = parcel.not_before = (now + timedelta(days=30)).isoformat()
    for key, value in more.items():
        setattr(parcel, key, value)
    entry.runtime_data._stage_event(parcel)
    return parcel


async def later(hass, entry, minutes: float = 3) -> None:
    await entry.runtime_data.notices.async_tick(dt_util.utcnow() + timedelta(minutes=minutes))
    await hass.async_block_till_done()


def said(calls) -> list[tuple[str, str]]:
    found = [(c.data["title"], c.data["message"]) for c in calls]
    calls.clear()
    return found


async def added(hass, notified, *notifications: dict[str, Any], **options: Any):
    entry = await notified(*(notifications or [wants()]), **options)
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    return entry


# --- Only what is sure ---


async def test_told_once_a_little_later(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery")
    await later(hass, entry, 1)
    assert not bell
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Out for delivery")]
    await later(hass, entry, 10)
    assert not bell


async def test_the_timer_of_home_assistant(hass, engine, bell, notified, freezer) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery")
    freezer.tick(180)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)
    assert said(bell) == [("Shoes", "Out for delivery")]


async def test_a_parcel_that_goes_again_is_never_told(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    parcel = move(entry, "out_for_delivery")
    del entry.runtime_data.parcels[parcel.id]
    await later(hass, entry)
    assert not bell and not entry.runtime_data.notices.waiting


async def test_only_where_it_is_in_the_end(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    for stage in ("ready_for_pickup", "out_for_delivery"):
        move(entry, stage)
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat())
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Delivered")]


async def test_a_step_taken_back(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery")
    the(entry).stage = "in_transit"
    await later(hass, entry)
    assert not bell


async def test_not_while_something_is_read(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery")
    async with entry.runtime_data._reading:
        await later(hass, entry, 10)
        assert not bell
    await later(hass, entry, 10)
    assert len(bell) == 1


async def test_not_before_every_new_parcel_was_asked(hass, engine, bell, notified) -> None:
    """One just found may be the same as another, or be over."""
    entry = await added(hass, notified)
    move(entry, "out_for_delivery")
    other = Parcel(number="OTHER", carrier="ups", stage="shipped")
    entry.runtime_data.parcels[other.id] = other
    await later(hass, entry, 5)
    other.checked, other.next_check = "2020", "2999"
    await later(hass, entry, 6)
    assert not bell  # its answer may have changed the others: two minutes more
    await later(hass, entry, 7)
    assert len(bell) == 1


async def test_not_while_its_carrier_is_about_to_answer(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery").next_check = None
    await later(hass, entry, 10)
    assert not bell
    # The engine may be stopped: told in the end.
    await later(hass, entry, 31)
    assert len(bell) == 1


async def test_reading_the_mails_again_tells_no_false_news(hass, engine, bell, inbox, notified) -> None:
    """Mails bring back a parcel, then its carrier says that it was delivered long ago."""
    entry = await notified(wants(*NOTICE_ORDER), box=True)
    old = (dt_util.utcnow() - timedelta(days=9)).isoformat()
    engine.answer = {"carrier": "ups", "result": {
        "current_stage": "delivered", "last_update": old, "events": [{"time": old, "description": "Delivered", "stage": "delivered"}],
    }}
    await mails(hass, entry, inbox, raw("UPS <a@ups.com>", "Out for delivery", f"Your parcel is out for delivery today. Tracking number: {UPS}"))
    assert entry.runtime_data.notices.waiting
    await entry.runtime_data.async_track_due()
    await later(hass, entry)
    assert not bell


async def test_a_delivery_found_late_is_no_news(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "delivered", delivered=(dt_util.utcnow() - timedelta(days=3)).isoformat())
    await later(hass, entry)
    assert not bell


async def test_what_the_user_does_is_no_news(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified, wants(*NOTICE_ORDER))
    assert not entry.runtime_data.notices.waiting.get(the(entry).id, {}).get("kinds", []).count("added")
    await act(hass, "mark_delivered", parcel=UPS)
    await later(hass, entry, 40)
    assert not bell


async def test_what_waits_survives_a_change_of_settings(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified)
    move(entry, "out_for_delivery", contents=SECRET, name="", shop="Shop")
    hass.config_entries.async_update_entry(entry, options={"gift_mode": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, entry)
    assert said(bell) == [("Shop", "Out for delivery")]


# --- Who, and what ---


async def test_each_one_its_own_steps(hass, engine, bell, notified) -> None:
    other = async_mock_service(hass, "notify", "other")
    entry = await added(hass, notified, wants("delivered"), wants("out_for_delivery", to=("service:other",)), wants("ordered"))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert (len(bell), len(other)) == (0, 1)
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat())
    await later(hass, entry)
    assert (len(bell), len(other)) == (1, 1)


async def test_the_same_phone_twice_is_told_once(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified, wants("delivered"), wants("delivered", "problem"))
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat())
    await later(hass, entry)
    assert len(bell) == 1


async def test_two_things_in_one_notification(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified, wants(*NOTICE_ORDER))
    parcel = move(entry, "ready_for_pickup", pickup="Bakery, 1 Main Street", pickup_until=dt_util.now().date().isoformat())
    parcel.more = {"action": "duties"}
    entry.runtime_data._event("action_needed", parcel)
    entry.runtime_data._event("added", parcel)
    await later(hass, entry)
    assert said(bell) == [("Shoes", (
        "Duties or fees to pay to get the parcel. Ready to collect. Last day to collect it: today. Bakery, 1 Main Street"
    ))]


async def test_the_other_steps(hass, engine, bell, notified) -> None:
    entry = await added(hass, notified, wants(*NOTICE_ORDER))
    tomorrow = (dt_util.now() + timedelta(days=1)).date().isoformat()
    move(entry, "in_transit", status="Left the depot", events=[], expected=tomorrow)
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Left the depot. Expected: tomorrow")]
    entry.runtime_data._stage_event(the(entry))
    await later(hass, entry)
    assert not bell  # nothing new
    entry.runtime_data._event("added", the(entry))
    await later(hass, entry)
    assert said(bell) == [("Shoes", "New parcel to follow. Expected: tomorrow")]
    parcel = the(entry)
    parcel.needs = "postcode"
    entry.runtime_data._event("problem", parcel)
    await later(hass, entry)
    assert said(bell) == [("Shoes", "The carrier needs something from you to show where this parcel is")]


async def test_without_a_number_and_in_gift_mode(hass, engine, bell, inbox, notified) -> None:
    entry = await notified(wants(), box=True, gift_mode=True)
    await mails(hass, entry, inbox, shipped())
    await later(hass, entry)
    ((title, message),) = said(bell)
    assert title == "Amazon" and message.startswith("Shipped, but the mail has no tracking number.")
    assert SECRET not in message


async def test_nothing_waits_without_a_notification(hass, engine, notified) -> None:
    entry = await notified()
    await act(hass, "add_parcel", number=UPS)
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert not entry.runtime_data.notices.waiting


# --- The reminder ---


def day(days: int) -> str:
    return (dt_util.now() + timedelta(days=days)).date().isoformat()


async def remind(hass, entry, freezer, days: int, hour: int) -> None:
    moment = (dt_util.now() + timedelta(days=days)).replace(hour=hour, minute=30)
    freezer.move_to(moment)
    await entry.runtime_data.notices.async_tick(dt_util.utcnow())
    await hass.async_block_till_done()


async def test_the_reminder(hass, engine, bell, notified, freezer) -> None:
    freezer.move_to("2027-01-10 12:00:00+00:00")
    entry = await added(hass, notified, wants("delivered", reminder=True))
    move(entry, "ready_for_pickup", pickup="Bakery", pickup_until="2027-01-14")
    for days, hour, times in ((0, 12, 0), (2, 12, 0), (1, 8, 0), (0, 9, 1), (0, 10, 0), (1, 10, 0)):
        await remind(hass, entry, freezer, days, hour)
        assert len(bell) == times, (days, hour)
        if times:
            assert said(bell) == [("Shoes", "It is still waiting for you. Last day to collect it: tomorrow. Bakery")]
    # The pickup point keeps it longer.
    the(entry).pickup_until = "2027-01-14T00:00:00"
    await remind(hass, entry, freezer, 0, 11)
    assert said(bell)[0][1].startswith("It is still waiting for you. Last day to collect it: today")


async def test_no_reminder_on_the_day_it_was_told(hass, engine, bell, notified, freezer) -> None:
    freezer.move_to("2027-01-10 18:00:00+00:00")
    entry = await added(hass, notified, wants(reminder=True))
    move(entry, "ready_for_pickup", pickup_until=day(1))
    freezer.tick(180)
    await entry.runtime_data.notices.async_tick(dt_util.utcnow())
    assert said(bell) == [("Shoes", "Ready to collect. Last day to collect it: tomorrow")]
    freezer.tick(60)
    await entry.runtime_data.notices.async_tick(dt_util.utcnow())
    assert not bell
    await remind(hass, entry, freezer, 1, 18)
    assert len(bell) == 1


async def test_no_reminder_once_collected(hass, engine, bell, notified, freezer) -> None:
    freezer.move_to("2027-01-10 18:00:00+00:00")
    entry = await added(hass, notified, wants("problem", reminder=True))
    move(entry, "delivered", pickup_until=day(1), delivered=dt_util.utcnow().isoformat())
    await remind(hass, entry, freezer, 1, 18)
    assert not bell


# --- Targets ---


def named(hass, entry: MockConfigEntry, name: str) -> None:
    """The app gives the name of its phone to the device."""
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mobile_app", entry.entry_id)}, name=name)


@pytest.fixture
async def pixel(hass):
    """A phone with the app, without the rest of its integration."""
    entry = MockConfigEntry(domain="mobile_app", title="Pixel", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    named(hass, entry, "Pixel")
    yield entry
    entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


async def test_a_phone(hass, engine, notified, pixel) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    target = f"phone:{pixel.entry_id}"
    assert targets(hass) == {target: "Pixel"}
    entry = await added(hass, notified, wants(to=(target,)))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat())
    await later(hass, entry)
    first, second = calls
    assert first.data["data"]["tag"] == second.data["data"]["tag"]  # the second takes the place of the first
    assert (first.data["data"]["clickAction"], first.data["data"]["url"]) == (LINK, "/parcel-butler")


@pytest.mark.parametrize(("photo", "gift", "more"), [
    (b"\xff\xd8\xffphoto", False, {"image": True}),
    (b"\x89PNG\r\n\x1a\nphoto", False, {"image": True, "attachment": {"content-type": "png"}}),
    (b"RIFF1234WEBPphoto", False, {}),  # iPhones do not know it
    (b"\xff\xd8\xffphoto", True, {}),
])
async def test_the_photo_goes_with_the_delivery(hass, engine, notified, pixel, photo, gift, more) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    entry = await added(hass, notified, wants(to=(f"phone:{pixel.entry_id}",)), gift_mode=gift, gift_hide_shop=gift)
    move(entry, "out_for_delivery")
    await later(hass, entry)
    await entry.runtime_data.photos.async_save(the(entry).id, photo)
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat(), photo=True)
    await later(hass, entry)
    first, second = (c.data["data"] for c in calls)
    assert "image" not in first
    if "image" in more:
        more = {**more, "image": f"/api/parcel_butler/photo/{the(entry).id}"}
    assert {k: v for k, v in second.items() if k in ("image", "attachment")} == more


@pytest.mark.parametrize(("home", "end"), [("Chez Zoé & Léo #2", "?server=Chez%20Zo%C3%A9%20%26%20L%C3%A9o%20%232"), ("", "")])
async def test_the_name_of_the_home_in_the_link(hass, engine, notified, pixel, home, end) -> None:
    """It tells the app which home to open, when it has several."""
    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.config.location_name = home
    entry = await added(hass, notified, wants(to=(f"phone:{pixel.entry_id}",)))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert calls[0].data["data"]["clickAction"] == f"deep-link://homeassistant://navigate/parcel-butler{end}"


async def test_a_phone_with_an_entity_only(hass, engine, notified, pixel) -> None:
    """Once Home Assistant no longer has an action for each phone."""
    assert targets(hass) == {}
    entity = er.async_get(hass).async_get_or_create("notify", "mobile_app", "pixel", config_entry=pixel)
    hass.states.async_set(entity.entity_id, "unknown", {"supported_features": 1})
    calls = async_mock_service(hass, "notify", "send_message")
    target = f"phone:{pixel.entry_id}"
    assert targets(hass) == {target: "Pixel"}
    entry = await added(hass, notified, wants(to=(target,)))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert [c.data["entity_id"] for c in calls] in ([entity.entity_id], [[entity.entity_id]])


async def test_a_phone_that_was_renamed(hass, engine, notified, pixel) -> None:
    """Its action follows the name that the app gives, not the title of its entry."""
    async_mock_service(hass, "notify", "mobile_app_alex_s_phone")
    assert targets(hass) == {"service:mobile_app_alex_s_phone": "Mobile app alex s phone"}
    named(hass, pixel, "Alex's phone")
    assert targets(hass) == {f"phone:{pixel.entry_id}": "Pixel"}


async def test_two_phones_of_the_same_name(hass, engine, notified, pixel) -> None:
    """Their action only reaches one of them, and nothing tells which: each one is told by its own entity."""
    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    direct = async_mock_service(hass, "notify", "send_message")
    other = MockConfigEntry(domain="mobile_app", title="Pixel 2", state=ConfigEntryState.LOADED)
    other.add_to_hass(hass)
    named(hass, other, "Pixel")
    assert targets(hass) == {"service:mobile_app_pixel": "Mobile app pixel"}
    entity = er.async_get(hass).async_get_or_create("notify", "mobile_app", "second", config_entry=other)
    hass.states.async_set(entity.entity_id, "unknown", {"supported_features": 1})
    second = f"phone:{other.entry_id}"
    assert targets(hass)[second] == "Pixel 2"
    entry = await added(hass, notified, wants(to=(second, "service:mobile_app_pixel")))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert len(direct) == 1
    assert calls[0].data["data"]["clickAction"] == LINK  # a phone for sure, whichever it is
    other.mock_state(hass, ConfigEntryState.NOT_LOADED)


@pytest.mark.parametrize("phones_only", [True, False, None])
async def test_a_group_of_phones_opens_the_page(hass, engine, bell, notified, phones_only) -> None:
    """Only when the user says that it has nothing else."""
    wanted = wants()
    if phones_only is not None:  # None: added before this setting
        wanted["phones_only"] = phones_only
    entry = await added(hass, notified, wanted)
    move(entry, "out_for_delivery")
    await later(hass, entry)
    (call,) = bell
    more = call.data.get("data", {})
    assert (more.get("clickAction"), more.get("url")) == ((LINK, "/parcel-butler") if phones_only else (None, None))


async def test_the_group_of_home_assistant_itself(hass, engine, notified, pixel) -> None:
    """The real one: it hands over what opens the page."""
    calls = async_mock_service(hass, "notify", "mobile_app_pixel")
    group = {"platform": "group", "name": "Family", "services": [{"action": "mobile_app_pixel", "data": {"data": {"ttl": 0}}}]}
    assert await async_setup_component(hass, "notify", {"notify": [group]})
    await hass.async_block_till_done()
    wanted = wants(to=("service:family",))
    wanted["phones_only"] = True
    entry = await added(hass, notified, wanted)
    move(entry, "out_for_delivery")
    await later(hass, entry)
    (call,) = calls
    assert (call.data["data"]["clickAction"], call.data["data"]["url"]) == (LINK, "/parcel-butler")
    assert call.data["data"]["ttl"] == 0


@pytest.mark.parametrize("fails", [False, True])
async def test_a_group_of_phone_entities(hass, engine, notified, pixel, fails) -> None:
    calls = async_mock_service(hass, "notify", "mobile_app_pixel", raise_exception=HomeAssistantError("no") if fails else None)
    direct = async_mock_service(hass, "notify", "send_message")
    registry = er.async_get(hass)
    phone = registry.async_get_or_create("notify", "mobile_app", "pixel", config_entry=pixel)
    other = registry.async_get_or_create("notify", "demo", "tv")
    group = registry.async_get_or_create("notify", "group", "home")
    hass.states.async_set(group.entity_id, "unknown", {"supported_features": 1, "entity_id": [phone.entity_id]})
    entry = await added(hass, notified, wants(to=(f"entity:{group.id}",)))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert [c.data["data"]["clickAction"] for c in calls] == [LINK] * len(calls) and calls and not direct
    # With something else in it, the group itself is told.
    calls.clear()
    hass.states.async_set(group.entity_id, "unknown", {"supported_features": 1, "entity_id": [phone.entity_id, other.entity_id]})
    move(entry, "delivered", delivered=dt_util.utcnow().isoformat())
    await later(hass, entry)
    assert len(direct) == 1 and not calls


async def test_an_entity_and_the_bell_of_home_assistant(hass, engine, notified) -> None:
    calls = async_mock_service(hass, "notify", "send_message")
    registry = er.async_get(hass)
    plain, titled = (registry.async_get_or_create("notify", "chat", name) for name in ("plain", "titled"))
    hass.states.async_set(plain.entity_id, "unknown", {"friendly_name": "Plain"})
    hass.states.async_set(titled.entity_id, "unknown", {"friendly_name": "Titled", "supported_features": 1})
    assert list(targets(hass).values()) == ["Plain", "Titled"]
    entry = await added(hass, notified, wants(to=(f"entity:{plain.id}", f"entity:{titled.id}", "screen:")))
    with patch("custom_components.parcel_butler.notices.persistent_notification.async_create") as create:
        move(entry, "out_for_delivery")
        await later(hass, entry)
    assert [(c.data.get("title"), c.data["message"]) for c in calls] == [
        (None, "Shoes: Out for delivery"), ("Shoes", "Out for delivery"),
    ]
    assert create.call_args.args[1:3] == ("Out for delivery", "Shoes")


async def test_one_out_of_reach_does_not_stop_the_others(hass, engine, bell, notified) -> None:
    async def broken(call):
        raise HomeAssistantError("no")

    hass.services.async_register("notify", "broken", broken)
    entry = await added(hass, notified, wants(to=("service:broken", BELL)))
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert len(bell) == 1


async def test_a_target_that_was_removed(hass, engine, bell, notified) -> None:
    gone = ("phone:gone", "entity:gone", "service:gone")
    entry = await added(hass, notified, wants(to=(BELL, *gone)))
    issues = ir.async_get(hass)
    move(entry, "out_for_delivery")
    await later(hass, entry)
    assert len(bell) == 1
    (issue,) = (i for d, i in issues.issues if d == DOMAIN)
    assert issue.startswith("notification_")
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(entry, subentry, data=wants())
    await hass.async_block_till_done(wait_background_tasks=True)
    await later(hass, entry)
    assert not issues.issues


async def test_two_ticks_at_once(hass, engine, notified) -> None:
    calls, go = [], asyncio.Event()

    async def slow(call):
        calls.append(call)
        await go.wait()

    hass.services.async_register("notify", "slow", slow)
    entry = await added(hass, notified, wants(to=("service:slow",)))
    move(entry, "out_for_delivery")
    now = dt_util.utcnow() + timedelta(minutes=3)
    first = hass.async_create_task(entry.runtime_data.notices.async_tick(now))
    await asyncio.sleep(0)
    await entry.runtime_data.notices.async_tick(now)
    go.set()
    await first
    assert len(calls) == 1


async def test_the_bell_shows_text_only(hass, engine, notified) -> None:
    """Home Assistant shows it as Markdown, and anyone can send a mail."""
    entry = await added(hass, notified, wants("status_changed", to=("screen:",)))
    move(entry, "in_transit", status="![x](https://example.org/x.png) *now* <b>")
    await later(hass, entry)
    (shown,) = persistent_notification._async_get_or_create_notifications(hass).values()
    assert r"\!\[x\](https://example.org/x.png) \*now\* \<b\>" in shown["message"]


# --- Several steps at one stage ---


def passage(hours: float, text: str, stage: str | None = "in_transit") -> dict[str, Any]:
    return {"time": (dt_util.utcnow() - timedelta(hours=hours)).isoformat(), "text": text, "place": "", "stage": stage}


async def on_its_way(hass, notified, bell, *events: str) -> tuple[Any, Parcel]:
    """In transit, which was told, with one step."""
    entry = await added(hass, notified, wants(*events or ("status_changed",)))
    parcel = move(entry, "in_transit", status="Left the warehouse", events=[passage(9, "Left the warehouse")])
    await later(hass, entry)
    bell.clear()
    return entry, parcel


async def test_every_step_of_a_stage_is_told(hass, engine, bell, notified) -> None:
    entry, parcel = await on_its_way(hass, notified, bell)
    events: list = []
    hass.bus.async_listen("parcel_butler_parcel", events.append)
    parcel.events, parcel.status = [passage(1, "Arrived in the country"), *parcel.events], "Arrived in the country"
    await later(hass, entry, 0)
    assert not bell
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Arrived in the country")]
    await later(hass, entry, 10)
    assert not bell and not events
    # The carrier sums it up in the same words: the step itself tells more.
    parcel.events = [passage(0.5, "Handled in Troyes"), *parcel.events]
    await later(hass, entry, 0)
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Handled in Troyes")]


async def test_the_steps_already_there_are_no_news(hass, engine, bell, notified) -> None:
    """After an update, or once a notification was added."""
    entry, parcel = await on_its_way(hass, notified, bell)
    parcel.step = ""
    await later(hass, entry, 0)
    await later(hass, entry)
    assert not bell and parcel.step


@pytest.mark.parametrize("step", [
    passage(72, "Found late"), passage(-48, "Expected"), passage(1, "Being prepared", "registered"), {**passage(1, "No time"), "time": None},
])
async def test_a_step_that_is_no_news(hass, engine, bell, notified, step) -> None:
    entry, parcel = await on_its_way(hass, notified, bell)
    parcel.events = [step]
    parcel.step = "2020-01-01T00:00:00+00:00"
    await later(hass, entry, 0)
    await later(hass, entry)
    assert not bell


async def test_a_step_waits_for_a_reading_cut_halfway(hass, engine, bell, inbox, notified) -> None:
    entry = await notified(wants("status_changed"), box=True)
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    parcel = move(entry, "in_transit", events=[passage(9, "Left the warehouse")])
    await later(hass, entry)
    bell.clear()
    (box,) = entry.runtime_data.mailboxes.values()
    box.held = {parcel.id: []}
    parcel.events = [passage(1, "Arrived in the country"), *parcel.events]
    async with entry.runtime_data._reading:
        await later(hass, entry, 0)
    await later(hass, entry, 0)
    await later(hass, entry)
    assert not bell
    box.held = {}
    await later(hass, entry, 0)
    await later(hass, entry)
    assert said(bell) == [("Shoes", "Arrived in the country")]


async def test_a_step_is_only_for_who_wants_it(hass, engine, bell, notified) -> None:
    entry, parcel = await on_its_way(hass, notified, bell, "delivered")
    parcel.events = [passage(1, "Arrived in the country"), *parcel.events]
    await later(hass, entry, 0)
    await later(hass, entry)
    assert not bell

# --- The form, the button, the diagnostics ---


async def test_add_then_edit(hass, engine, bell, notified) -> None:
    entry = await notified()
    flows = hass.config_entries.subentries
    result = await flows.async_init((entry.entry_id, "notification"), context={"source": "user"})
    assert result["step_id"] == "notification"
    shown = result["data_schema"]({})
    assert (shown["targets"], shown["events"], shown["reminder"], shown["phones_only"]) == ([], list(DEFAULT_EVENTS), True, False)
    result = await flows.async_configure(result["flow_id"], {"targets": []})
    assert result["errors"] == {"targets": "no_target"}
    result = await flows.async_configure(result["flow_id"], {"targets": [BELL], "events": [], "reminder": False})
    assert result["errors"] == {"events": "no_event"}
    result = await flows.async_configure(result["flow_id"], {"targets": [BELL, "screen:"], "events": ["delivered"], "reminder": False})
    assert (result["type"], result["title"]) == ("create_entry", "Bell, Home Assistant")
    await hass.async_block_till_done(wait_background_tasks=True)
    (subentry,) = entry.subentries.values()
    hass.services.async_remove("notify", "bell")
    result = await flows.async_init((entry.entry_id, "notification"), context={"source": "reconfigure", "subentry_id": subentry.subentry_id})
    # The bell was the only service: nothing to say about groups.
    fields = {str(k): k.description["suggested_value"] for k in result["data_schema"].schema}
    assert fields == {"targets": ["screen:"], "events": ["delivered"], "reminder": False}
    result = await flows.async_configure(result["flow_id"], {"targets": ["screen:"], "events": [], "reminder": True})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    (subentry,) = entry.subentries.values()
    assert (subentry.title, subentry.data["reminder"]) == ("Home Assistant", True)


async def test_the_test_button(hass, engine, bell, notified) -> None:
    await notified(wants())
    (button,) = (e.entity_id for e in er.async_get(hass).entities.values() if e.translation_key == "test_notification")

    async def press():
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)

    await press()
    assert said(bell)[0][1] == "This is a test: the notifications about your parcels will arrive here"
    hass.services.async_remove("notify", "bell")
    with pytest.raises(HomeAssistantError):
        await press()


async def test_the_diagnostics_name_nobody(hass, engine, bell, notified) -> None:
    entry = await notified(wants("delivered"))
    told = await async_get_config_entry_diagnostics(hass, entry)
    assert told["notifications"] == [{"targets": ["service"], "events": ["delivered"], "reminder": False, "phones_only": False}]
    assert told["notifications_waiting"] == 0


# --- The words ---


def test_every_language_has_every_text() -> None:
    def holes(text: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    for language, texts in TEXTS.items():
        assert texts.keys() == TEXTS["en"].keys(), language
        assert len(texts["months"].split()) == 12
        assert all(holes(texts[key]) == holes(text) for key, text in TEXTS["en"].items()), language
        assert set(ACTIONS) <= texts.keys()


DATA = {
    "stage": "in_transit", "collected": False, "status": "", "action": "", "expected_from": None, "expected_until": None,
    "expected_day": None, "pickup_until": None, "pickup_point": "",
}


@pytest.mark.parametrize(("kind", "more", "expected"), [
    ("out_for_delivery", {"expected_from": "2027-01-06T08:00", "expected_until": "2027-01-06T13:00"}, "En livraison. Entre 08:00 et 13:00."),
    ("out_for_delivery", {"expected_from": "2027-01-06T00:00", "expected_until": "2027-01-06T13:00"}, "En livraison."),
    ("out_for_delivery", {"expected_from": "2027-01-06", "expected_until": "2027-01-07"}, "En livraison."),
    ("ready_for_pickup", {"pickup_until": "2999-02-03"}, "À retirer. Dernier jour pour le retirer : 3 février."),
    ("ready_for_pickup", {"pickup_until": "2020-02-03"}, "À retirer."),
    ("delivered", {"collected": True}, "Retiré."),
    ("problem", {"stage": "failed_attempt"}, "Le livreur n'a pas pu le remettre."),
    ("status_changed", {"expected_day": "2020-02-03"}, "Il y a du nouveau pour ce colis."),
])
def test_wording(kind: str, more: dict[str, Any], expected: str) -> None:
    assert wording(TEXTS["fr"], kind, {**DATA, **more}) == expected
