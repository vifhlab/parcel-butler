"""What does not go as planned: a site that does not answer, an access that is refused, an unexpected answer.

The rule is the same everywhere. An access that is refused asks the user to sign in again. Anything else is tried again
later, without bothering anyone, and never stops the rest.
"""

from datetime import UTC, datetime, timedelta
import re
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import pytest

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.parcel_butler.const import DOMAIN
from custom_components.parcel_butler.engine import Detection, Engine, EngineUnreachable, ShopLinks
from custom_components.parcel_butler.shops import (
    ShopAuthError,
    ShopCodeError,
    ShopError,
    airmee,
    dhl_account,
    inpost,
    instabox,
    postnl,
    swiss_post,
    vinted_go,
)
from custom_components.parcel_butler.shops.amazon import Amazon
from custom_components.parcel_butler.shops.amazon_auth import AmazonAuth
from custom_components.parcel_butler.shops.browser import claims_in
from custom_components.parcel_butler.sources import shop_client, shop_session

from .conftest import MAILBOX, URL
from .samples import UPS
from .test_carrier_accounts import begin, ended, token
from .test_integration import act, mails, parcels
from .test_shops import AMAZON, AMAZON_TOKEN, BASE, NOW, ORDER, OTHER, cookies, link, orders_page, tracking_page

ANY = re.compile("https://.*")
FUTURE = int((datetime.now(UTC) + timedelta(hours=1)).timestamp())
ACCESS = {"access_token": "A", "refresh_token": "NEW", "id_token": token(email="x", sub="1", exp=FUTURE)}

# For each account: what renews its access, and the first list that it reads.
ACCOUNTS = {
    "vinted_go": (f"{vinted_go.API}/sessions/refresh", {"session_token": "S", "refresh_token": "NEW"}, "GET", f"{vinted_go.API}/shipments"),
    "inpost": (inpost.SERVICE.token, ACCESS, "GET", inpost.POLAND),
    "postnl": (postnl.SERVICE.token, ACCESS, "POST", postnl.LIST),
    "swiss_post": (swiss_post.SERVICE.token, ACCESS, "GET", swiss_post.LIST),
    "airmee": (f"{airmee.API}/register/refreshToken", ACCESS, "GET", f"{airmee.API}/deliveries"),
    "instabox": (f"{instabox.AUTH}/refresh-token", {"accessToken": "A", "refreshToken": "NEW"}, "GET", f"{instabox.API}/jwt/cards/active"),
}


@pytest.fixture(params=ACCOUNTS)
def account(request):
    kept: list[str] = []
    client = shop_client({"shop": request.param, "token": "OLD", "device": "D"}, kept.append)
    return client, kept, *ACCOUNTS[request.param]


async def fails(hass, client) -> ShopError:
    async with shop_session(hass) as session:
        with pytest.raises(ShopError) as caught:
            await client.async_read(session, set(), NOW)
    return caught.value


@pytest.mark.parametrize("answer", [
    {"exc": aiohttp.ClientError("cut")}, {"exc": TimeoutError()}, {"status": 500, "text": "<html>"}, {"status": 200, "text": "<html>"},
    {"status": 200, "json": ["unexpected"]}, {"status": 200, "json": {}},
])
async def test_access_not_renewed(hass, aioclient_mock, account, answer) -> None:
    client, kept, renew, *_ = account
    aioclient_mock.post(renew, **answer)
    assert not isinstance(await fails(hass, client), ShopAuthError)
    assert not kept and client.token == "OLD"


@pytest.mark.parametrize("answer", [
    {"exc": aiohttp.ClientError("cut")}, {"exc": TimeoutError()}, {"status": 503, "text": "<html>"}, {"status": 200, "text": "<html>"},
])
async def test_list_not_read(hass, aioclient_mock, account, answer) -> None:
    client, kept, renew, access, method, url = account
    aioclient_mock.post(renew, json=access)
    aioclient_mock.request(method, url, **answer)
    assert not isinstance(await fails(hass, client), ShopAuthError)
    assert kept == ["NEW"], "the old token is no longer good: the new one is kept, even without a list"


async def test_renewed_access_refused(hass, aioclient_mock, account) -> None:
    client, _, renew, access, method, url = account
    aioclient_mock.post(renew, json=access)
    aioclient_mock.request(method, url, status=401, json={})
    assert isinstance(await fails(hass, client), ShopAuthError)
    assert sum(str(call[1]).startswith(url) for call in aioclient_mock.mock_calls) <= 3, "not asked forever"


# --- Signing in ---


@pytest.mark.parametrize(("shop", "sent"), [
    (airmee.Airmee, {"temp_token": "T", "otp_hash_code": "H", "country_code": "+46", "phone_number": "7"}),
    (instabox.Instabox, {"verificationId": "V", "country": "SE"}),
])
async def test_code_sent_or_not(hass, aioclient_mock, shop, sent) -> None:
    async with shop_session(hass) as session:
        aioclient_mock.post(ANY, status=401, json={})
        with pytest.raises(ShopCodeError):
            await shop.async_send_code(session, "SE", "+46700000000")
        with pytest.raises(ShopCodeError):
            await shop.async_sign_in(session, sent, "1234")
        aioclient_mock.clear_requests()
        aioclient_mock.post(ANY, json={})
        with pytest.raises(ShopError, match="without sending a code"):
            await shop.async_send_code(session, "SE", "+46700000000")
        with pytest.raises(ShopError, match="no lasting access"):
            await shop.async_sign_in(session, sent, "1234")


@pytest.mark.parametrize("carrier", ["swiss_post", "dhl_account"])
async def test_no_lasting_access(hass, aioclient_mock, carrier) -> None:
    kind = {"swiss_post": swiss_post.SwissPost, "dhl_account": dhl_account.DhlAccount}[carrier]
    aioclient_mock.post(ANY, json={k: v for k, v in ACCESS.items() if k != "refresh_token"})
    async with shop_session(hass) as session:
        with pytest.raises(ShopAuthError, match="no lasting access"):
            await kind.async_sign_in(session, kind.sign_in(), "CODE")


@pytest.mark.parametrize("bad", [None, "", "one", "a.b.c", "a." + "W10" + ".c"])
def test_a_token_that_says_nothing(bad) -> None:
    assert claims_in(bad) == {}


async def test_amazon_answers_badly(hass, aioclient_mock) -> None:
    async with shop_session(hass) as session:
        for answer, error in (
            ({"exc": TimeoutError()}, ShopError), ({"status": 500, "text": "<html>"}, ShopError),
            ({"json": {"response": {}}}, ShopAuthError), ({"json": {"response": {"tokens": {"cookies": {}}}}}, ShopAuthError),
        ):
            aioclient_mock.clear_requests()
            aioclient_mock.post(AMAZON_TOKEN, **answer)
            with pytest.raises(ShopError) as caught:
                await AmazonAuth(session).async_get_cookies("AMZ", "amazon.fr")
            assert type(caught.value) is error


async def shop_flow(hass, entry, step: str, **reconfigure):
    configure = hass.config_entries.subentries
    result = await configure.async_init((entry.entry_id, "shop"), context=reconfigure or {"source": "user"})
    return result if reconfigure else await configure.async_configure(result["flow_id"], {"next_step_id": step})


async def test_vinted_go_out_of_reach_then_signed_in_again(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    aioclient_mock.post(f"{vinted_go.API}/registrations", exc=TimeoutError())
    result = await shop_flow(hass, entry, "vinted_go")
    result = await configure(result["flow_id"], {"email": "Test@example.org"})
    assert result["errors"] == {"base": "shop_unreachable"}
    tokens = {"session_token": "S", "refresh_token": "R1"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{vinted_go.API}/registrations", json={})
    aioclient_mock.post(f"{vinted_go.API}/registrations/confirm", status=500)
    aioclient_mock.post(f"{vinted_go.API}/sessions/refresh", json=tokens)
    aioclient_mock.get(f"{vinted_go.API}/shipments", json=[])
    aioclient_mock.delete(f"{vinted_go.API}/sessions")
    result = await configure(result["flow_id"], {"email": "Test@example.org"})
    result = await configure(result["flow_id"], {"link": "abc"})
    assert result["errors"] == {"base": "shop_unreachable"}

    async def sign_in(result):
        with patch.object(vinted_go.VintedGo, "async_sign_in", AsyncMock(return_value="R1")):
            result = await configure(result["flow_id"], {"link": "abc"})
        await hass.async_block_till_done(wait_background_tasks=True)
        return result

    assert (await sign_in(result))["type"] is FlowResultType.CREATE_ENTRY
    # The same account is not added twice, but it can be signed in again.
    result = await shop_flow(hass, entry, "vinted_go")
    assert (await configure(result["flow_id"], {"email": "test@example.org"}))["reason"] == "already_configured"
    (sub,) = entry.subentries.values()
    result = await shop_flow(hass, entry, "", source="reconfigure", subentry_id=sub.subentry_id)
    result = await configure(result["flow_id"], {"email": "test@example.org"})
    assert (await sign_in(result))["reason"] == "reconfigure_successful"
    assert len(entry.subentries) == 1


async def test_amazon_out_of_reach_when_signing_in(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    result = await shop_flow(hass, entry, "amazon")
    result = await configure(result["flow_id"], {"site": "amazon.fr", "email": "test@example.org"})
    with patch("custom_components.parcel_butler.shop_flow.code_in", return_value="CODE"):
        with patch.object(AmazonAuth, "async_register", side_effect=ShopError("cut")):
            result = await configure(result["flow_id"], {"link": "x"})
        assert result["errors"] == {"base": "shop_unreachable"}
        with patch.object(AmazonAuth, "async_register", return_value="T"), patch.object(Amazon, "async_read", return_value=[]):
            result = await configure(result["flow_id"], {"link": "x"})
            await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    result = await shop_flow(hass, entry, "amazon")
    result = await configure(result["flow_id"], {"site": "amazon.fr", "email": "test@example.org"})
    assert result["reason"] == "already_configured"


async def test_the_same_carrier_account_twice(hass, engine, new_entry, aioclient_mock) -> None:
    aioclient_mock.post(ANY, json=ACCESS)
    aioclient_mock.get(ANY, json={"inProgress": [], "completed": []})
    entry = await new_entry()
    for kind, reason in ((FlowResultType.CREATE_ENTRY, None), (FlowResultType.ABORT, "already_configured")):
        result = await begin(hass, entry, "swiss_post", {})
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"link": ended(result)})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert (result["type"], result.get("reason")) == (kind, reason)
    assert len(entry.subentries) == 1


# --- Only a part of what is read is bad ---


async def test_one_page_of_amazon_has_changed(hass, aioclient_mock) -> None:
    """The other parcels still show, and those that are no longer listed are asked one by one."""
    cookies(aioclient_mock)
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", text=orders_page((ORDER, ["BAD", "GOOD"])))
    aioclient_mock.get(BASE + link(ORDER, "BAD"), text="<html>changed</html>")
    aioclient_mock.get(BASE + link(ORDER, "GOOD"), text=tracking_page(number="X1").replace("SHIP1", "GOOD"))
    aioclient_mock.get(BASE + link(OTHER, "OLD"), text="<html>too old</html>")
    aioclient_mock.get(BASE + link(OTHER, "LATE"), text=tracking_page(number="X2").replace("SHIP1", "LATE"))
    client = Amazon(AMAZON)
    client.known = {name: (BASE + link(OTHER, name), OTHER) for name in ("OLD", "LATE", "GOOD")}
    with patch("custom_components.parcel_butler.shops.amazon.PAUSE", 0):
        async with shop_session(hass) as session:
            found = await client.async_read(session, set(), NOW)
            assert [(p.key, p.number, p.order) for p in found] == [("GOOD", "X1", ORDER), ("LATE", "X2", OTHER)]
            # Nothing at all can be read: this is said.
            client.known = {}
            with pytest.raises(ShopError):
                await client.async_read(session, {"GOOD"}, NOW)


async def test_one_account_or_mailbox_breaks(hass, engine, inbox, new_entry, caplog) -> None:
    """An error that nobody expected does not stop the others."""
    other = {**MAILBOX, "email": "other@example.org"}

    def scan(account, *_):
        if "other@example.org" not in account.usernames:
            raise RuntimeError("a bug")
        return mails("cdiscount ups")

    inbox.side_effect = scan
    entry = await new_entry(MAILBOX, other)
    assert [p["number"] for p in await parcels(hass)] == [UPS]
    assert [box.error for box in entry.runtime_data.mailboxes.values()] == ["unknown", ""]
    assert "Could not read Gmail" in caplog.text and "test@example.org" not in caplog.text


# --- The engine ---


async def test_what_the_engine_knows(hass, aioclient_mock) -> None:
    client = Engine(async_get_clientsession(hass), URL, "token")
    aioclient_mock.get(f"{URL}/health", json={"ok": False})
    with pytest.raises(EngineUnreachable):
        await client.check()
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/health", json={"ok": True})
    aioclient_mock.post(f"{URL}/v1/detect", json={"trackingNumber": UPS, "carrier": "ups", "confidence": "high"})
    await client.check()
    aioclient_mock.get(f"{URL}/v1/carriers", json={
        "ups": {"displayName": "UPS", "trackingUrlTemplate": "https://ups.example/"}, "old": {"selectable": False}, "bare": {},
    })
    assert await client.carriers() == {
        "ups": {"name": "UPS", "color": "", "url": "https://ups.example/"}, "bare": {"name": "bare", "color": "", "url": ""},
    }
    aioclient_mock.post(f"{URL}/v1/recognize", json={"choices": ["ups"]})
    assert await client.recognize("X1") == (None, ["ups"])


async def test_names_of_the_carriers_for_the_card(hass, engine, new_entry) -> None:
    entry = await new_entry()
    connection, asked = Mock(), hass.data["websocket_api"][f"{DOMAIN}/carriers"][0]
    connection.send_result = lambda ident, result: answers.append(result)
    answers: list = []
    asked(hass, connection, {"id": 1})
    assert await hass.config_entries.async_unload(entry.entry_id)
    asked(hass, connection, {"id": 2})
    assert answers == [[{"id": "la-poste", "name": "La Poste"}, {"id": "ups", "name": "UPS"}], []]
    with pytest.raises(HomeAssistantError) as caught:
        await act(hass, "refresh")
    assert caught.value.translation_key == "not_loaded"


# --- A link of a shop that gives its number later ---


@pytest.fixture
async def waiting(hass, engine, inbox, new_entry):
    """A parcel whose shop has no number yet, but has a link to ask again."""
    entry = await new_entry()
    manager = entry.runtime_data
    await act(hass, "add_parcel", number="PENDING1", name="A lamp")
    (parcel,) = manager.parcels.values()
    parcel.number, parcel.shop, parcel.order, parcel.shop_link = "", "Shop", "A-1", "https://shop.example/track"
    return manager, parcel


def linked(*numbers: str) -> ShopLinks:
    return ShopLinks(tuple(Detection(n, "ups", True, (), True, f"https://ups.example/{n}") for n in numbers), answered=True)


async def test_the_shop_gives_two_numbers(hass, engine, waiting) -> None:
    manager, parcel = waiting
    engine.linked = linked(UPS, "SECOND222")
    await manager._async_try_link(parcel)
    assert [(p.number, p.carrier, p.order) for p in manager.parcels.values()] == [(UPS, "ups", "A-1"), ("SECOND222", "ups", "A-1")]
    assert not parcel.shop_link and parcel.extra["trackingUrl"] == f"https://ups.example/{UPS}"


async def test_the_shop_gives_a_number_already_there(hass, engine, waiting) -> None:
    manager, parcel = waiting
    await act(hass, "add_parcel", number=UPS)
    engine.linked = linked(UPS)
    await manager._async_try_link(parcel)
    (left,) = manager.parcels.values()
    assert (left.number, left.order) == (UPS, "A-1")


async def test_the_shop_gives_a_removed_number(hass, engine, waiting) -> None:
    manager, parcel = waiting
    await act(hass, "add_parcel", number=UPS)
    await act(hass, "remove_parcel", parcel=next(p.id for p in manager.parcels.values() if p.number == UPS))
    engine.linked = linked(UPS)
    await manager._async_try_link(parcel)
    assert not manager.parcels, "removed by the user: it does not come back"


async def test_the_shop_never_gives_a_number(hass, engine, waiting) -> None:
    """Asked less and less often, then no more."""
    manager, parcel = waiting
    waits = []
    while parcel.shop_link and len(waits) < 20:
        before = datetime.now(UTC)
        await manager._async_try_link(parcel)
        waits.append(round((datetime.fromisoformat(parcel.next_check) - before).total_seconds() / 3600))
    assert waits == sorted(waits) and waits[0] == 12 and waits[-1] <= 48 and len(waits) < 20


async def test_a_corrected_number_that_is_already_there(hass, engine, new_entry) -> None:
    """The carrier had written too: these are not two parcels."""
    entry = await new_entry()
    await act(hass, "add_parcel", number="WRONG1", name="A lamp")
    await act(hass, "add_parcel", number=UPS)
    wrong = next(p.id for p in entry.runtime_data.parcels.values() if p.number == "WRONG1")
    await act(hass, "update_parcel", parcel=wrong, number=UPS)
    (left,) = await parcels(hass)
    assert (left["number"], left["title"]) == (UPS, "A lamp")
