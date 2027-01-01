"""One odd mail, parcel or carrier must not stop the others, and nothing is done for nothing."""

import asyncio
from datetime import UTC, datetime, timedelta
import json
import time
from unittest.mock import patch

import pytest

from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.health import Health
from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.manager import Manager
from custom_components.parcel_butler.parcels import Parcel, interval
from custom_components.parcel_butler.times import day_of, parse, parse_time
from custom_components.parcel_butler.tracking import AT_ONCE

from .conftest import MAILBOX
from .test_ignored_mails import reasons
from .test_integration import act, mails, parcels

IMPOSSIBLE = "2026-02-30T10:00:00Z"


def add(manager: Manager, *numbers: str, carrier: str | None = "ups", **more) -> list[Parcel]:
    found = [Parcel(id=f"id-{n}", number=n, carrier=carrier, added=dt_util.utcnow().isoformat(), **more) for n in numbers]
    manager.parcels.update({p.id: p for p in found})
    return found


@pytest.mark.parametrize("value", [None, "", IMPOSSIBLE, "2026-12-31T25:00:00Z", "2026-12-31T10:00:00+99:00", "soon"])
def test_times_that_do_not_exist(value) -> None:
    assert parse_time(value) is None
    day = datetime(2026, 12, 31).date() if value and value.startswith("2026-12-31") else None
    assert day_of(value) == day
    assert (parse(value) is None) == (day is None)


@pytest.mark.parametrize("result", [
    {"last_update": IMPOSSIBLE}, {"events": [{"time": IMPOSSIBLE, "description": "x"}]}, {"expected_delivery": IMPOSSIBLE},
    {"pickup_deadline": IMPOSSIBLE}, {"expected_delivery": IMPOSSIBLE, "expected_delivery_from": IMPOSSIBLE},
])
async def test_an_impossible_date_changes_nothing_for_the_others(hass, engine, new_entry, result) -> None:
    manager = (await new_entry()).runtime_data
    add(manager, "A", "B")
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit", **result}}
    await manager.async_track_due()
    await manager.async_track_due()
    assert [n for n, *_ in engine.asked] == ["A", "B"], "each once, then not before its time"
    assert [(p["stage"], p["expected"]) for p in await parcels(hass)] == [("in_transit", None)] * 2


async def test_one_odd_answer_does_not_stop_the_others(hass, engine, new_entry, caplog) -> None:
    manager = (await new_entry()).runtime_data
    odd, fine = add(manager, "A", "B")
    real = engine.track

    async def track(number, *args):
        answer = await real(number, *args)
        return [] if number == "A" else answer

    engine.track = track
    await manager.async_track_due()
    assert (odd.stage, fine.stage) == ("pending", "in_transit")
    assert odd.next_check > dt_util.utcnow().isoformat()
    assert "The answer about a parcel could not be read" in caplog.text


async def test_one_odd_mail_does_not_stop_the_others(hass, engine, inbox, new_entry, caplog) -> None:
    entry = await new_entry(MAILBOX, log_ignored=True)
    inbox.return_value = mails("amazon shipped", "cdiscount ups")
    odd = inbox.return_value["INBOX"].mails[0]

    def read(mail, country):
        if mail is odd:
            raise RuntimeError("odd")
        return read_mail(mail, country)

    with patch("custom_components.parcel_butler.mail_reading.read_mail", side_effect=read):
        await act(hass, "refresh")
    assert len(await parcels(hass)) == 1
    assert "unreadable" in (await reasons(hass)).values()
    (box,) = entry.runtime_data.mailboxes.values()
    assert box.error == "" and entry.runtime_data._cursors


@pytest.mark.parametrize(("sender", "subject", "text"), [
    ("Shop <orders@shop.example.com>", "Your order has shipped", "A lamp 1 pcs" + " 1" * 140 + " x"),
    ("Shop <orders@shop.example.com>", "Your order has shipped", "https://shop.example.com/1 " * 50_000),
    ("DHL <noreply@dhl.de>", "Your parcel is ready for pickup", ("co" + "nsi" * 18 + "!\n") * 20_000),
    ("Vinted <no-reply@vinted.fr>", "Your order has shipped " + "receipt order " * 5_000, "x"),
    (f"A <{'a_at_' * 10_000}@privaterelay.appleid.com>", "Your order has shipped", "x"),
])
def test_no_mail_takes_long_to_read(sender, subject, text) -> None:
    """Nothing else runs meanwhile. Some of these took minutes, or would never have ended."""
    mail = f"From: {sender}\nSubject: {subject}\nDate: Thu, 31 Dec 2026 10:00:00 +0000\n\n{text}".encode()
    start = time.process_time()
    read_mail(open_mail(mail))
    assert time.process_time() - start < 5


async def test_reading_again_an_odd_mail_leaves_the_parcel_where_it_was(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("amazon shipped")
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    (before,) = await parcels(hass)
    assert not before["number"] and before["stage"] != "pending"
    (box,) = manager.mailboxes.values()
    with patch("custom_components.parcel_butler.mail_reading.read_mail", side_effect=RuntimeError("odd")):
        await manager.async_reread(box)
    assert [p["stage"] for p in await parcels(hass)] == [before["stage"]]
    # The same when the reading fails as a whole.
    with patch.object(manager, "_async_read_mails", side_effect=RuntimeError("odd")), pytest.raises(RuntimeError):
        await manager.async_reread(box)
    assert [p["stage"] for p in await parcels(hass)] == [before["stage"]]


async def test_the_choice_of_the_user_wins(hass, engine, new_entry) -> None:
    manager = (await new_entry()).runtime_data
    (parcel,) = add(manager, "AMBIGUOUS1", carrier=None)
    go = asyncio.Event()

    async def recognize(number):
        await go.wait()
        return "la-poste", ["ups", "la-poste"]

    engine.recognize = recognize
    engine.answer = {"result": {"current_stage": "in_transit"}}
    asking = asyncio.create_task(manager.async_track_due())
    await asyncio.sleep(0.01)
    await manager.async_update(parcel.id, carrier="ups")
    go.set()
    await asking
    await hass.async_block_till_done(wait_background_tasks=True)
    assert parcel.carrier == "ups"
    assert [carrier for _, carrier, _ in engine.asked] == ["ups"]


async def test_a_removed_parcel_is_not_asked(hass, engine, new_entry) -> None:
    manager = (await new_entry()).runtime_data
    _, removed, _ = add(manager, "A", "B", "C")
    asked = []

    async def track(number, *_):
        asked.append(number)
        if number == "A":
            manager.async_remove(removed.id)
        return {"carrier": "ups", "result": {"current_stage": "in_transit"}}

    engine.track = track
    await manager.async_track_due()
    assert asked == ["A", "C"]


async def test_a_slow_carrier_does_not_hold_the_others(hass, engine, new_entry) -> None:
    manager = (await new_entry()).runtime_data
    for number, carrier in (("A1", "a"), ("A2", "a"), ("B", "b"), ("C", "c"), ("D", "d"), ("M", "mondial-relay"), ("P", "dpd-fr")):
        add(manager, number, carrier=carrier)
    now, most, together = [], 0, []

    async def track(number, carrier, *_):
        nonlocal most
        now.append(number)
        most = max(most, len(now))
        together.append(set(now))
        await asyncio.sleep(0.01)
        now.remove(number)
        return {"carrier": carrier, "result": {"current_stage": "in_transit"}}

    engine.track = track
    await manager.async_track_due()
    assert most == AT_ONCE and len(together) == 7
    assert not any({"A1", "A2"} <= t or {"M", "P"} <= t for t in together), "never two at the same carrier, nor in the browser"


@pytest.mark.parametrize(("expected", "minutes"), [
    ("2026-07-01T22:00:00+00:00", 30), ("2026-07-02", 30), ("2026-07-02T10:00:00", 30), ("2026-07-02T22:30:00+00:00", 60),
    (IMPOSSIBLE, 60),
])
def test_asked_more_often_on_the_local_day(expected, minutes) -> None:
    now = datetime(2026, 7, 2, 9, tzinfo=UTC).astimezone(dt_util.get_time_zone("Europe/Paris"))
    parcel = Parcel(id="a", stage="in_transit", expected=expected, added="2026-06-30T00:00:00+00:00")
    assert interval(parcel, now) == timedelta(minutes=minutes)


async def test_a_lasting_failure_is_logged_once(hass, engine, inbox, new_entry, caplog) -> None:
    manager = (await new_entry(MAILBOX)).runtime_data
    (key,) = manager.mailboxes
    start = dt_util.utcnow() - timedelta(days=2)
    manager.health[key] = Health(worked=True, failures=5, since=start.isoformat(), last=dt_util.utcnow().isoformat(), reason="x")
    inbox.side_effect = RuntimeError("odd")
    for _ in range(3):
        await manager.async_scan()
    assert caplog.text.count("has not been read since") == 1
    assert sum(r.getMessage().startswith("Could not read") for r in caplog.records) == 1
    assert any(issue.startswith("mailbox_broken") for _, issue in ir.async_get(hass).issues)


async def test_nothing_is_written_without_any_news(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups")
    manager = (await new_entry(MAILBOX)).runtime_data
    inbox.return_value["INBOX"].mails.clear()
    before = json.dumps(manager._data())
    with patch.object(manager._store, "async_delay_save") as save, patch("custom_components.parcel_butler.mail_reading.trashed", return_value=set()):
        await manager.async_scan()
        assert not save.called
        assert json.dumps(manager._data()) == before
    with patch.object(manager._store, "async_delay_save") as save, patch("custom_components.parcel_butler.mail_reading.trashed", return_value={"100"}):
        await manager.async_scan()
        assert save.called
