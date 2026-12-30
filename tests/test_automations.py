"""What the user's own automations rely on: entities to trigger on, and data to use as it is."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import patch

from pytest_homeassistant.common import async_mock_service

from homeassistant.const import __version__
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails
from .test_integration import act, parcels

EVENT = "event.parcel_butler_parcel"


def entity(hass, key: str) -> Any:
    """By the key of its translation, as its identifier depends on the language."""
    (found,) = (e.entity_id for e in er.async_get(hass).entities.values() if e.translation_key == key)
    return hass.states.get(found)


def on(hass) -> set[str]:
    keys = ("parcel_out_for_delivery", "parcel_to_collect", "parcel_action_needed", "parcel_problem")
    return {key for key in keys if entity(hass, key).state == "on"}


def day(days: int = 0) -> str:
    return (dt_util.now() + timedelta(days=days)).date().isoformat()


async def answer(hass, engine, stage: str, **result) -> None:
    engine.answer = {"carrier": "ups", "result": {
        "current_stage": stage, "last_update": dt_util.utcnow().isoformat(), **result,
    }}
    await act(hass, "refresh")


async def test_each_state_turns_on_and_off(hass, engine, new_entry) -> None:
    await new_entry()
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    assert on(hass) == set()
    for stage, expected in (
        ("out_for_delivery", {"parcel_out_for_delivery"}), ("failed_attempt", {"parcel_problem"}),
        ("ready_for_pickup", {"parcel_to_collect"}), ("delivered", set()),
    ):
        await answer(hass, engine, stage)
        assert on(hass) == expected
        for key in expected:
            assert (entity(hass, key).attributes["count"], entity(hass, key).attributes["names"]) == (1, ["Shoes"])


async def test_something_is_asked_of_the_user(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    (parcel,) = entry.runtime_data.parcels.values()
    parcel.more = {"action": "pay_duties"}
    entry.runtime_data._changed()
    assert on(hass) == {"parcel_action_needed"}
    await act(hass, "mark_delivered", parcel=UPS)
    assert on(hass) == set()


async def test_out_for_delivery_ends_with_the_day(hass, engine, new_entry) -> None:
    """A carrier that never says the rest must not leave it on for days."""
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await answer(hass, engine, "out_for_delivery")
    assert on(hass) == {"parcel_out_for_delivery"}
    tomorrow = dt_util.now() + timedelta(days=1)
    with patch("custom_components.parcel_butler.manager.dt_util.now", return_value=tomorrow):
        entry.runtime_data._async_new_day(tomorrow)
        assert on(hass) == set()


async def test_the_window_and_the_days_left(hass, engine, new_entry) -> None:
    await new_entry()
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    assert (entity(hass, "next_window").state, entity(hass, "days_to_collect").state) == ("unknown", "unknown")

    await answer(hass, engine, "in_transit", expected_delivery=f"{day(1)} 08:00–13:00")
    window = entity(hass, "next_window")
    assert dt_util.as_local(dt_util.parse_datetime(window.state)).isoformat()[:16] == f"{day(1)}T08:00"
    assert dt_util.as_local(window.attributes["until"]).isoformat()[:16] == f"{day(1)}T13:00"
    assert window.attributes["names"] == entity(hass, "next_delivery").attributes["names"] == ["Shoes"]
    (parcel,) = await parcels(hass)
    assert (parcel["expected"], parcel["expected_day"]) == (f"{day(1)}T13:00", day(1))

    await answer(hass, engine, "in_transit", expected_delivery=day(1))  # the day only: no time to trigger on
    assert entity(hass, "next_window").state == "unknown"

    await answer(hass, engine, "ready_for_pickup", pickup_deadline=day(3))
    left = entity(hass, "days_to_collect")
    assert (left.state, left.attributes["unit_of_measurement"], left.attributes["names"]) == ("3", "d", ["Shoes"])
    await answer(hass, engine, "ready_for_pickup", pickup_deadline=day())
    assert entity(hass, "days_to_collect").state == "0"
    await answer(hass, engine, "ready_for_pickup", pickup_deadline=day(-1))
    assert entity(hass, "days_to_collect").state == "unknown"


async def test_one_name_for_the_parcel_everywhere(hass, engine, inbox, new_entry) -> None:
    """Without a template to choose between its name, its contents and its shop. The gift mode applies to it."""
    entry = await new_entry(MAILBOX)
    text = "Your package has shipped.\nA blue lamp\nQuantity: 1\nOrder 123-1234567-1234567"
    await mails(hass, entry, inbox, raw("Amazon <shipment-tracking@amazon.com>", "Your package has shipped", text))
    (parcel,) = await parcels(hass)
    assert parcel["contents"] and parcel["display_name"] == parcel["contents"] == hass.states.get(EVENT).attributes["display_name"]
    hass.config_entries.async_update_entry(entry, options={"gift_mode": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await parcels(hass))[0]["display_name"] == hass.states.get(EVENT).attributes["display_name"] == "Amazon"
    await act(hass, "update_parcel", parcel=parcel["id"], name="For Alex")
    assert (await parcels(hass))[0]["display_name"] == "For Alex"
    assert entity(hass, "in_progress").attributes["names"] == ["For Alex"]


async def test_automations_without_a_template(hass, engine, new_entry) -> None:
    """The ones of the README, run by Home Assistant, with a reload in between, which must start nothing."""
    calls = async_mock_service(hass, "test", "ran")
    entry = await new_entry()
    waiting = entity(hass, "parcel_to_collect").entity_id
    left = entity(hass, "days_to_collect").entity_id
    automations = [
        {"alias": "collect", "triggers": {"trigger": "state", "entity_id": waiting, "from": "off", "to": "on"}},
        {"alias": "last days", "triggers": {"trigger": "numeric_state", "entity_id": left, "below": 2}},
    ]
    # Before that version, it was a preview to turn on.
    if tuple(map(int, __version__.split(".")[:2])) >= (2026, 7):
        automations.append({"alias": "delivered", "triggers": {
            "trigger": "event.received", "target": {"entity_id": EVENT}, "options": {"event_type": ["delivered"]},
        }})
    for automation in automations:
        automation |= {"mode": "queued", "actions": {"action": "test.ran", "data": {"by": automation["alias"]}}}
    assert await async_setup_component(hass, "automation", {"automation": automations})

    def ran() -> list[str]:
        names = [c.data["by"] for c in calls]
        calls.clear()
        return names

    await act(hass, "add_parcel", number=UPS)
    await answer(hass, engine, "ready_for_pickup", pickup_deadline=day(3))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ran() == ["collect"]
    await answer(hass, engine, "ready_for_pickup", pickup_deadline=day(1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ran() == ["last days"]
    await answer(hass, engine, "delivered")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ran() == (["delivered"] if len(automations) == 3 else [])
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert ran() == []
