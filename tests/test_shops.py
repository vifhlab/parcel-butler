"""Accounts at shops: signing in, reading the pages, and combining their parcels with those of the mails.

The pages are invented, on the model of Amazon's. No request leaves the tests.
"""

import base64
from datetime import UTC, datetime, timedelta
import hashlib
import json
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.components.image import async_get_image
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import EngineError
from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.photos import MAX_BYTES, PhotoView, async_download
from custom_components.parcel_butler.shops import ShopAuthError, ShopCaptchaError, ShopError, ShopParcel
from custom_components.parcel_butler.shops.amazon import Amazon, parse_orders, parse_tracking, shipment_in, site_for
from custom_components.parcel_butler.shops.amazon_auth import AmazonAuth, SignIn
from custom_components.parcel_butler.shops.vinted_go import API, VintedGo, parcel_from, token_in
from custom_components.parcel_butler.sources import async_sign_out, shop_session

from .conftest import MAILBOX, asked_again
from .samples import UPS, raw
from .test_integration import act, parcels, press_reread

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
BASE = "https://www.amazon.fr"
ORDER, OTHER = "404-1234567-1234567", "404-7654321-7654321"
AMAZON = {"shop": "amazon", "site": "amazon.fr", "email": "test@example.org", "token": "AMZ", "signed_in": 1}
VINTED = {"shop": "vinted_go", "email": "test@example.org", "token": "R1", "signed_in": 1}
AMAZON_TOKEN = "https://api.amazon.com/auth/token"


def link(order: str, shipment: str) -> str:
    return f"/progress-tracker/package?orderId={order}&packageIndex=0&shipmentId={shipment}"


def orders_page(*orders: tuple[str, list[str]]) -> str:
    cards = "".join(
        f'<div class="order-card js-order-card"><div class="yohtmlc-order-id"><span>N° de commande</span>'
        f"<span>{order}</span></div>" + "".join(
            f'<div class="a-box delivery-box"><div class="item-box"><div class="yohtmlc-product-title"><a>Lamp {s}</a></div>'
            f'</div><a href="{link(order, s)}">Suivre</a></div>' for s in shipments
        ) + "</div>"
        for order, shipments in orders
    )
    return f'<html><section class="your-orders-content-container">{cards}</section></html>'


def tracking_page(
    order: str = ORDER, shipment: str = "SHIP1", code: str = "IN_TRANSIT", number: str = "", carrier: str = "",
    promise: str = "Arrive demain",
) -> str:
    state = {
        "orderId": order, "shipmentId": shipment, "shortStatus": code, "trackingId": number or None,
        "timezone": "Europe/Paris", "promise": {"promiseMessage": promise}, "customerId": "PRIVATE",
    }
    return (
        f'<script type="a-state" data-a-state="{{&quot;key&quot;:&quot;page-state&quot;}}">{json.dumps(state)}</script>'
        f'<div id="tracking-events-container"><div class="tracking-event-carrier-header"><h2>{carrier}</h2></div>'
        '<span class="tracking-event-date">lundi 28 décembre</span><span class="tracking-event-time">16:07</span>'
        '<span class="tracking-event-message">Colis arrivé</span><span class="tracking-event-location">LYON, FR</span></div>'
    )


@pytest.fixture(autouse=True)
def no_pause():
    with patch("custom_components.parcel_butler.shops.amazon.PAUSE", 0):
        yield


@pytest.fixture
def told():
    """What the accounts say."""
    with (
        patch.object(Amazon, "async_read", AsyncMock(return_value=[])) as read,
        patch.object(VintedGo, "async_read", read),
    ):
        yield read


def amazon_parcel(**changes) -> ShopParcel:
    return ShopParcel(**{
        "key": "SHIP1", "shop": "Amazon", "order": ORDER, "alone": True, "stage": "in_transit", "contents": "A lamp",
        "order_url": f"{BASE}/your-orders/order-details?orderID={ORDER}", "url": BASE + link(ORDER, "SHIP1"), **changes,
    })


@pytest.fixture
def new_shop(hass, engine, inbox, new_entry):
    """Adds the integration, then an account at a shop, and reads it."""
    async def add(*mails, data=AMAZON, **options):
        from types import MappingProxyType

        from homeassistant.config_entries import ConfigSubentry

        inbox.return_value = {"INBOX": Scan([open_mail(m) for m in mails], {"validity": 1, "uid": 1})}
        entry = await new_entry(MAILBOX, **options)
        hass.config_entries.async_add_subentry(entry, ConfigSubentry(
            data=MappingProxyType(data), subentry_type="shop", title="A shop", unique_id="shop",
        ))
        await hass.async_block_till_done(wait_background_tasks=True)
        return entry

    return add


async def again(hass, entry) -> None:
    """Read the accounts again, as if the time had come."""
    for account in entry.runtime_data.accounts.values():
        account.next_read = 0
    await entry.runtime_data.async_scan()
    await hass.async_block_till_done(wait_background_tasks=True)


def shipped_mail(shipment: str = "SHIP1", ident: str = "<one@test>", order: str = ORDER, when: datetime | None = None) -> bytes:
    url = f"https://www.amazon.fr/gp/r.html?U=https%3A%2F%2Fwww.amazon.fr%2Fprogress-tracker%2Fpackage%3ForderId%3D{order}%26shipmentId%3D{shipment}"
    return raw(
        "Amazon.fr <shipment-tracking@amazon.fr>", 'Expédié : "Lampe"',
        html=f'<p>Votre colis a été expédié.</p><p>N° de commande {order}</p><a href="{url}">Suivre votre colis</a>',
        ident=ident, when=when,
    )


# --- Amazon's pages ---


def test_sites() -> None:
    assert [site_for(c) for c in ("FR", "GB", "US", "BE", "AU", "IN", "JP", None)] == [
        "amazon.fr", "amazon.co.uk", "amazon.com", "amazon.com.be", "amazon.com.au", "amazon.in",
        "amazon.com", "amazon.com",
    ]
    assert shipment_in("https://x/?U=a%26shipmentId%3DTabc1%26vt") == shipment_in("/p?shipmentId=Tabc1&vt=1") == "Tabc1"


def test_orders() -> None:
    assert parse_orders(orders_page((ORDER, ["A", "B"])), BASE) == [
        (ORDER, [(BASE + link(ORDER, "A"), "Lamp A"), (BASE + link(ORDER, "B"), "Lamp B")])
    ]
    assert parse_orders(orders_page(), BASE) == []
    with pytest.raises(ShopError):
        parse_orders("<html>Something else</html>", BASE)


def test_tracking() -> None:
    parcel, code = parse_tracking(tracking_page(number="6A 123", carrier="Livré par Colissimo"), NOW)
    assert (code, parcel.stage, parcel.number, parcel.carrier_text) == ("IN_TRANSIT", "in_transit", "6A123", "Colissimo")
    assert (parcel.expected, parcel.own_delivery, parcel.done) == ("2026-12-30", False, False)
    assert parcel.ended == ""
    assert parse_tracking(tracking_page(code="DELIVERED", number="X1"), NOW)[0].ended == "2026-12-28T16:07:00+01:00"
    assert parcel.events == [
        {"time": "2026-12-28T16:07:00+01:00", "text": "Colis arrivé", "place": "LYON, FR", "stage": None}
    ]
    assert "PRIVATE" not in repr(parcel)
    with pytest.raises(ShopError):
        parse_tracking("<html></html>", NOW)


def test_any_language() -> None:
    page = tracking_page(number="X1", promise="Yarın teslim edilecek").replace("lundi 28 décembre", "28 Aralık Pazartesi")
    parcel, _ = parse_tracking(page, NOW)
    assert (parcel.stage, parcel.number, parcel.expected) == ("in_transit", "X1", None)
    assert (parcel.events[0]["time"], parcel.events[0]["text"]) == (None, "Colis arrivé")
    for promise, day in (
        ("Dostawa jutro", "poniedziałek, 28 grudnia"), ("Wednesday, December 30", "Monday, December 28"),
        ("Zustellung: Mittwoch, 30. Dezember", "Montag, 28. Dezember"), ("Llega mañana", "lunes, 28 de diciembre"),
        ("Arriva domani", "lunedì 28 dicembre"),
    ):
        parcel, _ = parse_tracking(tracking_page(number="X1", promise=promise).replace("lundi 28 décembre", day), NOW)
        assert (parcel.expected, parcel.events[0]["time"]) == ("2026-12-30", "2026-12-28T16:07:00+01:00"), promise


@pytest.mark.parametrize(
    ("code", "number", "stage", "done"),
    [
        ("ORDER_PLACED", "", "ordered", False), ("SHIPPED", "", "shipped", False), ("DELIVERED", "X1", "delivered", True),
        ("PICKED_UP", "X1", "delivered", True), ("NEVER_SEEN", "", None, False), ("NEVER_SEEN", "X1", "shipped", False),
    ],
)
def test_states(code: str, number: str, stage: str | None, done: bool) -> None:
    parcel, _ = parse_tracking(tracking_page(code=code, number=number), NOW)
    assert (parcel.stage, parcel.done) == (stage, done)


def cookies(aioclient_mock) -> None:
    aioclient_mock.post(AMAZON_TOKEN, json={"response": {"tokens": {"cookies": {".amazon.fr": [{"Name": "at", "Value": "c"}]}}}})


async def read(hass, client, done=()):
    from custom_components.parcel_butler.sources import shop_session

    async with shop_session(hass) as session:
        return await client.async_read(session, set(done), NOW)


async def test_reading_amazon(hass, aioclient_mock) -> None:
    cookies(aioclient_mock)
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", text=orders_page((ORDER, ["SHIP1"]), (OTHER, ["OLD"])))
    aioclient_mock.get(BASE + link(ORDER, "SHIP1"), text=tracking_page(code="NEW_CODE", number="X1"))
    client = Amazon(AMAZON)
    (parcel,) = await read(hass, client, ["OLD"])
    assert (parcel.key, parcel.order, parcel.alone, parcel.contents) == ("SHIP1", ORDER, True, "Lamp SHIP1")
    assert client.unknown == {"NEW_CODE"}


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"text": '<form action="/errors/validateCaptcha">'}, ShopCaptchaError),
        ({"status": 302, "headers": {"Location": "/ap/signin?x"}}, ShopAuthError),
        ({"status": 302, "headers": {"Location": "https://evil.example/"}}, ShopError),
        ({"status": 503}, ShopError),
        ({"exc": aiohttp.ClientError()}, ShopError),
        ({"text": "changed"}, ShopError),
    ],
)
async def test_amazon_refuses(hass, aioclient_mock, answer, error) -> None:
    cookies(aioclient_mock)
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", **answer)
    with pytest.raises(error) as caught:
        await read(hass, Amazon(AMAZON))
    assert isinstance(caught.value, error)
    assert error is not ShopError or not isinstance(caught.value, (ShopAuthError, ShopCaptchaError))
    assert not any("evil" in str(call[1]) for call in aioclient_mock.mock_calls)


async def test_amazon_token_refused(hass, aioclient_mock) -> None:
    aioclient_mock.post(AMAZON_TOKEN, status=400, json={})
    with pytest.raises(ShopAuthError):
        await read(hass, Amazon(AMAZON))


# --- Vinted Go ---


def shipment(code: str = "V1", **changes) -> dict:
    return {"tracking_code": code, "contact_type": "recipient", "status_group": "in_progress", "resolution": None,
            "content_title": "A dress", **changes}


def test_vinted_parcels() -> None:
    assert token_in(" https://app.vintedgo.com/auth/verify?token=abc&x=1 ") == token_in("abc") == "abc"
    parcel = parcel_from(shipment())
    assert (parcel.number, parcel.carrier, parcel.stage, parcel.contents) == ("V1", "vinted-go", "registered", "A dress")
    assert parcel_from(shipment(contact_type="sender")) is None
    assert parcel_from(shipment(status_group="completed", resolution="delivered")).stage == "delivered"
    lost = parcel_from(shipment(status_group="completed"))
    assert (lost.stage, lost.done) == (None, True)


async def test_titles_at_vinted(hass, aioclient_mock) -> None:
    ended = {"status_group": "completed", "resolution": "delivered", "last_tracking_event_at": "2026-12-01T10:00:00Z"}
    aioclient_mock.post(f"{API}/sessions/refresh", json={"session_token": "S", "refresh_token": "R1"})
    aioclient_mock.get(f"{API}/shipments", json=[
        shipment("V1"), shipment("V2", content_title=" a  DRESS "), shipment("V3", content_title="A coat"),
        shipment("V4", content_title="A coat", **ended), shipment("V5", content_title="A hat", **ended),
    ])
    found = await read(hass, VintedGo(VINTED))
    assert [p.alone for p in found] == [False, False, True, False, True]
    assert [p.ended for p in found] == ["", "", "", "2026-12-01T10:00:00Z", "2026-12-01T10:00:00Z"]


async def test_reading_vinted(hass, aioclient_mock) -> None:
    aioclient_mock.post(f"{API}/sessions/refresh", json={"session_token": "S", "refresh_token": "R2"})
    aioclient_mock.get(f"{API}/shipments", json=[shipment(), shipment("V2")])
    kept = []
    assert [p.key for p in await read(hass, VintedGo(VINTED, kept.append), ["V2"])] == ["V1"]
    assert kept == ["R2"]
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/sessions/refresh", status=401)
    with pytest.raises(ShopAuthError):
        await read(hass, VintedGo(VINTED))


# --- Combined with the mails ---


async def test_the_account_completes_the_mail(hass, engine, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number=UPS, carrier_text="UPS")]
    await new_shop(shipped_mail())
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["order"], parcel["contents"]) == (UPS, "ups", ORDER, "A lamp")
    assert (parcel["stage"], parcel["needs"]) == ("in_transit", "")
    assert parcel["subject"]  # the mail is still there to be opened
    assert engine.asked[0][:2] == (UPS, "ups")


def vinted_parcel(title: str = "Pin's d'été", number: str = "1795000000000067", **changes) -> ShopParcel:
    return ShopParcel(**{"key": number, "shop": "Vinted Go", "number": number, "carrier": "vinted-go", "alone": True,
                         "stage": "registered", "contents": title, **changes})


def vinted_mail(title: str = "Pin's d'été", ident: str = "<v1@test>", **changes) -> bytes:
    return raw("Vinted <no-reply@vinted.fr>", f"Commande mise à jour pour {title}",
               f"Bonjour, Ta commande est en cours d'acheminement ! Livraison estimée au 2 janvier pour {title}.",
               ident=ident, **changes)


def vinted_go_mail(title: str = "Pin's d'été", number: str = "1795000000000067") -> bytes:
    return raw(
        "Vinted Go <no-reply@vinted.com>", f"Ton colis arrive aujourd'hui ! #{number}", ident="<v2@test>",
        html=f"<div>Numéro de suivi :</div><b>{number}</b><div>Détails de la commande</div><b>{title}<br/>3.00 €</b>",
    )


async def bring(entry, inbox, *mails) -> None:
    inbox.return_value = {"INBOX": Scan([open_mail(m) for m in mails], {"validity": 1, "uid": 9})}
    await entry.runtime_data.async_scan()


SHOW = {"show_unnumbered": True}


async def test_amazon_mails_and_account_in_any_order(hass, engine, inbox, new_shop, told) -> None:
    """An order in two parcels: each mail finds its own, though only the account knows the numbers."""
    told.return_value = [
        amazon_parcel(alone=False, number=UPS, carrier_text="UPS"),
        amazon_parcel(alone=False, key="SHIP2", number="FR123456789", own_delivery=True, url=BASE + link(ORDER, "SHIP2")),
    ]
    entry = await new_shop(shipped_mail("SHIP2", "<two@test>"), **SHOW)
    await bring(entry, inbox, shipped_mail("SHIP1", "<one@test>"))
    found = await parcels(hass)
    assert sorted(p["number"] for p in found) == [UPS, "FR123456789"]
    assert all(p["subject"] and p["order"] == ORDER for p in found)


async def test_vinted_mail_then_account(hass, engine, new_shop, told) -> None:
    told.return_value = [vinted_parcel()]
    await new_shop(vinted_mail(), data=VINTED, **SHOW)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["contents"], parcel["shop"]) == ("1795000000000067", "Pin's d'été", "Vinted")
    assert parcel["subject"]


async def test_vinted_account_then_mails(hass, engine, inbox, new_shop, told) -> None:
    told.return_value = [vinted_parcel()]
    entry = await new_shop(data=VINTED, **SHOW)
    await bring(entry, inbox, vinted_mail("PIN'S  d'été"), vinted_go_mail())
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["stage"]) == ("1795000000000067", "out_for_delivery")
    assert parcel["subject"]


async def test_vinted_mails_without_an_account(hass, engine, inbox, new_shop, told) -> None:
    await new_shop(vinted_mail(), vinted_go_mail(), data=VINTED, **SHOW)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["contents"]) == ("1795000000000067", "Pin's d'été")
    assert engine.asked[0][:2] == ("1795000000000067", "vinted-go")


async def test_vinted_titles_that_are_not_certain(hass, engine, new_shop, told) -> None:
    """Another title, or two parcels with this one: nothing is combined."""
    told.return_value = [
        vinted_parcel("Pin's"), vinted_parcel(number="1795000000000011", alone=False),
        vinted_parcel(number="1795000000000022", alone=False),
    ]
    await new_shop(vinted_mail(), data=VINTED, **SHOW)
    assert sorted(p["number"] for p in await parcels(hass)) == [
        "", "1795000000000011", "1795000000000022", "1795000000000067",
    ]


async def test_an_earlier_purchase_with_the_same_title(hass, engine, new_shop, told) -> None:
    told.return_value = [vinted_parcel(stage="delivered", done=True, ended="2020-01-01T10:00:00Z")]
    await new_shop(vinted_mail(), data=VINTED, **SHOW)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["stage"]) == ("", "shipped")


async def test_vinted_finished_is_not_brought_back(hass, engine, inbox, new_shop, told) -> None:
    from homeassistant.util import dt as dt_util

    told.return_value = [vinted_parcel(stage="delivered", done=True, ended=dt_util.utcnow().isoformat())]
    entry = await new_shop(data=VINTED, **SHOW)
    old = vinted_mail(when=dt_util.utcnow() - timedelta(days=2))
    await bring(entry, inbox, old)
    assert await parcels(hass) == []


async def test_the_mail_comes_after_the_account(hass, engine, inbox, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number=UPS)]
    entry = await new_shop()
    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail())], {"validity": 1, "uid": 2})}
    await entry.runtime_data.async_scan()
    (parcel,) = await parcels(hass)
    assert parcel["number"] == UPS
    assert parcel["subject"]


async def test_delivered_by_amazon_itself(hass, engine, new_shop, told) -> None:
    told.return_value = [amazon_parcel(
        number="FR3012345678", own_delivery=True, carrier_text="Amazon", status="Colis arrivé", expected="2099-01-01",
        events=[{"time": None, "text": "Colis arrivé", "place": "LYON", "stage": None}],
    )]
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_shop(shipped_mail(), show_unnumbered=False)
    (parcel,) = await parcels(hass)
    assert (parcel["carrier_name"], parcel["status"], parcel["place"], parcel["error"]) == ("Amazon", "Colis arrivé", "LYON", "")
    assert parcel["expected"] == "2099-01-01"
    assert engine.asked == []  # no carrier knows this number
    assert [e.data["type"] for e in events] == ["added"]
    told.return_value = [amazon_parcel(number="FR3012345678", own_delivery=True, stage="delivered", done=True)]
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert parcel["stage"] == "delivered"
    assert events[-1].data["type"] == "delivered"
    await again(hass, entry)
    assert told.call_args.args[1] == {"SHIP1"}  # not asked again


async def test_each_parcel_of_an_order_gets_its_own_number(hass, new_shop, told) -> None:
    told.return_value = [
        amazon_parcel(key="SHIP2", number="FR2", own_delivery=True, alone=False),
        amazon_parcel(key="SHIP1", number="FR1", own_delivery=True, alone=False),
    ]
    await new_shop(shipped_mail("SHIP2"))
    found = {p["number"]: bool(p["subject"]) for p in await parcels(hass)}
    assert found == {"FR1": False, "FR2": True}


async def test_in_doubt_nothing_is_combined(hass, new_shop, told) -> None:
    # Another parcel of the same order, and nothing says that it is the one of the mail.
    told.return_value = [amazon_parcel(key="", url="", number="FR1", own_delivery=True, alone=False)]
    await new_shop(shipped_mail())
    assert sorted(p["number"] for p in await parcels(hass)) == ["", "FR1"]


async def test_a_delivered_parcel_does_not_come_back_with_its_mail(hass, inbox, new_shop, told) -> None:
    """The account says once that a parcel was delivered. Its mail, read again, only says that it was sent."""
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True)]
    entry = await new_shop(show_unnumbered=True, keep_unconfirmed=True)
    manager = entry.runtime_data

    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail())], {"validity": 1, "uid": 2})}
    await press_reread(hass)
    assert await parcels(hass) == []

    # Another shipment of the same order is still on its way.
    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail(shipment="SHIP2"))], {"validity": 1, "uid": 3})}
    await press_reread(hass)
    (parcel,) = await parcels(hass)
    assert parcel["needs"] == "number"

    # Listed by an earlier version: it goes away by itself.
    manager._shop_done[next(iter(manager.accounts))].append("SHIP2")
    manager._clean()
    assert await parcels(hass) == []


def ago(days: int) -> str:
    return (dt_util.utcnow() - timedelta(days=days)).isoformat()


def old_mail(days: int, **changes) -> bytes:
    return shipped_mail(when=dt_util.utcnow() - timedelta(days=days), **changes)


@pytest.mark.parametrize(("ended", "left", "said"), [
    (ago(8), [], ["number_missing"]),
    (ago(2), ["delivered"], ["number_missing", "delivered"]),
    ("", ["delivered"], ["number_missing", "delivered"]),  # Amazon gives no day
    (ago(12), ["delivered"], ["number_missing", "delivered"]),  # before its mail: that day is wrong
])
async def test_delivered_long_before_the_account_was_added(hass, engine, inbox, new_shop, told, ended, left, said) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True, ended=ended)]
    engine.answer = EngineError("timeout")
    entry = await new_shop(old_mail(9))
    assert [p["stage"] for p in await parcels(hass)] == left
    assert [e.data["type"] for e in events] == said
    # The same mail, or another one without the link of the parcel, does not bring it back.
    if not left:
        await bring(entry, inbox, old_mail(9), old_mail(9, shipment="", ident="<two@test>"))
        assert await parcels(hass) == []


@pytest.mark.parametrize("stage", ["delivered", "in_transit"])
@pytest.mark.parametrize(("days", "left"), [(8, []), (2, ["delivered"])])
async def test_the_day_comes_from_the_carrier(hass, engine, new_shop, told, stage, days, left) -> None:
    """Amazon gives the number, with no day or not knowing yet that the carrier delivered it."""
    events = async_capture_events(hass, "parcel_butler_event")
    engine.answer = {"carrier": "ups", "result": {"current_stage": "delivered", "last_update": ago(days)}}
    told.return_value = [amazon_parcel(number=UPS, carrier_text="UPS", stage=stage, done=stage == "delivered")]
    await new_shop(old_mail(9))
    assert engine.asked[0][:2] == (UPS, "ups")
    assert [p["stage"] for p in await parcels(hass)] == left
    said = [e.data["type"] for e in events]
    assert ("delivered" in said) == bool(left)


async def test_a_numbered_parcel_does_not_vanish_without_a_word(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    entry = await new_shop()
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True, stage="delivered", done=True, ended=ago(20))]
    await again(hass, entry)
    assert [p["stage"] for p in await parcels(hass)] == ["delivered"]


@pytest.mark.parametrize(("alone", "days", "shown"), [(True, 1, 0), (False, 1, 1), (True, -1, 1)])
async def test_the_mail_of_a_finished_order_without_a_link(hass, inbox, new_shop, told, alone, days, shown) -> None:
    """Only when the order has one parcel, and not for a mail sent after that reading."""
    told.return_value = [amazon_parcel(number=UPS, stage="delivered", done=True, alone=alone)]
    entry = await new_shop()
    if days < 0:
        entry.runtime_data._ignored = {
            f"order:{key.split(':')[1]}:{ago(3)}" if key.startswith("order:") else key: None for key in entry.runtime_data._ignored
        }
    await bring(entry, inbox, old_mail(1, shipment=""))
    assert len(await parcels(hass)) == shown


async def test_a_mail_about_another_parcel_of_the_order(hass, inbox, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    entry = await new_shop()
    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail("SHIP2"))], {"validity": 1, "uid": 2})}
    await entry.runtime_data.async_scan()
    assert sorted((p["number"], bool(p["subject"])) for p in await parcels(hass)) == [("", True), ("FR1", False)]


@pytest.mark.parametrize("stage", [None, "delivered"])
async def test_not_shipped_or_long_delivered(hass, new_shop, told, stage) -> None:
    told.return_value = [amazon_parcel(stage=stage, number="FR1" if stage else "", done=bool(stage))]
    await new_shop()
    assert await parcels(hass) == []


async def test_shipped_without_a_number_yet(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(stage="shipped")]
    entry = await new_shop()
    (parcel,) = await parcels(hass)
    assert (parcel["needs"], parcel["contents"]) == ("number", "A lamp")
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["needs"]) == ("FR1", "")


async def test_removed_by_the_user(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    entry = await new_shop(shipped_mail())
    await act(hass, "remove_parcel", parcel="FR1")
    await again(hass, entry)
    assert await parcels(hass) == []


async def test_removed_by_the_user_then_named_by_a_mail(hass, inbox, new_shop, told) -> None:
    """The account knows that the parcel of this mail is the one removed: reading the mail again must not bring it back."""
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    entry = await new_shop()
    manager = entry.runtime_data
    await act(hass, "remove_parcel", parcel="FR1")
    manager._ignored = {"FR1": None}  # as an earlier version left it
    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail())], {"validity": 1, "uid": 2})}
    await again(hass, entry)
    assert await parcels(hass) == []
    told.return_value = []
    await press_reread(hass)
    assert await parcels(hass) == []


async def test_one_odd_parcel_does_not_hide_the_others(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR1", own_delivery=True)]
    entry = await new_shop()
    told.return_value = [
        amazon_parcel(key=f"SHIP{n}", order=f"{n}{ORDER[1:]}", number=f"FR{n}", own_delivery=True) for n in (1, 2, 3)
    ]
    manager = entry.runtime_data
    real = manager._async_apply_shop

    async def apply(parcel, *args):
        if parcel.number == "FR2":
            raise RuntimeError("odd")
        await real(parcel, *args)

    with patch.object(manager, "_async_apply_shop", apply):
        await again(hass, entry)
    assert {p["number"] for p in await parcels(hass)} == {"FR1", "FR3"}
    (key, account), = manager.accounts.items()
    assert account.error == "" and manager.health[key].failures == 1, "told if it lasts"


async def test_the_user_names_the_carrier(hass, engine, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR1", carrier_text="Unheard of")]
    entry = await new_shop()
    assert engine.asked == []
    await act(hass, "update_parcel", parcel="FR1", carrier="ups")
    assert engine.asked[-1][:2] == ("FR1", "ups")
    await again(hass, entry)
    assert (await parcels(hass))[0]["carrier"] == "ups"


async def test_the_carrier_is_named_by_the_shop(hass, engine, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="AMBIGUOUS1", carrier_text="Colissimo")]
    await new_shop()
    assert engine.asked[0][:2] == ("AMBIGUOUS1", "la-poste")


# --- When the shop refuses, and how often it is read ---


@pytest.mark.parametrize(("error", "word"), [(ShopAuthError("x"), "auth"), (ShopCaptchaError("x"), "captcha")])
async def test_a_refusal_is_told_and_not_insisted_upon(hass, engine, new_shop, told, error, word) -> None:
    told.side_effect = error
    entry = await new_shop(shipped_mail())
    (key,) = entry.runtime_data.accounts
    captcha = ir.async_get(hass).async_get_issue("parcel_butler", f"shop_captcha_{key}")
    assert (bool(captcha), asked_again(entry)) == ((True, []) if word == "captcha" else (False, ["Amazon (amazon.fr)"]))
    assert len(await parcels(hass)) == 1  # the mails are read all the same
    calls = told.call_count
    await entry.runtime_data.async_refresh()
    assert told.call_count == calls
    if word == "captcha":
        told.side_effect = None
        await again(hass, entry)
        assert not ir.async_get(hass).async_get_issue("parcel_butler", f"shop_{word}_{key}")


async def test_not_read_at_every_scan(hass, new_shop, told) -> None:
    entry = await new_shop()
    calls = told.call_count
    await entry.runtime_data.async_scan()
    await entry.runtime_data.async_refresh()
    assert told.call_count == calls
    (account,) = entry.runtime_data.accounts.values()
    account.last_try -= 6 * 60
    await entry.runtime_data.async_scan()
    assert told.call_count == calls
    await entry.runtime_data.async_refresh()
    assert told.call_count == calls + 1


async def press_read_account(hass) -> None:
    (button,) = (s.entity_id for s in hass.states.async_all("button") if s.entity_id.endswith("read_the_account_now"))
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_the_button_reads_this_account_alone(hass, inbox, new_shop, told) -> None:
    entry = await new_shop()
    (account,) = entry.runtime_data.accounts.values()
    calls, mails = told.call_count, inbox.call_count
    with pytest.raises(HomeAssistantError) as err:  # it was just read
        await press_read_account(hass)
    assert (err.value.translation_key, err.value.translation_placeholders["minutes"]) == ("account_too_soon", "5")
    assert told.call_count == calls
    account.last_try -= 6 * 60
    told.return_value = [amazon_parcel()]
    await press_read_account(hass)
    assert (told.call_count, inbox.call_count) == (calls + 1, mails)
    assert len(await parcels(hass)) == 1


@pytest.mark.parametrize(("error", "key", "then"), [
    (ShopAuthError("x"), "account_auth", "account_auth"),
    (ShopCaptchaError("x"), "account_captcha", "account_captcha"),
    (ShopError("x"), "account_unreachable", "account_too_soon"),
    (EngineError("x"), "engine_unreachable", "account_too_soon"),
])
async def test_the_button_says_why_and_does_not_insist(hass, new_shop, told, error, key, then) -> None:
    entry = await new_shop()
    (account,) = entry.runtime_data.accounts.values()
    account.last_try -= 6 * 60
    if isinstance(error, EngineError):
        told.return_value = [amazon_parcel()]
        broken = patch.object(entry.runtime_data, "_async_apply_shop", AsyncMock(side_effect=error))
    else:
        broken = patch.object(told, "side_effect", error)
    with broken:
        for expected in (key, then):
            with pytest.raises(HomeAssistantError) as err:
                await press_read_account(hass)
            assert err.value.translation_key == expected
            calls = told.call_count
        await entry.runtime_data.async_refresh()
        assert told.call_count == calls


async def test_diagnostics_hold_nothing_personal(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(number="FR3012345678", own_delivery=True)]
    text = json.dumps(await async_get_config_entry_diagnostics(hass, await new_shop()))
    assert '"shop": "amazon"' in text
    for private in ("FR3012345678", ORDER, "SHIP1", "A lamp", "example.org", "AMZ"):
        assert private not in text


async def test_removing_the_account_signs_out(hass, new_shop, told) -> None:
    entry = await new_shop()
    (key,) = entry.runtime_data.accounts
    with patch.object(Amazon, "async_sign_out", side_effect=ShopError("no")) as out:
        hass.config_entries.async_remove_subentry(entry, key)
        await hass.async_block_till_done(wait_background_tasks=True)
    out.assert_awaited_once()
    with patch.object(VintedGo, "async_sign_out") as out:
        await async_sign_out(hass, VINTED)
    out.assert_awaited_once()


async def test_a_renewed_token_is_saved_without_a_reload(hass, new_shop, told) -> None:
    entry = await new_shop(data=VINTED)
    manager = entry.runtime_data
    (account,) = manager.accounts.values()
    account.client._keep("R2")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data is manager
    assert [s.data["token"] for s in entry.subentries.values() if s.subentry_type == "shop"] == ["R2"]


# --- Adding an account ---


async def begin(hass, entry, shop: str):
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "shop"), context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": shop})


async def test_adding_amazon(hass, engine, new_entry, told) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    ended = "https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=CODE&x=1"
    with patch.object(AmazonAuth, "async_register") as register:
        result = await begin(hass, entry, "amazon")
        result = await configure(result["flow_id"], {"site": "amazon.fr", "email": "Test@example.org"})
        url = result["description_placeholders"]["url"]
        assert url.startswith("https://www.amazon.com/ap/signin?") and "language=fr-FR" in url
        for link in ("https://www.amazon.fr/", "nothing", "https://[", url):
            result = await configure(result["flow_id"], {"link": link})
            assert result["errors"] == {"link": "amazon_link"}
        register.side_effect = ShopError()
        result = await configure(result["flow_id"], {"link": ended})
        assert (result["errors"], result["description_placeholders"]["url"]) == ({"base": "shop_unreachable"}, url)
        register.side_effect = ShopAuthError("Too late")
        result = await configure(result["flow_id"], {"link": ended})
        assert (result["errors"], result["description_placeholders"]["said"]) == ({"base": "amazon_auth"}, "Too late")
        assert (again := result["description_placeholders"]["url"]) != url  # a code is only good once
        register.side_effect, register.return_value = None, "TOKEN"
        result = await configure(result["flow_id"], {"link": f" {ended} "})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert (register.call_args.args[0].url, register.call_args.args[1]) == (again, "CODE")
        await hass.async_block_till_done(wait_background_tasks=True)
        (sub,) = entry.subentries.values()
        assert "CODE" not in str(sub.data)
        assert (sub.data["token"], sub.data["site"], sub.data["email"]) == ("TOKEN", "amazon.fr", "test@example.org")


async def test_adding_vinted_go(hass, engine, new_entry, told, aioclient_mock) -> None:
    entry = await new_entry()
    result = await begin(hass, entry, "vinted_go")
    aioclient_mock.post(f"{API}/registrations", status=500)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"email": "test@example.org"})
    assert result["errors"] == {"base": "shop_unreachable"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/registrations", json={})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"email": "test@example.org"})
    assert result["step_id"] == "vinted_go_link"
    aioclient_mock.post(f"{API}/registrations/confirm", status=422)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"link": "nope"})
    assert result["errors"] == {"link": "vinted_go_link"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/registrations/confirm", json={"session_token": "S", "refresh_token": "R1"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"link": "https://app.vintedgo.com/auth/verify?token=abc"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert aioclient_mock.mock_calls[-1][2] == {"token": "abc"}
    await hass.async_block_till_done(wait_background_tasks=True)
    (sub,) = entry.subentries.values()
    assert sub.data["token"] == "R1"


# --- The sign-in at Amazon ---


async def test_the_code_of_a_sign_in_gives_an_access(hass, aioclient_mock) -> None:
    from custom_components.parcel_butler.sources import shop_session

    sign_in = SignIn("de-DE")
    asked = parse_qs(urlsplit(sign_in.url).query)
    assert asked["openid.oa2.client_id"] == [f"device:{sign_in.client_id}"]
    proof = base64.urlsafe_b64encode(hashlib.sha256(sign_in.verifier.encode()).digest()).rstrip(b"=").decode()
    assert asked["openid.oa2.code_challenge"] == [proof]
    register = "https://api.amazon.com/auth/register"
    aioclient_mock.post(register, json={"response": {"success": {"tokens": {"bearer": {"refresh_token": "TOKEN"}}}}})
    async with shop_session(hass) as session:
        assert await AmazonAuth(session).async_register(sign_in, "CODE") == "TOKEN"
        body = aioclient_mock.mock_calls[0][2]
        assert (body["auth_data"]["authorization_code"], body["auth_data"]["code_verifier"]) == ("CODE", sign_in.verifier)
        assert body["registration_data"]["device_name"].endswith("Parcel Butler")
        for answer in ({"status": 400, "json": {"response": {"error": {"code": "InvalidValue"}}}}, {"json": {}}):
            aioclient_mock.clear_requests()
            aioclient_mock.post(register, **answer)
            with pytest.raises(ShopAuthError):
                await AmazonAuth(session).async_register(sign_in, "CODE")


# --- The driver that is near, and the photo of the delivery ---

PHOTO = b"\xff\xd8\xff" + b"photo"
PHOTO_URL = "https://photos.example/1.jpg?a=1&b=2"


def with_state(page: str, **state) -> str:
    return page.replace('"customerId": "PRIVATE"', json.dumps(state)[1:-1])


@pytest.mark.parametrize(("said", "stops"), [
    ("3 stops away", 3), ("1 stop away", 1), ("You’re the next stop", 0), ("Noch weit", None), (None, None),
    ("5 livraisons avant la vôtre.", 5), ("2 Stopps entfernt", 2), ("Du bist der nächste Halt", 0),
])
def test_stops_left(said, stops) -> None:
    page = with_state(tracking_page(code="OUT_FOR_DELIVERY"), mapTracking={"calloutMessage": said, "address": "PRIVATE"})
    assert parse_tracking(page, NOW)[0].stops == stops
    page = with_state(tracking_page(code="IN_TRANSIT"), mapTracking={"calloutMessage": said})
    assert parse_tracking(page, NOW)[0].stops is None


def test_photo_of_the_delivery() -> None:
    box = (
        '<div class="a-popover-preload" id="a-popover-pt-delivery-card-pod-popup-content"><img src="data:image/gif;base64,R0" '
        f'data-src="{PHOTO_URL.replace("&", "&amp;")}"/></div>'
    )
    parcel, _ = parse_tracking(tracking_page(code="DELIVERED", carrier="Livré par Amazon") + box, NOW)
    assert (parcel.photo, parcel.done) == (PHOTO_URL, True)
    assert parse_tracking(tracking_page(code="DELIVERED") + '<img src="https://photos.example/advert.jpg">', NOW)[0].photo == ""


def test_the_photo_may_come_later() -> None:
    page = tracking_page(code="DELIVERED", carrier="Livré par Amazon")
    ended = datetime.fromisoformat(parse_tracking(page, NOW)[0].ended)
    assert not parse_tracking(page, ended + timedelta(hours=1))[0].done
    assert parse_tracking(page, ended + timedelta(hours=3))[0].done
    assert parse_tracking(tracking_page(code="DELIVERED", carrier="Livré par UPS"), ended + timedelta(hours=1))[0].done


async def test_stops_then_photo(hass, engine, told, aioclient_mock, new_shop) -> None:
    aioclient_mock.get(PHOTO_URL, content=PHOTO)
    fired = async_capture_events(hass, "parcel_butler_event")
    told.return_value = [amazon_parcel(stage="out_for_delivery", stops=4, own_delivery=True, url=BASE + link(ORDER, "SHIP1"))]
    entry = await new_shop()
    manager = entry.runtime_data
    (parcel,) = manager.parcels.values()
    assert manager.summary(parcel)["stops"] == 4
    stops = hass.states.get("sensor.parcel_butler_stops_before_delivery")
    assert (stops.state, len(stops.attributes["names"])) == ("4", 1)
    # No photo yet: the icon shows, and not the address of a picture that does not exist.
    state = hass.states.get("image.parcel_butler_photo_of_the_last_delivery")
    assert state.state == "unknown" and "entity_picture" not in state.attributes
    (account,) = manager.accounts.values()
    with patch.object(Amazon, "async_follow", AsyncMock(return_value=[
        amazon_parcel(stage="out_for_delivery", stops=2, own_delivery=True, url=BASE + link(ORDER, "SHIP1")),
    ])) as follow:
        await manager._async_near()
        follow.assert_not_called()  # just read
        account.last_try -= 900
        await manager._async_near()
        assert manager.summary(parcel)["stops"] == 2 and list(follow.call_args[0][1]) == ["SHIP1"]
    account.last_try = account.next_read = None
    told.return_value = [amazon_parcel(stage="delivered", done=True, own_delivery=True, photo=PHOTO_URL)]
    await manager.async_scan()
    await hass.async_block_till_done()
    assert fired[-1].data["type"] == "delivered" and fired[-1].data["photo"] and fired[-1].data["stops"] is None
    assert await manager.async_photo(parcel) == PHOTO
    state = hass.states.get("image.parcel_butler_photo_of_the_last_delivery")
    assert state and state.state != "unknown" and state.attributes["entity_picture"]
    picture = await async_get_image(hass, state.entity_id)
    assert (picture.content, picture.content_type) == (PHOTO, "image/jpeg")
    answer = await PhotoView(hass).get(Mock(), parcel.id)
    assert (answer.status, answer.body, answer.content_type) == (200, PHOTO, "image/jpeg")
    assert answer.headers["Cache-Control"] == "private, no-store"
    assert (await PhotoView(hass).get(Mock(), "another")).status == 404
    await manager._async_track_tick(NOW)
    assert await manager.async_photo(parcel) == PHOTO
    manager._forget(parcel)
    await manager._async_track_tick(NOW)
    assert await manager.photos.async_read(parcel.id) is None


async def test_only_the_near_parcels_are_read(hass, aioclient_mock) -> None:
    cookies(aioclient_mock)
    aioclient_mock.get(BASE + link(ORDER, "SHIP1"), text=with_state(
        tracking_page(code="OUT_FOR_DELIVERY"), mapTracking={"calloutMessage": "3 stops away"}))
    near = {"SHIP1": (BASE + link(ORDER, "SHIP1"), ORDER), "SHIP2": ("https://evil.example/progress-tracker/package", OTHER)}
    async with shop_session(hass) as session:
        (parcel,) = await Amazon(AMAZON).async_follow(session, near, NOW)
    assert (parcel.key, parcel.order, parcel.stops, parcel.url) == ("SHIP1", ORDER, 3, BASE + link(ORDER, "SHIP1"))
    assert not any("evil" in str(call[1]) or "your-orders" in str(call[1]) for call in aioclient_mock.mock_calls)


async def test_sign_out_of_amazon(hass, aioclient_mock, new_shop, told) -> None:
    """Removing the integration removes our device from the account."""
    entry = await new_shop()
    aioclient_mock.post(AMAZON_TOKEN, json={"access_token": "SHORT"})
    aioclient_mock.post("https://api.amazon.com/auth/deregister", json={})
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    *_, (method, url, data, headers) = aioclient_mock.mock_calls
    assert (method.upper(), url.path) == ("POST", "/auth/deregister")
    assert data == {"deregister_all_existing_accounts": False}
    assert headers["Authorization"] == "Bearer SHORT"


@pytest.mark.parametrize(("token", "status"), [({}, 200), ({"access_token": "SHORT"}, 400)])
async def test_amazon_refuses_the_sign_out(hass, aioclient_mock, caplog, token, status) -> None:
    aioclient_mock.post(AMAZON_TOKEN, json=token)
    aioclient_mock.post("https://api.amazon.com/auth/deregister", status=status, json={"error": "no"})
    await async_sign_out(hass, AMAZON)
    assert "Could not sign out of amazon" in caplog.text


async def test_photo_out_of_reach(hass, aioclient_mock, caplog) -> None:
    aioclient_mock.get(PHOTO_URL, exc=TimeoutError())
    async with shop_session(hass) as session:
        assert await async_download(session, PHOTO_URL) is None
    assert PHOTO_URL not in caplog.text


async def test_photo_refused(hass, aioclient_mock) -> None:
    async with shop_session(hass) as session:
        aioclient_mock.get(PHOTO_URL, content=b"<html>")
        assert await async_download(session, PHOTO_URL) is None
        aioclient_mock.clear_requests()
        aioclient_mock.get(PHOTO_URL, status=403)
        assert await async_download(session, PHOTO_URL) is None
        aioclient_mock.clear_requests()
        aioclient_mock.get(PHOTO_URL, content=b"\xff\xd8\xff" + bytes(MAX_BYTES))  # without its length
        assert await async_download(session, PHOTO_URL) is None
