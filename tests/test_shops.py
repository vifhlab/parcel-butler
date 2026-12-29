"""Accounts at shops: signing in, reading the pages, and combining their parcels with those of the mails.

The pages are invented, on the model of Amazon's. No request leaves the tests.
"""

import base64
from datetime import UTC, datetime
import hashlib
import json
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp import web
import pytest
from pytest_homeassistant.common import async_capture_events
import pytest_socket

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.manager import async_sign_out
from custom_components.parcel_butler.shops import ShopAuthError, ShopCaptchaError, ShopError, ShopPageError, ShopParcel
from custom_components.parcel_butler.shops.amazon import SITES, Amazon, parse_orders, parse_tracking, shipment_in, site_for
from custom_components.parcel_butler.shops.amazon_auth import _AMAZON_HOST, AmazonAuth
from custom_components.parcel_butler.shops.vinted_go import API, VintedGo, parcel_from, token_in
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_integration import act, parcels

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
        from custom_components.parcel_butler.mail.imap import Scan
        from custom_components.parcel_butler.mail.parse import open_mail
        from homeassistant.config_entries import ConfigSubentry
        from types import MappingProxyType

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


def shipped_mail(shipment: str = "SHIP1", ident: str = "<one@test>", order: str = ORDER) -> bytes:
    url = f"https://www.amazon.fr/gp/r.html?U=https%3A%2F%2Fwww.amazon.fr%2Fprogress-tracker%2Fpackage%3ForderId%3D{order}%26shipmentId%3D{shipment}"
    return raw(
        "Amazon.fr <shipment-tracking@amazon.fr>", 'Expédié : "Lampe"',
        html=f'<p>Votre colis a été expédié.</p><p>N° de commande {order}</p><a href="{url}">Suivre votre colis</a>',
        ident=ident,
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


def test_only_amazon_gets_the_password() -> None:
    assert all(_AMAZON_HOST.fullmatch(f"www.{site}") for site in SITES)
    assert not any(_AMAZON_HOST.fullmatch(host) for host in ("amazon.example", "myamazon.com", "www.amazon.com.evil.net"))


@pytest.mark.parametrize(
    ("code", "number", "stage", "done"),
    [
        ("ORDER_PLACED", "", None, False), ("SHIPPED", "", "shipped", False), ("DELIVERED", "X1", "delivered", True),
        ("PICKED_UP", "X1", "delivered", True), ("NEVER_SEEN", "", None, False), ("NEVER_SEEN", "X1", "shipped", False),
    ],
)
def test_states(code: str, number: str, stage: str | None, done: bool) -> None:
    parcel, _ = parse_tracking(tracking_page(code=code, number=number), NOW)
    assert (parcel.stage, parcel.done) == (stage, done)


def cookies(aioclient_mock) -> None:
    aioclient_mock.post(AMAZON_TOKEN, json={"response": {"tokens": {"cookies": {".amazon.fr": [{"Name": "at", "Value": "c"}]}}}})


async def read(hass, client, done=()):
    from custom_components.parcel_butler.manager import shop_session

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
    assert type(caught.value) is error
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


async def test_the_mail_comes_after_the_account(hass, engine, inbox, new_shop, told) -> None:
    from custom_components.parcel_butler.mail.imap import Scan
    from custom_components.parcel_butler.mail.parse import open_mail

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


async def test_a_mail_about_another_parcel_of_the_order(hass, inbox, new_shop, told) -> None:
    from custom_components.parcel_butler.mail.imap import Scan
    from custom_components.parcel_butler.mail.parse import open_mail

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
    assert ir.async_get(hass).async_get_issue("parcel_butler", f"shop_{word}_{key}")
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
    account.next_read -= 6 * 60
    await entry.runtime_data.async_scan()
    assert told.call_count == calls
    await entry.runtime_data.async_refresh()
    assert told.call_count == calls + 1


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
    answers = {"site": "amazon.fr", "email": "Test@example.org", "password": "secret", "code": "123 456"}
    with patch.object(AmazonAuth, "async_login") as login:
        result = await begin(hass, entry, "amazon")
        for error, key in (
            (ShopCaptchaError(), "shop_captcha"), (ShopAuthError("Wrong password"), "amazon_auth"),
            (ShopPageError("/ap/new"), "amazon_page"), (ShopError(), "shop_unreachable"),
        ):
            login.side_effect = error
            result = await hass.config_entries.subentries.async_configure(result["flow_id"], answers)
            assert result["errors"] == {"base": key}
        login.side_effect, login.return_value = None, "TOKEN"
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], answers)
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert login.call_args.args == ("Test@example.org", "secret", "123456")
        await hass.async_block_till_done(wait_background_tasks=True)
        (sub,) = entry.subentries.values()
        assert "secret" not in str(sub.data) and "123456" not in str(sub.data)
        assert (sub.data["token"], sub.data["site"]) == ("TOKEN", "amazon.fr")
        result = await hass.config_entries.subentries.async_configure((await begin(hass, entry, "amazon"))["flow_id"], answers)
        assert result["reason"] == "already_configured"

        # Signing in again replaces the former access, and withdraws it.
        login.return_value = "NEW"
        result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
        with patch.object(Amazon, "async_sign_out") as out:
            result = await hass.config_entries.subentries.async_configure(result["flow_id"], answers)
            await hass.async_block_till_done(wait_background_tasks=True)
        assert result["reason"] == "reconfigure_successful"
        out.assert_awaited_once()
        assert next(iter(entry.subentries.values())).data["token"] == "NEW"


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


# --- Signing in to Amazon, on a small imitation of its pages ---

EMAIL, PASSWORD, CODE = '<input type="text" name="email">', '<input type="password" name="password">', '<input name="otpCode">'
PASSKEY = (
    '<form id="unified-passkey-form" method="post" action="/ax/claim/passkey"><input type="hidden" name="x"></form>'
    '<a href="/page?selectedChallengeType=password">Password</a>'
)
METHODS = '<input type="radio" name="otpDeviceContext" value="1, SMS"><input type="radio" name="otpDeviceContext" value="2, TOTP">'
ERROR = '<div id="auth-error-message-box">{}</div>'
OTHER = '<form id="search"><input name="q"></form>'  # a form that has nothing to do with it


def form(content: str, action: str = "/ap/signin") -> str:
    return f'{OTHER}<form name="signIn" method="post" action="{action}"><input type="hidden" name="step" value="1">{content}</form>'


@pytest.fixture
async def amazon_site():
    """Shows the `pages` one after the other, then lands with a code. Keeps what it is `sent`."""
    from aiohttp.test_utils import TestServer

    site: dict = {"pages": [], "sent": []}

    async def show(request):
        if "openid.oa2.code_challenge" in request.query:
            site["challenge"] = request.query["openid.oa2.code_challenge"]
        else:
            data = dict(await request.post())
            assert request.method == "GET" or data.pop("step") == "1"
            site["sent"].append(data)
        if not site["pages"]:
            raise web.HTTPFound("/ap/maplanding?openid.oa2.authorization_code=CODE")
        return web.Response(content_type="text/html", text=f"<title>A page</title>{site['pages'].pop(0)}")

    async def register(request):
        body = await request.json()
        sent = hashlib.sha256(body["auth_data"]["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(sent).rstrip(b"=").decode() == site["challenge"]
        site["device"] = body["registration_data"]["device_name"]
        return web.json_response({"response": {"success": {"tokens": {"bearer": {"refresh_token": "TOKEN"}}}}})

    async def landing(request):
        return web.Response(status=404)

    app = web.Application()
    app.add_routes([
        web.post("/auth/register", register), web.get("/ap/maplanding", landing), web.route("*", "/{path:.*}", show),
    ])
    pytest_socket.enable_socket()
    server = TestServer(app)
    await server.start_server()
    url = str(server.make_url("")).rstrip("/")
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as session:
        site["auth"] = AmazonAuth(session, signin_url=url, api_url=url)
        yield site
    await server.close()


OLD_CODE = {"otpCode": "123456", "mfaSubmit": "Submit", "rememberDevice": "false"}


@pytest.mark.parametrize(
    ("pages", "sent"),
    [
        # One form for both, then the code.
        ([form(EMAIL + PASSWORD), form(CODE)], [{"email": "me", "password": "secret"}, OLD_CODE]),
        # No code asked.
        ([form(EMAIL + PASSWORD)], [{"email": "me", "password": "secret"}]),
        # The address alone, even next to a password field, then the former form.
        (
            [form(EMAIL + PASSWORD, "/ax/claim"), form(EMAIL + PASSWORD), form(CODE)],
            [{"email": "me"}, {"email": "me", "password": "secret"}, OLD_CODE],
        ),
        # The latest pages: one for each answer.
        (
            [form(EMAIL + PASSWORD, "/ax/claim"), form(PASSWORD, "/ax/claim/auth"), form(CODE, "/ax/claim/auth")],
            [{"email": "me"}, {"password": "secret"}, {"otpCode": "123456"}],
        ),
        # The same, with a passkey offered first, and several ways to get a code.
        (
            [form(EMAIL, "/ax/claim"), PASSKEY, form(PASSWORD, "/ax/claim/auth"), form(METHODS), form(CODE)],
            [{"email": "me"}, {}, {"password": "secret"}, {"otpDeviceContext": "2, TOTP"}, OLD_CODE],
        ),
        # An error box that is there, but not shown.
        ([form(EMAIL + PASSWORD) + f'<div class="aok-hidden">{ERROR.format("x")}</div>'], [{"email": "me", "password": "secret"}]),
    ],
)
async def test_signing_in(amazon_site, pages, sent) -> None:
    amazon_site["pages"] = pages
    assert await amazon_site["auth"].async_login("me", "secret", "123456") == "TOKEN"
    assert amazon_site["device"].endswith("Parcel Butler")
    assert amazon_site["sent"] == sent


@pytest.mark.parametrize(
    ("pages", "error", "said"),
    [
        ([form(EMAIL + PASSWORD), form(EMAIL + PASSWORD + ERROR.format("Wrong password"))], ShopAuthError, "Wrong password"),
        ([form(EMAIL + PASSWORD), form(CODE), form(CODE + ERROR.format("Wrong code"))], ShopAuthError, "Wrong code"),
        ([form(EMAIL + PASSWORD), form(EMAIL + PASSWORD)], ShopPageError, "A page"),
        ([form(EMAIL, "/ax/claim"), PASSKEY, PASSKEY], ShopPageError, "unified-passkey-form"),
        ([form(EMAIL + PASSWORD), form('<img id="auth-captcha-image">')], ShopCaptchaError, ""),
        ([form(EMAIL + PASSWORD, "https://amazon.example/ap/signin")], ShopError, "another site"),
    ],
)
async def test_sign_in_refused(amazon_site, pages, error, said) -> None:
    amazon_site["pages"] = pages
    with pytest.raises(error, match=said) as caught:
        await amazon_site["auth"].async_login("me", "secret", "123456")
    assert type(caught.value) is error
    # A refused password is never sent twice.
    assert sum("password" in data for data in amazon_site["sent"]) <= 1


async def test_an_unknown_page_is_described_without_anything_personal(amazon_site, caplog) -> None:
    page = '<form id="new-form"><b>me@example.org</b><input name="answer" value="PRIVATE"><input type="hidden" name="h"></form>'
    amazon_site["pages"] = [form(EMAIL + PASSWORD, "/ap/new?arb=PRIVATE"), page]
    with pytest.raises(ShopPageError) as caught:
        await amazon_site["auth"].async_login("me", "secret", "123456")
    assert str(caught.value) == "/ap/new | A page | new-form | answer"
    assert str(caught.value) in caplog.text
