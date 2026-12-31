"""The integration inside Home Assistant: from mails and carrier answers to entities, events and actions."""

import asyncio
from datetime import timedelta
import json
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.components.frontend import DATA_PANELS
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.const import DOMAIN
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import Detection, EngineError, EngineUnreachable, InputRequired, NotFound
from custom_components.parcel_butler.engine_app import App
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError, Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.parcels import beside

from .conftest import MAILBOX, asked_again
from .samples import GOOD, UPS, raw

SAMPLES = {case[0]: case[1:5] for case in GOOD}


def mails(*names: str) -> dict[str, Scan]:
    found = [open_mail(raw(*SAMPLES[n], ident=f"<{n.replace(" ", "-")}@test>")) for n in names]
    for index, mail in enumerate(found):
        mail.thread = str(100 + index)
    return {"INBOX": Scan(found, {"validity": 1, "uid": len(names)})}


async def act(hass, action, **data):
    answers = action in ("add_parcel", "update_parcel", "get_parcels")
    result = await hass.services.async_call(DOMAIN, action, data, blocking=True, return_response=answers)
    await hass.async_block_till_done(wait_background_tasks=True)
    return result


async def parcels(hass) -> list[dict]:
    return (await act(hass, "get_parcels"))["parcels"]


async def links(hass) -> dict[str, dict]:
    """What the card asks for."""
    connection = Mock()
    hass.data["websocket_api"]["parcel_butler/links"][0](hass, connection, {"id": 1})
    return connection.send_result.call_args.args[1]


def count(hass, key: str) -> int:
    (state,) = (s for s in hass.states.async_all("sensor") if s.entity_id.endswith(key) and "days_left" not in s.entity_id)
    return int(state.state)


async def test_add_track_deliver_remove(hass, engine, new_entry, frontend) -> None:
    await new_entry(postcode="75001")
    assert frontend.call_args.args[1].startswith("/parcel_butler/parcel-butler-card.js?v=")
    events = async_capture_events(hass, "parcel_butler_event")
    tomorrow = (dt_util.now() + timedelta(days=1)).date().isoformat()
    engine.answer = {"carrier": "ups", "result": {
        "current_stage": "in_transit", "expected_delivery": tomorrow,
        "events": [{"instant": "2026-01-01T08:00:00Z", "description": "Old"},
                   {"instant": dt_util.utcnow().isoformat(), "description": "Sorted", "location": "Lyon"}],
    }}
    added = await act(hass, "add_parcel", number=UPS, name="Shoes")
    assert (added["number"], added["carrier_name"]) == (UPS, "UPS")
    assert engine.asked == [(UPS, "ups", {"postcode": "75001"})]
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["status"], parcel["place"]) == ("in_transit", "Sorted", "Lyon")
    assert parcel["url"] == f"https://ups.example/{UPS}"
    assert count(hass, "in_progress") == 1
    assert next(s for s in hass.states.async_all("sensor") if s.entity_id.endswith("next_delivery")).state == tomorrow
    (calendar,) = hass.states.async_all("calendar")
    assert calendar.attributes["message"] == "Shoes"

    with pytest.raises(ServiceValidationError):
        await act(hass, "add_parcel", number=UPS)

    await act(hass, "mark_delivered", parcel=UPS)
    assert (count(hass, "in_progress"), count(hass, "delivered")) == (0, 1)
    assert [e.data["type"] for e in events] == ["added", "status_changed", "delivered"]
    (entity,) = hass.states.async_all("event")
    assert entity.attributes["event_type"] == "delivered"

    await act(hass, "remove_parcel", parcel=UPS)
    assert await parcels(hass) == []
    with pytest.raises(ServiceValidationError):
        await act(hass, "remove_parcel", parcel=UPS)


@pytest.mark.parametrize(
    ("answer", "needs", "error"),
    [
        (InputRequired("postcode", "ups"), "postcode", ""),
        (NotFound("not_found", 60), "", "not_found"),
        (EngineError("challenge", 60), "", "carrier_unavailable"),
    ],
)
async def test_carrier_without_an_answer(hass, engine, new_entry, answer, needs, error) -> None:
    await new_entry()
    engine.answer = answer
    await act(hass, "add_parcel", number=UPS)
    (parcel,) = await parcels(hass)
    assert (parcel["needs"], parcel["error"]) == (needs, error)
    if needs:
        engine.answer = {"carrier": "ups", "result": {"current_stage": "out_for_delivery"}}
        await act(hass, "update_parcel", parcel=UPS, postcode="69001")
        assert engine.asked[-1][2] == {"postcode": "69001"}
        assert (await parcels(hass))[0]["stage"] == "out_for_delivery"


async def test_choose_the_carrier(hass, engine, new_entry) -> None:
    await new_entry()
    await act(hass, "add_parcel", number="AMBIGUOUS1")
    (parcel,) = await parcels(hass)
    assert (parcel["needs"], [c["name"] for c in parcel["choices"]]) == ("carrier", ["UPS", "La Poste"])
    with pytest.raises(ServiceValidationError):
        await act(hass, "update_parcel", parcel=parcel["id"], carrier="nobody")
    await act(hass, "update_parcel", parcel=parcel["id"], carrier="la poste")
    assert engine.asked[-1][:2] == ("AMBIGUOUS1", "la-poste")


async def test_engine_down_then_back(hass, engine, new_entry) -> None:
    engine.down = EngineUnreachable("refused")
    entry = await new_entry()
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, "engine_unreachable")
    engine.down = None
    await act(hass, "add_parcel", number=UPS)
    assert not issues.async_get_issue(DOMAIN, "engine_unreachable")
    assert entry.runtime_data.engine_ok


async def test_add_while_the_engine_is_down(hass, engine, new_entry) -> None:
    """A number is kept, and its carrier found later. Only the engine can read a link: it is refused."""
    entry = await new_entry()
    engine.down = EngineUnreachable("refused")
    with pytest.raises(HomeAssistantError) as caught:
        await act(hass, "add_parcel", number=f"https://ups.example/{UPS}")
    assert caught.value.translation_key == "engine_unreachable"
    assert await parcels(hass) == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, "engine_unreachable")
    await act(hass, "add_parcel", number=UPS, name="A lamp")
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["title"], parcel["stage"]) == (UPS, "A lamp", "pending")
    engine.down = None
    entry.runtime_data.parcels[parcel["id"]].next_check = None
    await act(hass, "refresh")
    assert [(p["number"], p["stage"]) for p in await parcels(hass)] == [(UPS, "in_transit")]


@pytest.mark.parametrize("text", ["abc", "https://ups.example/"])
async def test_add_without_a_number(hass, engine, new_entry, text) -> None:
    await new_entry()
    with pytest.raises(ServiceValidationError) as caught:
        await act(hass, "add_parcel", number=text)
    assert caught.value.translation_key == "no_number"
    assert await parcels(hass) == []


async def test_mails(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups", "vinted no number")
    entry = await new_entry(MAILBOX)
    found = {p["shop"]: p for p in await parcels(hass)}
    assert found["Cdiscount"]["number"] == UPS
    assert (found["Vinted"]["number"], found["Vinted"]["needs"]) == ("", "number")
    assert (count(hass, "in_progress"), count(hass, "to_complete")) == (2, 1)

    # The same mails again change nothing, and a removed parcel does not come back.
    await act(hass, "remove_parcel", parcel=UPS)
    entry.runtime_data._seen.clear()
    await act(hass, "refresh")
    assert [p["shop"] for p in await parcels(hass)] == ["Vinted"]


async def test_a_parcel_without_a_number_moves_with_its_mails(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("amazon shipped")
    await new_entry(MAILBOX)
    for name, stage in (("amazon out", "out_for_delivery"), ("amazon delivered", "delivered")):
        inbox.return_value = mails(name)
        await act(hass, "refresh")
        (parcel,) = await parcels(hass)
        assert parcel["stage"] == stage


@pytest.mark.parametrize("sender", [
    "La Poste-Colissimo <noreply@notif-colissimo-laposte.info>", "DHL <noreply@dhl.de>", "Royal Mail <no-reply@royalmail.com>",
])
async def test_the_carrier_completes_the_parcel_of_its_order(hass, engine, inbox, new_entry, sender) -> None:
    inbox.return_value = mails("amazon weekday")
    await new_entry(MAILBOX)
    engine.answer = NotFound("not yet")
    text = f"Your parcel is on its way.\nTracking number: {UPS}\nReference: 171-1234567-7654321"
    inbox.return_value = {"INBOX": Scan([open_mail(raw(sender, "Your parcel is on its way", text))], {"validity": 1, "uid": 2})}
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["shop"], parcel["number"], parcel["needs"]) == ("Amazon", UPS, "")


async def test_a_parcel_delivered_long_ago(hass, engine, inbox, new_entry) -> None:
    """Just found in a mail, it is left out. Known to the user, it shows for a while instead of vanishing."""
    old = {"carrier": "ups", "result": {"current_stage": "delivered", "last_update": "2026-01-05T10:00:00+00:00"}}
    engine.answer = old
    inbox.return_value = mails("ebay en")
    entry = await new_entry(MAILBOX)
    assert await parcels(hass) == []

    await act(hass, "add_parcel", number=UPS)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["delivered"], count(hass, "delivered")) == ("delivered", "2026-01-05T10:00:00+00:00", 1)
    entry.runtime_data.get(parcel["id"]).learned = (dt_util.utcnow() - timedelta(days=6)).isoformat()
    await entry.runtime_data.async_track_due()
    assert await parcels(hass) == []


async def test_a_late_answer_does_not_hide_the_parcel(hass, engine, inbox, new_entry) -> None:
    engine.answer = EngineError("timeout")
    inbox.return_value = mails("ebay en")
    entry = await new_entry(MAILBOX)
    assert len(await parcels(hass)) == 1
    engine.answer = {"carrier": "ups", "result": {"current_stage": "delivered", "last_update": "2026-01-05T10:00:00+00:00"}}
    await entry.runtime_data.async_retry()
    await hass.async_block_till_done(wait_background_tasks=True)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], count(hass, "delivered")) == ("delivered", 1)


async def test_the_name_of_the_shop_is_not_enough(hass, engine, inbox, new_entry) -> None:
    """A carrier that only names Amazon may be about another parcel, even with a single one on its way."""
    inbox.return_value = mails("amazon weekday")
    await new_entry(MAILBOX)
    inbox.return_value = mails("colissimo delivered")
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["number"]) == ("shipped", "")


async def test_complete_by_hand(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("vinted no number")
    await new_entry(MAILBOX)
    (parcel,) = await parcels(hass)
    await act(hass, "update_parcel", parcel=parcel["id"], number=f"https://www.ups.com/track?tracknum={UPS}")
    (parcel,) = await parcels(hass)
    assert (parcel["shop"], parcel["number"], parcel["needs"], parcel["stage"]) == ("Vinted", UPS, "", "in_transit")


async def test_mails_wait_for_the_engine(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups")
    engine.down = EngineUnreachable("refused")
    await new_entry(MAILBOX)
    assert await parcels(hass) == []
    engine.down = None
    await act(hass, "refresh")
    assert [p["number"] for p in await parcels(hass)] == [UPS]


async def test_mailbox_refused(hass, engine, inbox, new_entry) -> None:
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry(MAILBOX)
    assert asked_again(entry) == ["Gmail"]
    inbox.side_effect = None
    await act(hass, "refresh")
    assert not asked_again(entry)


async def test_parcels_survive_a_restart(hass, engine, new_entry, hass_storage) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS, name="Shoes")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [p["title"] for p in await parcels(hass)] == ["Shoes"]
    await hass.config_entries.async_remove(entry.entry_id)
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage


async def test_diagnostics_hold_nothing_personal(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups", "vinted no number", "steps forwarded", "tracking information")
    entry = await new_entry(MAILBOX)
    told = await async_get_config_entry_diagnostics(hass, entry)
    assert {(p["shop"], p["number_found"], p["order_found"]) for p in told["parcels"]} == {
        ("Cdiscount", True, True), ("Vinted", False, False), ("", False, True), ("other", True, True),
    }
    text = json.dumps(told)
    assert '"carrier": "ups"' in text
    for private in (UPS, MAILBOX["email"], MAILBOX["password"], "2512281234ABCDE", "Jane", "A100200"):
        assert private not in text


async def test_diagnostics_tell_the_settings_and_what_is_kept_aside(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups", "vinted no number")
    entry = await new_entry({**MAILBOX, "folders": ["INBOX", "Jane Doe"]}, show_unnumbered=False, postcode="75011", keep_days=9)
    told = await async_get_config_entry_diagnostics(hass, entry)
    assert (told["state"], told["keep_days"], told["scan_minutes"], told["postcode_set"]) == ("loaded", 9, 10, True)
    assert {p["shop"]: p["shown"] for p in told["parcels"]} == {"Cdiscount": True, "Vinted": False}
    (box,) = told["mailboxes"]
    assert (box["folders"], box["sign_in"], box["read_again_waiting"]) == (2, "password", False)
    assert "75011" not in json.dumps(told) and "Jane" not in json.dumps(told)


async def test_diagnostics_tell_why_the_engine_does_not_answer(hass, engine, inbox, new_entry) -> None:
    unreachable = EngineUnreachable("Cannot connect to host nas.jane.example:8080")
    unreachable.__cause__ = TimeoutError()
    entry = await new_entry()
    for down, code in ((unreachable, "TimeoutError"), (EngineError("503"), "503"), (EngineError("maintenance"), "maintenance")):
        engine.down = down
        await entry.runtime_data._async_load_carriers()
        told = await async_get_config_entry_diagnostics(hass, entry)
        assert (told["engine_ok"], told["engine_error"]) == (False, code)
        assert "jane" not in json.dumps(told)
    engine.down = None
    await entry.runtime_data._async_load_carriers()
    told = await async_get_config_entry_diagnostics(hass, entry)
    assert (told["engine_ok"], told["engine_error"]) == (True, "")


async def test_diagnostics_of_an_integration_that_is_turned_off(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    assert await hass.config_entries.async_unload(entry.entry_id)
    told = await async_get_config_entry_diagnostics(hass, entry)
    assert (told["state"], told["show_unnumbered"]) == ("not_loaded", True)
    assert "parcels" not in told and MAILBOX["email"] not in json.dumps(told)


async def press_reread(hass) -> None:
    (button,) = (s.entity_id for s in hass.states.async_all("button") if s.entity_id.endswith("read_old_mails_again"))
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_reading_mails_again(hass, engine, inbox, new_entry) -> None:
    """Goes back as far as the setting says, completes what is known and brings nothing back."""
    inbox.return_value = mails("vinted no number", "amazon weekday", "cdiscount ups")
    entry = await new_entry(MAILBOX, lookback_days=30)
    manager = entry.runtime_data
    by_shop = {p.shop: p for p in manager.parcels.values()}
    # Filed by an earlier version: a wrong carrier, and no trace of the mail.
    by_shop["Amazon"].carrier, by_shop["Amazon"].message_id = "la-poste", ""
    by_shop["Amazon"].order_url = ""
    await act(hass, "remove_parcel", parcel=by_shop["Vinted"].id)
    await act(hass, "remove_parcel", parcel=UPS)
    events = async_capture_events(hass, "parcel_butler_event")

    await press_reread(hass)
    _, cursors, since = inbox.call_args.args
    assert cursors == {}
    assert since == (dt_util.now() - timedelta(days=30)).date()
    (parcel,) = await parcels(hass)
    assert (parcel["shop"], parcel["carrier"]) == ("Amazon", None)
    assert parcel["mail_url"].endswith("#all/thread-f:101")
    assert parcel["order_url"] == "https://www.amazon.fr/your-orders/order-details?orderID=171-1234567-7654321"
    assert not events

    # Afterwards, only new mails are read, as usual.
    await act(hass, "refresh")
    assert inbox.call_args.args[1] != {}


async def press_new_mails(hass) -> None:
    await hass.services.async_call("button", "press", {"entity_id": "button.gmail_check_for_new_mails"}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_checking_for_new_mails(hass, engine, inbox, new_entry) -> None:
    """Goes on from the last reading, and reads nothing old again."""
    inbox.return_value = {"INBOX": Scan([], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    assert await parcels(hass) == []
    inbox.reset_mock()
    inbox.return_value = mails("cdiscount ups")
    await press_new_mails(hass)
    assert inbox.call_count == 1
    assert inbox.call_args.args[1] == {"INBOX": {"validity": 1, "uid": 1}}
    assert [p["number"] for p in await parcels(hass)] == [UPS]

    # The old mails are being read: the new ones come with them.
    (box,) = entry.runtime_data.mailboxes.values()
    box.rereading = True
    await press_new_mails(hass)
    assert inbox.call_count == 1
    box.rereading = False

    inbox.side_effect = MailError("no")
    with pytest.raises(HomeAssistantError) as err:
        await press_new_mails(hass)
    assert err.value.translation_key == "account_unreachable"


async def test_a_parcel_completed_by_hand_does_not_come_back(hass, engine, inbox, new_entry) -> None:
    """Its mail does not give the number: it is by the mail that it is recognized."""
    mail = open_mail(raw("Boutique <info@boutique.example>", "Votre colis est en cours d'acheminement", "Bonjour", ident="<x@test>"))
    inbox.return_value = {"INBOX": Scan([mail], {"validity": 1, "uid": 1})}
    await new_entry(MAILBOX)
    (parcel,) = await parcels(hass)
    await act(hass, "update_parcel", parcel=parcel["id"], number=UPS)
    await act(hass, "remove_parcel", parcel=UPS)
    await press_reread(hass)
    assert await parcels(hass) == []


@pytest.mark.parametrize("fails", [False, True])
async def test_reading_mails_again_shows(hass, engine, inbox, new_entry, fails) -> None:
    """From the button to the end, even when it has to wait for its turn. Pressing twice does not read twice."""
    entry = await new_entry(MAILBOX)
    manager = entry.runtime_data
    (box,) = manager.mailboxes.values()

    def shown() -> tuple[str, bool]:
        return (
            hass.states.get("binary_sensor.gmail_reading_mails_again").state,
            hass.states.get("sensor.parcel_butler_in_progress").attributes["rereading"],
        )

    assert shown() == ("off", False)
    inbox.reset_mock()
    inbox.side_effect = MailError("no") if fails else None
    async with manager._reading:
        first = hass.async_create_task(manager.async_reread(box))
        await asyncio.sleep(0)
        assert shown() == ("on", True)
        await manager.async_reread(box)
        assert shown() == ("on", True)
    if fails:
        with pytest.raises(HomeAssistantError):
            await first
    else:
        await first
    await hass.async_block_till_done(wait_background_tasks=True)
    assert shown() == ("off", False)
    assert inbox.call_count == 1


async def test_reading_again_corrects_a_wrong_stage(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("amazon steps", "vinted no number", "zalando")
    entry = await new_entry(MAILBOX)
    by_shop = {p.shop: p for p in entry.runtime_data.parcels.values()}
    # Misread by an earlier version, and a mail that was no parcel at all.
    wrong, by_hand, none = by_shop["Amazon"], by_shop["Vinted"], by_shop["Zalando"]
    wrong.stage, wrong.delivered = "delivered", (dt_util.utcnow() - timedelta(days=1)).isoformat()
    await act(hass, "mark_delivered", parcel=by_hand.id)
    order = raw("Zalando <info@service-mail.zalando.fr>", "Votre commande est confirmée", ident=none.message_id)
    (folder,) = inbox.return_value.values()
    folder.mails[2] = open_mail(order)
    events = async_capture_events(hass, "parcel_butler_event")

    engine.down = EngineUnreachable("refused")
    await press_reread(hass)
    engine.down = None
    await press_reread(hass)
    assert sorted((p.shop, p.stage) for p in entry.runtime_data.parcels.values()) == [
        ("Amazon", "shipped"), ("Vinted", "delivered")
    ]
    assert not events


async def test_reading_again_waits_for_the_engine(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    inbox.return_value = mails("cdiscount ups")
    entry.runtime_data._seen["<cdiscount-ups@test>"] = None
    engine.down = EngineUnreachable("refused")
    with pytest.raises(HomeAssistantError):
        await press_reread(hass)
    assert await parcels(hass) == []
    engine.down = None
    await act(hass, "refresh")
    assert [p["number"] for p in await parcels(hass)] == [UPS]


@pytest.mark.parametrize(("provider", "url"), [
    ("gmail", "https://mail.google.com/mail/?authuser=test%40example.org#all/thread-f:100"),
    ("fastmail", "https://app.fastmail.com/mail/search:msgid:%3Ccdiscount-ups%40test%3E"),
    ("icloud", "message:%3Ccdiscount-ups%40test%3E"),
])
async def test_link_to_the_mail(hass, engine, inbox, new_entry, provider, url) -> None:
    inbox.return_value = mails("cdiscount ups")
    await new_entry({**MAILBOX, "provider": provider})
    (parcel,) = await parcels(hass)
    assert parcel["mail_url"] == url


def about(subject: str, days_ago: int, thread: str, number: str = UPS):
    """A mail about this number. `thread` also tells it from the others."""
    text = f"Numéro de suivi UPS : {number}"
    mail = open_mail(raw(
        "Cdiscount <noreply@cdiscount.com>", subject, text, ident=f"<{thread}@test>",
        when=dt_util.utcnow() - timedelta(days=days_ago),
    ))
    mail.thread = thread
    return mail


def read(*found) -> dict[str, Scan]:
    return {"INBOX": Scan(list(found), {"validity": 1, "uid": 1})}


async def test_the_latest_mail_is_the_one_to_open(hass, engine, inbox, new_entry) -> None:
    """The latest that says where the parcel is, in whatever order they are read."""
    shipped, ready = about("Votre colis a été expédié", 3, "201"), about("Votre colis est disponible en point relais", 1, "202")
    inbox.return_value = read(shipped)
    entry = await new_entry(MAILBOX)
    kept = next(iter(entry.runtime_data.parcels.values()))
    kept.mail_trashed = True
    inbox.return_value = read(ready)
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert parcel["mail_url"].endswith("thread-f:202")
    assert (parcel["subject"], parcel["mail_trashed"]) == ("Votre colis est disponible en point relais", False)
    assert kept.message_id == "<201@test>"

    # An older mail that comes late, or one that says nothing about the parcel, changes nothing.
    inbox.return_value = read(about("Votre colis a été expédié", 2, "203"), about("Votre facture", 0, "204"))
    await act(hass, "refresh")
    assert (await parcels(hass))[0]["mail_url"].endswith("thread-f:202")

    # Kept by an earlier version, with the first mail only: reading them again is enough.
    kept.shown_id = kept.shown_date = ""
    kept.mail_thread = "201"
    inbox.return_value = read(ready, shipped)
    await press_reread(hass)
    assert (await parcels(hass))[0]["mail_url"].endswith("thread-f:202")


SHIPPED, INSURED = "Tracking information for your order #7000012345", "Your order #7000012345 shipping insurance is now active"


async def test_the_mail_of_the_insurance_is_not_the_one_to_open(hass, engine, inbox, new_entry) -> None:
    """It names the parcel and says that it left, after the mail that matters."""
    shipped, insured = about(SHIPPED, 3, "201"), about(INSURED, 2, "202")
    inbox.return_value = read(shipped, insured)
    entry = await new_entry(MAILBOX)
    (parcel,) = await parcels(hass)
    assert (parcel["subject"], parcel["mail_url"][-3:]) == (SHIPPED, "201")

    # Kept by an earlier version: reading them again is enough.
    kept = next(iter(entry.runtime_data.parcels.values()))
    kept.shown_id, kept.subject, kept.mail_thread = "<202@test>", INSURED, "202"
    kept.shown_date = (dt_util.utcnow() - timedelta(days=2)).isoformat()
    await press_reread(hass)
    (parcel,) = await parcels(hass)
    assert (parcel["subject"], parcel["mail_url"][-3:]) == (SHIPPED, "201")


async def test_the_mail_of_the_insurance_is_better_than_none(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = read(about(INSURED, 2, "202"))
    await new_entry(MAILBOX)
    assert (await parcels(hass))[0]["mail_url"].endswith("202")
    inbox.return_value = read(about(SHIPPED, 3, "201"))
    await act(hass, "refresh")
    assert (await parcels(hass))[0]["mail_url"].endswith("201")


@pytest.mark.parametrize(("subject", "expected"), [
    (INSURED, True), ("L'assurance de votre colis est active", True), ("Ihre Transportversicherung ist aktiv", True),
    ("El seguro de tu envío está activo", True), ("Your parcel is insured and on its way", False),
    ('Shipped: "Insurance folder A4"', False), ("La tua assicurata è stata consegnata", False), ("Pago seguro confirmado", False),
])
def test_what_is_beside_the_point(subject, expected) -> None:
    assert beside(subject) is expected


@pytest.mark.parametrize(("second", "expected"), [("orange", "thread-f:201"), ("fastmail", "%3C202%40test%3E")])
async def test_the_latest_mail_in_another_mailbox(hass, engine, inbox, new_entry, second, expected) -> None:
    """Without links there, the button keeps the mail it can open."""
    boxes = {
        "test@example.org": read(about("Votre colis a été expédié", 3, "201")),
        "other@example.org": read(about("Votre colis est disponible en point relais", 1, "202")),
    }
    inbox.side_effect = lambda account, *_: next(boxes[u] for u in account.usernames if u in boxes)
    await new_entry(MAILBOX, {**MAILBOX, "provider": second, "email": "other@example.org"})
    (parcel,) = await parcels(hass)
    assert parcel["mail_url"].endswith(expected)


async def test_link_to_the_mail_of_a_parcel_from_an_earlier_version(hass, engine, inbox, new_entry) -> None:
    """Its conversation was not kept: no link rather than one that may lead nowhere, until the mails are read again."""
    inbox.return_value = mails("cdiscount ups")
    entry = await new_entry(MAILBOX)
    next(iter(entry.runtime_data.parcels.values())).mail_thread = ""
    assert (await parcels(hass))[0]["mail_url"] == ""
    await press_reread(hass)
    assert (await parcels(hass))[0]["mail_url"].endswith("#all/thread-f:100")


async def test_link_to_the_mail_at_microsoft(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    """Given by Microsoft, and asked again as it changes when the mail moves."""
    login, messages = "https://login.microsoftonline.com/common/oauth2/v2.0/token", "https://graph.microsoft.com/v1.0/me/messages"
    token = {"access_token": "a", "refresh_token": "r", "expires_at": dt_util.utcnow().timestamp() + 3000}
    box = {"provider": "outlook", "server": "x", "email": "test@example.org", "client_id": "c", "token": token}
    link = "https://outlook.live.com/owa/?ItemID="
    aioclient_mock.post(login, json={"access_token": "g", "refresh_token": "r2"})
    aioclient_mock.get(messages, json={"value": [{"webLink": link + "1"}]})
    inbox.return_value = mails("cdiscount ups")
    entry = await new_entry(box)
    assert (await parcels(hass))[0]["mail_url"] == link + "1"
    (saved,) = entry.subentries.values()
    assert (saved.data["token"]["access_token"], saved.data["token"]["refresh_token"]) == ("a", "r2")

    inbox.return_value = {}
    for answer, expected in (
        ({"json": {"value": [{"webLink": link + "2"}]}}, link + "2"), ({"status": 503}, link + "2"), ({"json": {"value": []}}, ""),
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(messages, **answer)
        await act(hass, "refresh")
        assert (await parcels(hass))[0]["mail_url"] == expected


async def test_no_link_when_microsoft_was_not_asked(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    """Signed in with an earlier version: the mailbox still works, and Microsoft is not asked over and over."""
    token = {"access_token": "a", "refresh_token": "r", "expires_at": dt_util.utcnow().timestamp() + 3000}
    aioclient_mock.post(
        "https://login.microsoftonline.com/common/oauth2/v2.0/token", status=400, json={"error": "invalid_grant"}
    )
    inbox.return_value = mails("cdiscount ups")
    entry = await new_entry(
        {"provider": "outlook", "server": "x", "email": "test@example.org", "client_id": "c", "token": token}
    )
    await act(hass, "refresh")
    assert (await parcels(hass))[0]["mail_url"] == ""
    assert aioclient_mock.call_count == 1
    (box,) = entry.runtime_data.mailboxes.values()
    assert box.error == ""
    assert box.link_token == {}


async def test_mail_moved_to_the_trash_and_back(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups")
    await new_entry(MAILBOX)
    inbox.return_value = {}
    for found, expected in (({"100"}, True), (None, True), (MailError("gone"), True), (set(), False)):
        with patch("custom_components.parcel_butler.mail_reading.trashed", side_effect=[found]) as trashed:
            await act(hass, "refresh")
        assert trashed.call_args.args[1] == {"100"}
        assert (await parcels(hass))[0]["mail_trashed"] is expected


async def test_no_link_when_the_provider_has_none(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups")
    await new_entry({**MAILBOX, "provider": "orange"})
    assert (await parcels(hass))[0]["mail_url"] == ""


async def test_service_information(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, data={"engine_app": False})
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    main, box = sorted(devices, key=lambda d: d.name != "Parcel Butler")
    assert main.configuration_url == "homeassistant://parcel-butler"
    version = entry.runtime_data.version
    assert (main.manufacturer, main.model, main.sw_version) == ("vifhlab", "universal-parcel-scraper", version)
    assert (box.manufacturer, box.model, box.sw_version) == ("vifhlab", "Gmail", version)


async def test_a_better_engine_is_asked_at_once(hass, engine, new_entry) -> None:
    entry = await new_entry()
    engine.answer = EngineError("challenge", 60)
    await act(hass, "add_parcel", number=UPS)
    assert (await async_get_config_entry_diagnostics(hass, entry))["parcels"][0]["reason"] == "challenge"
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit"}}
    await entry.runtime_data.async_retry()
    assert (await parcels(hass))[0]["stage"] == "in_transit"


@pytest.mark.parametrize(
    ("app", "browser", "error"),
    [(True, False, "browser_needed"), (True, True, "carrier_unavailable"), (False, False, "carrier_unavailable")],
)
async def test_a_carrier_that_requires_the_browser(hass, engine, new_entry, app, browser, error) -> None:
    look = {key: App(key, "9", True, f"http://{key}", {}) for key in ("engine", *(["browser"] if browser else []))}
    with patch("custom_components.parcel_butler.engine_app.async_look", return_value=look):
        await new_entry(data={"engine_app": app})
    engine.answer = EngineError("indeterminate", 60)
    with patch("custom_components.parcel_butler.tracking.BROWSER_CARRIERS", {"ups"}):
        await act(hass, "add_parcel", number=UPS)
    assert (await parcels(hass))[0]["error"] == error


@pytest.mark.parametrize(("language", "title"), [("fr", "Mes colis"), ("nl", "My parcels")])
async def test_the_page_in_the_sidebar(hass, engine, new_entry, language, title) -> None:
    hass.config.language = language
    entry = await new_entry()
    panel = hass.data[DATA_PANELS]["parcel-butler"]
    assert panel.sidebar_title == title
    assert panel.config["_panel_custom"]["module_url"].startswith("/parcel_butler/parcel-butler-card.js?v=")
    await hass.config_entries.async_unload(entry.entry_id)
    assert "parcel-butler" not in hass.data[DATA_PANELS]


def shop_mail(order: str, day, ident: str, days_ago: int):
    text = f"Votre colis a été expédié.\nLivraison prévue : {day:%d/%m/%Y}\nN° de commande\n{order}"
    return open_mail(raw(
        "Amazon.fr <confirmation-commande@amazon.fr>", 'Expédié : "Article..."', text, ident=f"<{ident}@test>",
        when=dt_util.utcnow() - timedelta(days=days_ago),
    ))


async def test_a_shop_without_order_numbers(hass, engine, inbox, new_entry) -> None:
    def vinted(subject: str, days_ago: int):
        when = dt_util.utcnow() - timedelta(days=days_ago)
        return open_mail(raw("Vinted <no-reply@vinted.fr>", subject, "Bonjour", when=when, ident=f"<{days_ago}@test>"))

    inbox.return_value = {"INBOX": Scan([vinted("Ton colis est en route !", 1)], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    # The only parcel of this shop, but without an order number nothing says that this mail is about it.
    inbox.return_value = {"INBOX": Scan([vinted("Ton colis a été livré", 0)], {"validity": 1, "uid": 2})}
    await act(hass, "refresh")
    (parcel,) = entry.runtime_data.parcels.values()
    assert parcel.stage == "shipped"


async def test_parcels_without_a_number_are_kept_aside(hass, engine, inbox, new_entry) -> None:
    today, order = dt_util.now().date(), "171-0000000-0000001"
    first = shop_mail(order, today, "a", 1)
    inbox.return_value = {"INBOX": Scan([first], {"validity": 1, "uid": 1})}
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX, show_unnumbered=False)
    assert len(entry.runtime_data.parcels) == 1  # known, but not shown
    assert not await parcels(hass)
    assert not events
    assert hass.states.get("calendar.parcel_butler_delivery_calendar").state == "off"
    assert {s.state for s in hass.states.async_all("sensor") if "parcels" in s.attributes} == {"0"}

    text = f"Votre colis a été expédié.\nN° de commande\n{order}\nNuméro de suivi : {UPS}"
    second = open_mail(raw("Amazon.fr <confirmation-commande@amazon.fr>", "Expédié : votre colis", text, ident="<b@test>"))
    inbox.return_value = {"INBOX": Scan([second], {"validity": 1, "uid": 2})}
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["order"]) == (UPS, order)
    assert events[0].data["type"] == "added"


ORDER = "171-0000000-0000001"


@pytest.mark.parametrize("order_of_arrival", [(0, 1, 2), (2, 1, 0), (1, 0, 2), (1, 2, 0), (0, 2, 1), (2, 0, 1)])
async def test_what_is_known_is_combined(hass, engine, inbox, new_entry, order_of_arrival) -> None:
    """A shop without the number, a carrier with both, a shop that says more: one parcel, in any order, from two mailboxes."""
    day = dt_util.now().date() + timedelta(days=1)
    carrier = f"Votre colis {UPS} est en cours de livraison. Référence : {ORDER}"
    known = [
        shop_mail(ORDER, day, "shop", 3),
        open_mail(raw("UPS <no-reply@ups.com>", "Votre colis est en cours de livraison", carrier, ident="<ups@test>")),
        shop_mail(ORDER, day, "again", 2),
    ]
    inbox.return_value = {}
    other = {**MAILBOX, "email": "other@example.com"}
    entry = await new_entry(MAILBOX, other)
    boxes = list(entry.runtime_data.mailboxes.values())
    for position, index in enumerate(order_of_arrival):
        scans = {"INBOX": Scan([known[index]], {"validity": 1, "uid": position + 1})}
        await entry.runtime_data._async_read(scans, boxes[position % 2])
    (parcel,) = entry.runtime_data.parcels.values()
    assert (parcel.number, parcel.shop, parcel.order) == (UPS, "Amazon", ORDER)
    assert parcel.expected
    assert ORDER not in str(parcel.references)


async def test_a_number_known_before_its_order(hass, engine, inbox, new_entry) -> None:
    """The carrier gave the number, the shop the order, then a mail gives both."""
    texts = [
        ("UPS <no-reply@ups.com>", f"Votre colis {UPS} a été expédié."),
        ("Amazon.fr <confirmation-commande@amazon.fr>", f"Votre colis a été expédié.\nN° de commande\n{ORDER}"),
        ("Amazon.fr <confirmation-commande@amazon.fr>",
         f"Votre colis a été expédié.\nN° de commande\n{ORDER}\nNuméro de suivi : {UPS}"),
    ]
    entry = None
    for index, (sender, text) in enumerate(texts):
        mail = open_mail(raw(sender, "Votre colis a été expédié", text, ident=f"<{index}@test>"))
        inbox.return_value = {"INBOX": Scan([mail], {"validity": 1, "uid": index + 1})}
        if entry is None:
            entry = await new_entry(MAILBOX)
        else:
            await act(hass, "refresh")
        assert len(entry.runtime_data.parcels) == (1, 2, 1)[index]
    (parcel,) = entry.runtime_data.parcels.values()
    assert (parcel.number, parcel.shop, parcel.order) == (UPS, "Amazon", ORDER)


async def test_an_order_in_several_parcels(hass, engine, inbox, new_entry) -> None:
    """A mail that only gives the order cannot tell which one it is about."""
    numbers = (UPS, "1Z12345E0205271688")
    found = [
        open_mail(raw(
            "Amazon.fr <confirmation-commande@amazon.fr>", "Votre colis a été expédié",
            f"Votre colis a été expédié.\nN° de commande\n{ORDER}\nNuméro de suivi : {number}", ident=f"<{number}@test>",
        ))
        for number in numbers
    ]
    inbox.return_value = {"INBOX": Scan(found, {"validity": 1, "uid": 2})}
    entry = await new_entry(MAILBOX)
    assert {p.number for p in entry.runtime_data.parcels.values()} == set(numbers)
    before = [(p.stage, p.expected) for p in entry.runtime_data.parcels.values()]
    late = shop_mail(ORDER, dt_util.now().date(), "late", 0)
    inbox.return_value = {"INBOX": Scan([late], {"validity": 1, "uid": 3})}
    await act(hass, "refresh")
    assert [(p.stage, p.expected) for p in entry.runtime_data.parcels.values()] == before


async def test_a_parcel_past_its_day_leaves_the_list(hass, engine, inbox, new_entry) -> None:
    today = dt_util.now().date()
    found = [
        shop_mail("171-0000000-0000001", today - timedelta(days=6), "a", 8),
        shop_mail("171-0000000-0000002", today - timedelta(days=5), "b", 7),
    ]
    inbox.return_value = {"INBOX": Scan(found, {"validity": 1, "uid": 2})}
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX, keep_unconfirmed=False)
    (parcel,) = entry.runtime_data.parcels.values()
    assert parcel.order.endswith("2")
    assert len(events) == 1
    parcel.expected = (today - timedelta(days=6)).isoformat()
    await act(hass, "refresh")
    assert not await parcels(hass)


async def test_a_parcel_past_its_day_stays_if_wanted(hass, engine, inbox, new_entry) -> None:
    """Until the shop says that it was delivered, or the user removes it."""
    today = dt_util.now().date()
    inbox.return_value = {"INBOX": Scan([shop_mail(ORDER, today, "a", 1)], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)  # the default
    (parcel,) = entry.runtime_data.parcels.values()
    parcel.expected = (today - timedelta(days=60)).isoformat()
    parcel.updated = parcel.mail_date = parcel.added = (dt_util.utcnow() - timedelta(days=60)).isoformat()
    await act(hass, "refresh")
    assert await parcels(hass)
    parcel.stage, parcel.delivered = "delivered", parcel.updated
    await act(hass, "refresh")
    assert not entry.runtime_data.parcels


async def test_a_hidden_parcel_is_dropped_in_the_end(hass, engine, inbox, new_entry) -> None:
    today = dt_util.now().date()
    inbox.return_value = {"INBOX": Scan([shop_mail(ORDER, today, "a", 1)], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX, show_unnumbered=False, keep_unconfirmed=True)
    (parcel,) = entry.runtime_data.parcels.values()
    parcel.expected = (today - timedelta(days=60)).isoformat()
    for days, known in ((60, 1), (91, 0)):
        parcel.updated = parcel.mail_date = parcel.added = (dt_util.utcnow() - timedelta(days=days)).isoformat()
        await act(hass, "refresh")
        assert not await parcels(hass)
        assert len(entry.runtime_data.parcels) == known


@pytest.mark.parametrize(("country", "candidates", "carrier", "shown"), [
    ("NL", ("dpd-de", "dpd-nl"), "dpd-nl", ""),
    ("JP", ("dpd-nl", "ups"), "dpd-nl", ""),  # the only DPD with such numbers
    ("JP", ("dpd-de", "dpd-nl"), None, "DPD"),
])
async def test_a_brand_with_one_company_per_country(hass, engine, inbox, new_entry, country, candidates, carrier, shown) -> None:
    hass.config.country = country
    engine.detect = AsyncMock(side_effect=lambda text: Detection(text, None, False, candidates, False, ""))
    engine.recognize = AsyncMock(return_value=(None, list(candidates)))
    engine.answer = NotFound("not_found")
    mail = open_mail(raw("Shop <info@shop.example>", "Your order has shipped", "Carrier: DPD\nTracking number: 01234567890123"))
    inbox.return_value = {"INBOX": Scan([mail], {"validity": 1, "uid": 1})}
    await new_entry(MAILBOX)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"]) == ("01234567890123", carrier)
    assert parcel["carrier_name"] == (shown or carrier)
