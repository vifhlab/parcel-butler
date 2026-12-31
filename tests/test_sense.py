"""What the user sees must make sense: no parcel that vanishes, goes backwards or is announced for nothing."""

from datetime import timedelta, timezone
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import async_capture_events, async_fire_time_changed

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import InputRequired, InvalidNumber, NotFound
from custom_components.parcel_butler.mail.imap import MailFolderError, Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.parcels import Parcel

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_integration import ORDER, about, act, count, parcels, read, shop_mail

OTHER = "1Z12345E0205271688"


def ago(**time) -> str:
    return (dt_util.utcnow() - timedelta(**time)).isoformat()


def day(back: int) -> str:
    return (dt_util.now() - timedelta(days=back)).date().isoformat()


def answer(stage: str, **result) -> dict:
    return {"carrier": "ups", "result": {"current_stage": stage, **result}}


def day_sensor(hass) -> str:
    return next(s for s in hass.states.async_all("sensor") if s.entity_id.endswith("next_delivery")).state


def amazon(subject: str, ident: str, days_ago: float, more: str = ""):
    return open_mail(raw(
        "Amazon.fr <confirmation-commande@amazon.fr>", subject, f"{subject}\nN° de commande\n{ORDER}\n{more}",
        ident=f"<{ident}@test>", when=dt_util.utcnow() - timedelta(days=days_ago),
    ))


async def test_older_news_of_the_carrier_do_not_undo_a_mail(hass, engine, inbox, new_entry) -> None:
    """The mail says "ready for pickup", the site of the carrier is late."""
    inbox.return_value = read(about("Votre colis est disponible en point relais", 0, "1"))
    engine.answer = answer("in_transit", last_update=ago(days=1))
    entry = await new_entry(MAILBOX)
    assert (await parcels(hass))[0]["stage"] == "ready_for_pickup"
    # Newer news do, such as a parcel that goes back on its way.
    engine.answer = answer("in_transit", last_update=(dt_util.utcnow() + timedelta(minutes=1)).isoformat())
    await act(hass, "refresh")
    assert (await parcels(hass))[0]["stage"] == "in_transit"
    assert entry.runtime_data.engine_ok


async def test_marked_as_delivered_while_the_carrier_is_asked(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    manager = entry.runtime_data

    async def slow(*_):
        manager.async_mark_delivered(UPS)
        return answer("in_transit")

    with patch.object(engine, "track", slow):
        await act(hass, "refresh")
    assert (await parcels(hass))[0]["stage"] == "delivered"


async def test_number_changed_while_the_carrier_is_asked(hass, engine, new_entry) -> None:
    """The answer is about the former number."""
    entry = await new_entry()
    await act(hass, "add_parcel", number=OTHER, carrier="ups")
    parcel = entry.runtime_data.get(OTHER)

    async def slow(*_):
        parcel.number = UPS
        return answer("delivered", last_update=ago(days=1))

    parcel.next_check = None
    with patch.object(engine, "track", slow):
        await entry.runtime_data.async_track_due()
    assert parcel.stage == "in_transit"


async def test_the_calendar_says_what_is_still_to_come(hass, engine, new_entry) -> None:
    """It said "Delivery today" for a parcel already there, beside a counter that said that none was expected."""
    entry = await new_entry()
    engine.answer = answer("out_for_delivery", last_update=ago(seconds=1))
    await act(hass, "add_parcel", number=UPS)
    parcel = entry.runtime_data.get(UPS)
    parcel.shop, parcel.contents = "Shop", "A lamp"
    entry.runtime_data._changed()
    await hass.async_block_till_done()
    (state,) = hass.states.async_all("calendar")
    assert (state.state, state.attributes["message"]) == ("on", "A lamp")  # named as on the card
    await act(hass, "mark_delivered", parcel=UPS)
    assert (count(hass, "arriving_today"), hass.states.async_all("calendar")[0].state) == (0, "off")
    now = dt_util.now()
    said = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": state.entity_id, "start_date_time": now - timedelta(days=1), "end_date_time": now + timedelta(days=1)},
        blocking=True, return_response=True,
    )
    assert [e["summary"] for e in said[state.entity_id]["events"]] == ["A lamp"]  # its day stays in the calendar


async def test_out_for_delivery_is_today(hass, engine, new_entry) -> None:
    """The counter said one parcel today, the next delivery and the calendar said nothing."""
    today = dt_util.now().date().isoformat()
    entry = await new_entry()
    engine.answer = answer("out_for_delivery", last_update=ago(seconds=1), expected_delivery=day(2))
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    assert (count(hass, "arriving_today"), day_sensor(hass)) == (1, today)
    assert hass.states.async_all("calendar")[0].state == "on"
    assert (await parcels(hass))[0]["expected"] == today
    # Not delivered in the end, and no news since.
    entry.runtime_data.get(UPS).updated = ago(days=1)
    assert entry.runtime_data.expected_day(entry.runtime_data.get(UPS)).isoformat() == day(1)


async def test_out_for_delivery_days_ago_is_not_today(hass, engine, inbox, new_entry) -> None:
    """Without a number, only mails tell: the one of that day does not count for the following ones."""
    inbox.return_value = read(amazon("Votre colis est en cours de livraison", "out", 2))
    entry = await new_entry(MAILBOX, keep_unconfirmed=False)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], count(hass, "arriving_today")) == ("out_for_delivery", 0)
    # Nothing else will come: it leaves like the others, days after its own.
    entry.runtime_data.parcels[parcel["id"]].expected = day(7)
    await act(hass, "refresh")
    assert await parcels(hass) == []


async def test_a_parcel_to_collect_stays(hass, engine, inbox, new_entry) -> None:
    """Pickup points keep a parcel for about two weeks: it must not leave the list before."""
    inbox.return_value = read(
        shop_mail(ORDER, dt_util.now().date() - timedelta(days=7), "a", 9),
        amazon("Votre colis est disponible en point relais", "b", 5),
    )
    entry = await new_entry(MAILBOX, keep_unconfirmed=False)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], count(hass, "to_collect")) == ("ready_for_pickup", 1)
    kept = entry.runtime_data.parcels[parcel["id"]]
    kept.updated = ago(days=16)
    await act(hass, "refresh")
    assert await parcels(hass) == []


async def test_a_parcel_without_news_for_long_is_not_dropped_at_once(hass, engine, new_entry) -> None:
    """The user adds a parcel stuck for two months."""
    entry = await new_entry()
    engine.answer = answer("in_transit", last_update=ago(days=60))
    await act(hass, "add_parcel", number=UPS)
    await entry.runtime_data.async_track_due()
    assert len(await parcels(hass)) == 1


@pytest.mark.parametrize("stage", ["delivered", "returned"])
async def test_finished_parcels_are_kept_from_the_day_we_know(hass, engine, new_entry, stage) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    for age in (2.9, 10):
        engine.answer = answer("in_transit")
        entry.runtime_data.get(UPS).stage, entry.runtime_data.get(UPS).learned = "in_transit", None
        engine.answer = answer(stage, last_update=ago(days=age))
        await act(hass, "refresh")
        with patch("custom_components.parcel_butler.manager.dt_util.utcnow", return_value=dt_util.utcnow() + timedelta(days=1)):
            entry.runtime_data._clean()
        assert [p["stage"] for p in await parcels(hass)] == [stage]


async def test_customs_are_a_step(hass, engine, new_entry) -> None:
    await new_entry()
    events = async_capture_events(hass, "parcel_butler_event")
    engine.answer = answer("customs")
    await act(hass, "add_parcel", number=UPS)
    assert count(hass, "problems") == 0
    assert events[-1].data["type"] == "status_changed"


async def test_the_postcode_of_the_settings_answers_the_carrier(hass, engine, new_entry) -> None:
    entry = await new_entry()
    engine.answer = InputRequired("postcode", "ups")
    await act(hass, "add_parcel", number=UPS)
    assert (await parcels(hass))[0]["needs"] == "postcode"
    engine.answer = answer("in_transit")
    hass.config_entries.async_update_entry(entry, options={**entry.options, "postcode": "75001"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert engine.asked[-1][2] == {"postcode": "75001"}
    assert (await parcels(hass))[0]["needs"] == ""
    # Refused: not asked again at every start.
    engine.answer = InputRequired("postcode", "ups")
    await act(hass, "refresh")
    asked = len(engine.asked)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(engine.asked) == asked


async def test_a_question_is_always_announced(hass, engine, new_entry) -> None:
    await new_entry()
    events = async_capture_events(hass, "parcel_butler_event")
    engine.answer = InvalidNumber("no")
    await act(hass, "add_parcel", number=UPS)
    await act(hass, "add_parcel", number="AMBIGUOUS1")
    assert [(e.data["type"], e.data["needs"]) for e in events] == [
        ("added", ""), ("problem", "carrier"), ("added", ""), ("problem", "carrier"),
    ]


async def test_a_carrier_that_forgets_a_parcel(hass, engine, new_entry) -> None:
    """Not "not known yet": it was."""
    await new_entry()
    engine.answer = answer("in_transit", events=[{"instant": ago(days=1), "description": "Lyon"}])
    await act(hass, "add_parcel", number=UPS)
    engine.answer = NotFound("not_found")
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["error"], parcel["status"]) == ("", "Lyon")


@pytest.mark.parametrize(("found", "says", "announced"), [
    # Delivered long ago, according to a mail, then to the carrier only.
    ([("Votre colis a été expédié", 12), ("Votre colis a été livré", 10)], answer("in_transit"), []),
    ([("Votre colis a été expédié", 9)], answer("delivered", last_update=ago(days=7)), []),
    # Still on its way: once its carrier says so, or cannot tell.
    ([("Votre colis a été expédié", 9)], answer("in_transit"), ["added"]),
    ([("Votre colis a été expédié", 9)], answer("ready_for_pickup"), ["added", "ready_for_pickup"]),
    ([("Votre colis a été expédié", 9)], NotFound("not_found"), ["added"]),
    ([("Votre colis a été expédié", 9)], InputRequired("postcode", "ups"), ["added", "problem"]),
    ([("Votre colis a été expédié", 1)], answer("in_transit"), ["added", "status_changed"]),
])
async def test_old_mails_are_not_news(hass, engine, inbox, new_entry, found, says, announced) -> None:
    """A mailbox is added: its parcels already delivered are not announced one by one."""
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = read(*(about(subject, days, str(days)) for subject, days in found))
    engine.answer = says
    await new_entry(MAILBOX)
    assert [e.data["type"] for e in events] == announced
    assert bool(await parcels(hass)) is bool(announced)


async def test_one_reading_announces_where_a_parcel_is(hass, engine, inbox, new_entry) -> None:
    """Not every step it went through before."""
    events = async_capture_events(hass, "parcel_butler_event")
    inbox.return_value = read(
        amazon("Votre colis a été expédié", "a", 2), amazon("Votre colis est en cours de livraison", "b", 0.1),
        amazon("Votre colis a été livré", "c", 0.01),
    )
    await new_entry(MAILBOX)
    assert [(e.data["type"], e.data["stage"]) for e in events] == [("delivered", "delivered")]


async def test_the_second_parcel_of_an_order_is_not_the_delivered_one(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = read(amazon("Votre colis a été expédié", "a", 3), amazon("Votre colis a été livré", "b", 1))
    await new_entry(MAILBOX)
    inbox.return_value = read(amazon("Votre colis a été expédié", "c", 0, f"Numéro de suivi : {UPS}"))
    await act(hass, "refresh")
    assert sorted((p["number"], p["stage"]) for p in await parcels(hass)) == [("", "delivered"), (UPS, "in_transit")]


async def test_a_number_that_comes_with_the_delivery(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = read(amazon("Votre colis a été expédié", "a", 1))
    await new_entry(MAILBOX)
    inbox.return_value = read(amazon("Votre colis a été livré", "b", 0, f"Numéro de suivi : {UPS}"))
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["carrier_name"], parcel["needs"]) == ("delivered", "UPS", "")
    assert parcel["subject"] == "Votre colis a été livré"


async def test_a_folder_that_no_longer_exists_is_reported(hass, engine, inbox, new_entry) -> None:
    inbox.side_effect = MailFolderError("Colis")
    entry = await new_entry(MAILBOX)
    (key,) = entry.subentries
    issues = ir.async_get(hass)
    assert issues.async_get_issue("parcel_butler", f"mailbox_folder_{key}").translation_placeholders["folder"] == "Colis"
    inbox.side_effect = None
    await act(hass, "refresh")
    assert not issues.async_get_issue("parcel_butler", f"mailbox_folder_{key}")


async def test_another_address_starts_from_its_own_mails(hass, engine, inbox, new_entry) -> None:
    """Where the reading stopped in the former mailbox means nothing in this one."""
    inbox.return_value = {"INBOX": Scan([], {"validity": 1, "uid": 5000})}
    entry = await new_entry(MAILBOX)
    (box,) = entry.subentries.values()
    hass.config_entries.async_update_subentry(
        entry, box, data={**box.data, "email": "new@example.org"}, title="new@example.org", unique_id="new@example.org"
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert inbox.call_args.args[1] == {}


async def test_today_changes_at_midnight(hass, engine, new_entry, freezer) -> None:
    """Even when nothing is heard that night."""
    await new_entry()
    noon = dt_util.start_of_local_day() + timedelta(days=1, hours=12)
    freezer.move_to(noon)
    engine.answer = answer("in_transit", expected_delivery=day(-1))
    await act(hass, "add_parcel", number=UPS)
    assert count(hass, "arriving_today") == 0
    engine.answer = NotFound("not_found", 90000)
    midnight = dt_util.start_of_local_day(noon + timedelta(days=1))
    freezer.move_to(midnight)
    async_fire_time_changed(hass, midnight)
    await hass.async_block_till_done()
    assert count(hass, "arriving_today") == 1


async def test_order_of_the_lists(hass, engine, new_entry) -> None:
    """What waits for the user comes first, even without a day. Delivered parcels go from the latest to the oldest."""
    manager = (await new_entry()).runtime_data

    def add(name: str, stage: str, added: int, **more) -> None:
        parcel = Parcel(id=name, name=name, number=name, stage=stage, added=ago(days=added), **more)
        manager.parcels[name] = parcel

    add("no day, new", "in_transit", 1)
    add("no day, old", "in_transit", 3)
    add("in 3 days", "in_transit", 2, expected=day(-3))
    add("tomorrow", "customs", 2, expected=day(-1))
    add("out", "out_for_delivery", 2, updated=ago(seconds=1))
    add("to collect", "ready_for_pickup", 1)
    # The first one was expected last, and its time is written in another time zone.
    latest = (dt_util.utcnow() - timedelta(days=1)).astimezone(timezone(timedelta(hours=-10))).isoformat()
    add("delivered long ago", "delivered", 9, expected=day(9), delivered=ago(days=3))
    add("just delivered", "delivered", 9, expected=day(0), delivered=latest)
    add("delivered before", "delivered", 9, expected=day(5), delivered=ago(days=1, hours=2))
    async_dispatcher_send(hass, manager.signal)
    await hass.async_block_till_done()

    def names(key: str) -> list[str]:
        (state,) = (s for s in hass.states.async_all("sensor") if s.entity_id.endswith(key) and "days_left" not in s.entity_id)
        return [p["title"] for p in state.attributes["parcels"]]

    assert names("in_progress") == ["to collect", "out", "tomorrow", "in 3 days", "no day, old", "no day, new"]
    assert names("delivered") == ["just delivered", "delivered before", "delivered long ago"]
