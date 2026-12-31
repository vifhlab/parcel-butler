"""The carrier that finishes the way, and what the carriers say beside the stage: duties, requests, returns, opening hours."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.answers import combine, details, opening
from custom_components.parcel_butler.const import DOMAIN

NUMBER, LOCAL = "YT2600000000000001", "1Z999AA10123456784"


def scan(minutes: int, text: str, **more: Any) -> dict[str, Any]:
    """A step, that many minutes ago."""
    return {"time": (dt_util.utcnow() - timedelta(minutes=minutes)).isoformat(), "stage": "in_transit", "status_text": text, **more}


def answer(first: dict[str, Any], local: dict[str, Any] | None = None, **handoff: Any) -> dict[str, Any]:
    data = {"carrier": "la-poste", "source": "la-poste", "result": first}
    if local is not None:
        data["handoff"] = {"carrier": "ups", "number": LOCAL, "basis": "partner", "confirmed": True, "result": local, **handoff}
    return data


async def act(hass, service: str, **data: Any) -> None:
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def parcels(hass) -> list[dict[str, Any]]:
    return (await hass.services.async_call(DOMAIN, "get_parcels", {}, blocking=True, return_response=True))["parcels"]


FIRST = {"current_stage": "in_transit", "events": [scan(5000, "Left China"), scan(90, "Handed over")]}
THERE = {
    "current_stage": "out_for_delivery", "last_status_text": "With the driver", "expected_delivery": "2031-01-02",
    "events": [scan(10, "With the driver"), scan(90, "Received by UPS")],
}


def test_the_two_histories_make_one() -> None:
    both = combine(answer(FIRST, THERE))
    assert both["current_stage"] == "out_for_delivery" and both["last_status_text"] == "With the driver"
    assert sorted(e["status_text"] for e in both["events"]) == ["Left China", "Received by UPS", "With the driver"]
    assert (both["local_carrier"], both["local_number"], both["expected_delivery"]) == ("ups", LOCAL, "2031-01-02")


def test_an_announced_parcel_does_not_go_back() -> None:
    both = combine(answer(FIRST, {"current_stage": "registered", "events": [scan(1, "Announced")]}))
    assert both["current_stage"] == "in_transit" and len(both["events"]) == 3


def test_older_news_do_not_win() -> None:
    delivered = {"current_stage": "delivered", "events": [scan(1, "Delivered")]}
    assert combine(answer(delivered, THERE))["current_stage"] == "delivered"


@pytest.mark.parametrize("handoff", [{"confirmed": False}, {"result": None}])
def test_an_unsure_handover_changes_nothing(handoff) -> None:
    assert combine(answer(FIRST, THERE, **handoff)) == FIRST


def test_the_first_carrier_had_nothing() -> None:
    both = combine({**answer(THERE, THERE), "source": "ups"})
    assert len(both["events"]) == 2 and both["local_number"] == LOCAL


def test_only_the_latest_step_asks() -> None:
    ask = scan(60, "Tax number missing", recipient_action="tax_id")
    assert details({"current_stage": "customs", "events": [ask]})["action"] == "tax_id"
    assert "action" not in details({"current_stage": "in_transit", "events": [scan(5, "Released"), ask]})
    assert details({"current_stage": "exception", "events": [scan(5, "No such street", address_problem=True)]})["action"] == "address"
    assert "action" not in details({"current_stage": "delivered", "events": [ask]})


def test_charges() -> None:
    def told(**charges: Any) -> dict[str, Any]:
        return details({"current_stage": "customs", "import_charges": {"currency": "EUR", **charges}})

    due = told(customs=12.5, carrier_fee=8, carrier_fee_online=2, paid=False, payment_url="https://pay.example/1")
    assert due == {"charges": {"amount": 14.5, "currency": "EUR", "paid": False, "url": "https://pay.example/1"}, "action": "duties"}
    paid = told(customs=12.5, paid=True, payment_url="https://pay.example/1")
    assert paid == {"charges": {"amount": 12.5, "currency": "EUR", "paid": True, "url": ""}}
    assert told(customs=3, payment_url="http://pay.example/1")["charges"]["url"] == ""
    assert told(customs=0, paid=False) == {}


def test_return() -> None:
    assert details({"current_stage": "in_transit", "events": [scan(1, "Back", return_state="under_way")]})["returning"]
    assert "returning" not in details({"current_stage": "in_transit", "events": [scan(1, "x", return_state="called_off")]})
    assert "returning" not in details({"current_stage": "returned", "return_state": "under_way"})


def test_opening_hours() -> None:
    week = [[["09:00", "12:00"], ["14:00", "19:00"]]] * 6 + [[]]
    hours = {"read_at": "2026-12-28T10:00:00Z", "week": week, "days": {"2027-01-01": []}}
    shown = opening(hours, date(2026, 12, 30))  # a Wednesday
    assert shown[0] == {"day": "2026-12-30", "hours": ["09:00 - 12:00", "14:00 - 19:00"]}
    assert shown[2] == {"day": "2027-01-01", "hours": []} and shown[4] == {"day": "2027-01-03", "hours": []}
    assert len(shown) == 5, "nothing sure beyond the week that follows the reading"
    assert opening(None, date(2026, 12, 30)) == [] and opening({"read_at": "?", "week": week}, date(2026, 12, 30)) == []


async def test_all_reaches_the_parcel(hass, engine, new_entry, inbox) -> None:
    asked = async_capture_events(hass, "parcel_butler_event")
    engine.answer = answer(FIRST, {
        **THERE, "current_stage": "customs", "signature_required": True, "waiting_reason": "Waiting for the duties",
        "import_charges": {"currency": "EUR", "customs": 10, "paid": False, "payment_url": "https://pay.example/1"},
    })
    await new_entry()
    await act(hass, "add_parcel", number=NUMBER, carrier="la-poste")
    (parcel,) = await parcels(hass)
    assert (parcel["carrier"], parcel["number"]) == ("la-poste", NUMBER)
    assert (parcel["delivery_carrier_name"], parcel["delivery_number"]) == ("UPS", LOCAL)
    assert parcel["url"] == f"https://ups.example/{LOCAL}"
    assert parcel["action"] == "duties" and parcel["charges"]["amount"] == 10 and parcel["signature"]
    assert parcel["note"] == "Waiting for the duties"
    await act(hass, "refresh")
    assert [e.data["type"] for e in asked].count("action_needed") == 1, "said once"
    # The carrier that finishes the way does not answer this time: it stays known.
    engine.answer = answer(FIRST)
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert parcel["delivery_number"] == LOCAL and not parcel["action"] and not parcel["charges"]


async def test_the_second_number_is_the_same_parcel(hass, engine, new_entry, inbox) -> None:
    engine.answer = answer(FIRST, THERE)
    await new_entry()
    await act(hass, "add_parcel", number=NUMBER, carrier="la-poste")
    with pytest.raises(Exception, match="already"):
        await act(hass, "add_parcel", number=LOCAL, carrier="ups")
    await act(hass, "update_parcel", parcel=LOCAL, name="Lamp")
    assert [(p["number"], p["title"]) for p in await parcels(hass)] == [(NUMBER, "Lamp")]


async def test_the_second_number_was_there_first(hass, engine, new_entry, inbox) -> None:
    await new_entry()
    await act(hass, "add_parcel", number=LOCAL, carrier="ups")
    engine.answer = answer(FIRST, THERE)
    await act(hass, "add_parcel", number=NUMBER, carrier="la-poste")
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["delivery_number"]) == (NUMBER, LOCAL)


async def test_kept_after_a_restart(hass, engine, new_entry, inbox) -> None:
    engine.answer = answer(FIRST, THERE)
    entry = await new_entry()
    await act(hass, "add_parcel", number=NUMBER, carrier="la-poste")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (await parcels(hass))[0]["delivery_number"] == LOCAL


async def test_cainiao_is_not_a_shop(hass, engine, new_entry, inbox) -> None:
    """The engine calls it "AliExpress / Cainiao": misleading on the parcel of another shop."""
    long = "AliExpress / Cainiao"
    known = {**await engine.carriers(), "aliexpress": {"name": long, "color": "", "url": ""}}

    async def carriers() -> dict[str, Any]:
        return known

    engine.carriers = carriers
    engine.answer = answer(FIRST, THERE, carrier="aliexpress", number="DOFR9001234567890HD")
    entry = await new_entry()
    manager = entry.runtime_data
    await act(hass, "add_parcel", number=NUMBER, carrier="la-poste")
    (parcel,) = await parcels(hass)
    assert (parcel["delivery_carrier"], parcel["delivery_carrier_name"]) == ("aliexpress", "Cainiao")
    # Still found by both names, and hidden with the shop in gift mode.
    assert manager._check_carrier("Cainiao") == manager._check_carrier(long) == "aliexpress"
    hass.config_entries.async_update_entry(entry, options={"gift_mode": True, "gift_hide_shop": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    manager = entry.runtime_data
    kept = next(iter(manager.parcels.values()))
    kept.shop = "AliExpress"
    assert manager.summary(kept)["delivery_carrier_name"] == ""
