"""Nothing that a source says of a parcel is lost: mails, accounts and carriers complete each other."""

from datetime import timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import Detection, NotFound
from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.shops.amazon import Amazon

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_integration import act, parcels
from .test_shops import (  # noqa: F401
    AMAZON,
    BASE,
    ORDER,
    OTHER,
    again,
    amazon_parcel,
    cookies,
    link,
    new_shop,
    no_pause,
    orders_page,
    read,
    shipped_mail,
    told,
    tracking_page,
)


def ago(**since) -> str:
    return (dt_util.utcnow() - timedelta(**since)).isoformat()


def step(text: str, **since) -> dict:
    return {"time": ago(**since), "text": text, "place": "", "stage": None}


def answers(stage: str = "in_transit", *steps: dict, **more) -> dict:
    return {"carrier": "ups", "result": {
        "current_stage": stage, "events": [{"time": s["time"], "description": s["text"], "stage": s["stage"]} for s in steps], **more,
    }}


async def mails(hass, entry, inbox, *received) -> None:
    inbox.return_value = {"INBOX": Scan([open_mail(m) for m in received], {"validity": 1, "uid": 2})}
    await entry.runtime_data.async_scan()
    await hass.async_block_till_done(wait_background_tasks=True)


async def track(hass, entry) -> None:
    for parcel in entry.runtime_data.parcels.values():
        parcel.next_check = None
    await entry.runtime_data.async_track_due()
    await hass.async_block_till_done(wait_background_tasks=True)


def texts(parcel: dict) -> list[str]:
    return [e["text"] for e in parcel["events"]]


# --- History ---


async def test_the_history_of_the_account_without_a_number(hass, engine, new_shop, told) -> None:  # noqa: F811
    told.return_value = [amazon_parcel(status="Left the warehouse", events=[step("Left the warehouse", hours=2)])]
    await new_shop(shipped_mail())
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["status"], texts(parcel)) == ("", "Left the warehouse", ["Left the warehouse"])


async def test_the_history_of_the_account_when_the_carrier_does_not_know(hass, engine, new_shop, told) -> None:  # noqa: F811
    engine.answer = NotFound("not_found")
    told.return_value = [amazon_parcel(number=UPS, status="Handed over", events=[step("Handed over", hours=2)])]
    await new_shop()
    (parcel,) = await parcels(hass)
    assert (parcel["error"], parcel["status"], texts(parcel)) == ("not_found", "Handed over", ["Handed over"])


async def test_both_histories_make_one_without_repeating(hass, engine, new_shop, told) -> None:  # noqa: F811
    engine.answer = answers("in_transit", step("At the depot", hours=5), step("Picked up", hours=20))
    told.return_value = [amazon_parcel(number=UPS, status="On the road", events=[
        step("On the road", hours=1), step("Depot, says the shop", hours=5), step("Packed", hours=30),
    ])]
    entry = await new_shop()
    (parcel,) = await parcels(hass)
    assert texts(parcel) == ["On the road", "At the depot", "Picked up", "Packed"]
    assert parcel["status"] == "On the road"
    # The carrier catches up.
    engine.answer = answers("in_transit", step("In town", minutes=5), step("At the depot", hours=5), step("Picked up", hours=20))
    await track(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["status"], texts(parcel)) == ("In town", ["In town", "At the depot", "Picked up", "Packed"])


async def test_the_shop_moves_it_before_the_carrier_has_it(hass, engine, new_shop, told) -> None:  # noqa: F811
    announced = {**step("We will get it soon, the sender prepares it", hours=1), "stage": "registered"}
    engine.answer = answers("registered", announced)
    told.return_value = [amazon_parcel(number=UPS, stage="in_transit", status="Left the shop's centre", events=[
        step("Left the shop's centre", hours=2), step("Reached the shop's centre", hours=6),
    ])]
    entry = await new_shop()
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["status"]) == ("in_transit", "Left the shop's centre")
    assert texts(parcel)[0] == announced["text"]  # the history stays complete, in its order
    engine.answer = answers("in_transit", step("At the depot", minutes=5), announced)
    await track(hass, entry)
    assert (await parcels(hass))[0]["status"] == "At the depot"


async def test_an_answer_without_steps_keeps_those_known(hass, engine, new_entry) -> None:
    engine.answer = answers("in_transit", step("Picked up", hours=2))
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    engine.answer = answers("in_transit")
    await track(hass, entry)
    assert texts((await parcels(hass))[0]) == ["Picked up"]


# --- The day ---


async def test_a_later_mail_changes_the_day(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    engine.answer = answers()
    now = dt_util.now()
    first, second = (now + timedelta(days=d) for d in (1, 3))

    def mail(day, ident, when):
        return raw("Shop <info@shop.example>", "Your order has shipped",
                   f"Order number 2212345678. Tracking number: {UPS}. Estimated delivery: {day:%Y-%m-%d}", ident=ident, when=when)

    entry = await new_shop(mail(first, "<1@test>", now - timedelta(hours=5)))
    assert (await parcels(hass))[0]["expected"] == f"{first:%Y-%m-%d}"
    await mails(hass, entry, inbox, mail(second, "<2@test>", now - timedelta(hours=1)))
    assert (await parcels(hass))[0]["expected"] == f"{second:%Y-%m-%d}"
    # One that was late to be read is older news.
    await mails(hass, entry, inbox, mail(first, "<3@test>", now - timedelta(hours=3)))
    assert (await parcels(hass))[0]["expected"] == f"{second:%Y-%m-%d}"
    # The carrier knows best.
    engine.answer = answers(expected_delivery=f"{first:%Y-%m-%d}")
    await track(hass, entry)
    await mails(hass, entry, inbox, mail(second, "<4@test>", now))
    assert (await parcels(hass))[0]["expected"] == f"{first:%Y-%m-%d}"


async def test_the_account_changes_the_day_once(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    engine.answer = answers()
    now = dt_util.now()
    days = [f"{now + timedelta(days=d):%Y-%m-%d}" for d in range(5)]
    told.return_value = [amazon_parcel(number=UPS, expected=days[1])]
    entry = await new_shop()
    told.return_value = [amazon_parcel(number=UPS, expected=days[2])]
    await again(hass, entry)
    assert (await parcels(hass))[0]["expected"] == days[2]
    # A mail says more; what the account repeats is not news.
    inbox.return_value = {"INBOX": Scan([open_mail(raw(
        "UPS <info@ups.com>", "Your parcel is on its way", f"Tracking number: {UPS}. Estimated delivery: {days[4]}",
        when=dt_util.utcnow() + timedelta(minutes=1),
    ))], {"validity": 1, "uid": 3})}
    await again(hass, entry)
    assert (await parcels(hass))[0]["expected"] == days[4]


async def test_the_day_of_the_shop_stays_when_the_carrier_takes_its_own_back(hass, engine, new_shop, told) -> None:  # noqa: F811
    shop, carrier = (f"{dt_util.now() + timedelta(days=d):%Y-%m-%d}" for d in (1, 3))
    engine.answer = answers()
    told.return_value = [amazon_parcel(number=UPS, expected=shop)]
    entry = await new_shop()
    engine.answer = answers(expected_delivery_withdrawn=True)
    await track(hass, entry)
    assert (await parcels(hass))[0]["expected"] == shop  # the carrier had said nothing
    engine.answer = answers(expected_delivery=carrier)
    await track(hass, entry)
    assert (await parcels(hass))[0]["expected"] == carrier
    engine.answer = answers(expected_delivery_withdrawn=True)
    await track(hass, entry)
    assert (await parcels(hass))[0]["expected"] is None
    await again(hass, entry)  # the shop still says the same
    assert (await parcels(hass))[0]["expected"] == shop


async def test_the_hours_written_after_the_day(hass, engine, new_entry) -> None:
    engine.answer = answers(expected_delivery="2030-01-02 08:00–13:00")
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await track(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["expected_from"], parcel["expected_until"]) == ("2030-01-02T08:00", "2030-01-02T13:00")


async def test_a_mail_that_only_gives_a_new_day(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    day = dt_util.now() + timedelta(days=4)
    update = raw(
        "Amazon.fr <shipment-tracking@amazon.fr>", "Mise à jour concernant la livraison : « Switch... »",
        f"Commandé\n\nExpédié\n\nEn cours de livraison\n\nLivré\n\nLivraison prévue {day:%Y-%m-%d}\nN° de commande\n{ORDER}", ident="<2@test>",
    )
    reading = read_mail(open_mail(update))
    assert (reading.stage, reading.order, reading.candidates) == (None, ORDER, [])
    entry = await new_shop(update)
    assert await parcels(hass) == []  # about an order that we do not know
    await mails(hass, entry, inbox, shipped_mail(when=dt_util.utcnow() - timedelta(hours=3)))
    await mails(hass, entry, inbox, update.replace(b"<2@test>", b"<3@test>"))
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["expected"]) == ("shipped", f"{day:%Y-%m-%d}")


# --- Contents, carrier, state not known ---


@pytest.mark.parametrize(("subject", "contents"), [
    ('Expédié : "Bottes en caoutchouc pour..."', "Bottes en caoutchouc pour..."),
    ("Livré : « Câble USB-C »", "Câble USB-C"),
    ("Versendet: „USB-Kabel...“ und 2 weitere Artikel", "USB-Kabel..."),
    ('Shipped: 2 "Socks..."', "Socks..."),
    ("Your Amazon.co.uk order #171-1234567-1234567", ""),
])
def test_the_contents_in_the_subject(subject: str, contents: str) -> None:
    reading = read_mail(open_mail(raw("Amazon <shipment-tracking@amazon.co.uk>", subject, f"Your package will be delivered today. Order {ORDER}")))
    assert (reading.contents, reading.article) == (contents, "")


async def test_the_account_says_more_than_the_subject(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    entry = await new_shop(shipped_mail())
    assert (await parcels(hass))[0]["contents"] == "Lampe"
    told.return_value = [amazon_parcel(stage=None, contents="A long name", expected=f"{dt_util.now() + timedelta(days=2):%Y-%m-%d}")]
    await again(hass, entry)
    (parcel,) = await parcels(hass)  # even when the state is one that we do not know
    assert (parcel["contents"], parcel["stage"], bool(parcel["expected"])) == ("A long name", "shipped", True)


async def test_the_mail_of_the_carrier_tells_which_one_it_is(hass, engine, inbox, new_entry) -> None:
    number, detect = "99900011122233", engine.detect

    async def several(text: str) -> Detection:
        return Detection(number, None, False, ("ups", "la-poste"), False, "") if text == number else await detect(text)

    engine.detect = several
    engine.answer = answers()
    entry = await new_entry(MAILBOX)
    await act(hass, "add_parcel", number=number)
    (parcel,) = await parcels(hass)
    assert (parcel["carrier"], parcel["needs"]) == (None, "carrier")
    await mails(hass, entry, inbox, raw("UPS <info@ups.com>", "Your parcel is on its way", f"Tracking number: {number}"))
    (parcel,) = await parcels(hass)
    assert (parcel["carrier"], parcel["needs"], parcel["choices"]) == ("ups", "", [])


# --- The end ---


async def test_the_day_of_the_delivery_is_the_one_of_the_account(hass, engine, new_shop, told) -> None:  # noqa: F811
    engine.answer = answers()
    told.return_value = [amazon_parcel(number=UPS)]
    entry = await new_shop()
    engine.answer = NotFound("not_found")
    ended = ago(days=2)
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True, ended=ended)]
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["delivered"]) == ("delivered", ended)


async def test_the_carrier_completes_a_delivered_parcel(hass, engine, inbox, new_shop, told) -> None:  # noqa: F811
    events = []
    hass.bus.async_listen("parcel_butler_event", lambda e: events.append(e.data["type"]))
    engine.answer = answers("in_transit", step("At the depot", hours=9))
    entry = await new_shop(raw("UPS <info@ups.com>", "Your parcel is on its way", f"Tracking number: {UPS}", ident="<1@test>"))
    # The carrier is late: the parcel stays delivered.
    await mails(hass, entry, inbox, raw("UPS <info@ups.com>", "Your parcel has been delivered", f"Tracking number: {UPS}", ident="<2@test>"))
    await track(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], texts(parcel)) == ("delivered", ["At the depot"])
    last = step("Left with a neighbour", minutes=30)
    engine.answer = answers("delivered", last, step("At the depot", hours=9), last_update=last["time"])
    await track(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["status"], parcel["delivered"]) == ("Left with a neighbour", last["time"])
    asked = len(engine.asked)
    await track(hass, entry)
    assert len(engine.asked) == asked  # nothing more to learn
    assert events.count("delivered") == 1


# --- Amazon's pages ---


async def test_every_page_of_the_orders(hass, aioclient_mock) -> None:
    cookies(aioclient_mock)
    following = '<ul class="a-pagination"><li class="a-last"><a href="/your-orders/orders?timeFilter=last30&startIndex=10">Next</a></li></ul>'
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30&startIndex=10", text=orders_page((OTHER, ["B"])))
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", text=orders_page((ORDER, ["A"])) + following)
    aioclient_mock.get(BASE + link(ORDER, "A"), text=tracking_page(ORDER, "A"))
    aioclient_mock.get(BASE + link(OTHER, "B"), text=tracking_page(OTHER, "B"))
    assert [p.key for p in await read(hass, Amazon(AMAZON))] == ["A", "B"]


async def test_a_parcel_that_left_the_list(hass, aioclient_mock) -> None:
    cookies(aioclient_mock)
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", text=orders_page())
    aioclient_mock.get(BASE + link(ORDER, "A"), text=tracking_page(ORDER, "A", code="DELIVERED"))
    aioclient_mock.get(BASE + link(OTHER, "B"), text="<html>Sorry</html>")
    client = Amazon(AMAZON)
    client.known = {
        "A": (BASE + link(ORDER, "A"), ORDER), "B": (BASE + link(OTHER, "B"), OTHER), "C": ("https://evil.example/", OTHER),
    }
    (parcel,) = await read(hass, client)
    assert (parcel.key, parcel.order, parcel.stage) == ("A", ORDER, "delivered")


async def test_the_account_is_asked_about_its_own_parcels(hass, engine, new_shop, told) -> None:  # noqa: F811
    told.return_value = [amazon_parcel()]
    entry = await new_shop(shipped_mail())
    told.return_value = []
    await again(hass, entry)
    (account,) = entry.runtime_data.accounts.values()
    assert account.client.known == {"SHIP1": (BASE + link(ORDER, "SHIP1"), ORDER)}
