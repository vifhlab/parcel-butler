"""Accounts at carriers: signing in in the browser, reading the parcels, and combining them with those of the mails.

The parcels are invented, on the model of what ha-inpost and ha-dhl describe. No request leaves the tests.
"""

import base64
from datetime import UTC, datetime
import hashlib
from itertools import permutations
import json
from types import MappingProxyType
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import Detection, EngineError
from custom_components.parcel_butler.manager import shop_session
from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.shops import ShopAuthError, ShopError
from custom_components.parcel_butler.shops.amazon import Amazon
from custom_components.parcel_butler.shops import dhl_account as dhl, inpost
from homeassistant.config_entries import ConfigSubentry
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir

from .conftest import MAILBOX
from .samples import raw
from .test_integration import act, parcels
from .test_shops import AMAZON, again, amazon_parcel, bring

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
NUMBER = "00340434161094000001"
LOCKER = "620000000000000000000001"
DHL = {"shop": "dhl", "account": "test@example.org", "token": "D1", "signed_in": 1}
INPOST = {"shop": "inpost", "account": "+48000000000", "market": "PL", "token": "I1", "signed_in": 1}


def token(**claims) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    return f"x.{body}.x"


ID = token(post_number="PRIVATE", email="Test@Example.org")


def sent(number: str = NUMBER, step: int = 3, **changes) -> dict:
    """A parcel in the list of DHL."""
    course = {
        "fortschritt": step, "maximalFortschritt": 5, "status": "Die Sendung ist <b>unterwegs</b> &amp; bald da.",
        "events": [
            {"datum": "2026-12-28T10:00:00+01:00", "status": "Angekündigt."},
            {"datum": "2026-12-29T09:00:00", "status": "Im Paketzentrum.", "ort": "Bonn"},
        ],
        **changes.pop("course", {}),
    }
    details = {"sendungsverlauf": course, **changes.pop("details", {})}
    about = {"sendungsname": "S &amp; T Shop", "sendungsrichtung": "ANKOMMEND", **changes.pop("about", {})}
    return {"id": number, "sendungsinfo": about, "sendungsdetails": details, **changes}


def renewed(mock, refresh: str = "D2", id_token: str = ID) -> None:
    mock.post(dhl.SERVICE.token, json={
        "access_token": "A", "id_token": id_token, "refresh_token": refresh, "expires_in": 1800,
    })


async def add(hass, inbox, new_entry, data, *mails):
    inbox.return_value = {"INBOX": Scan([open_mail(m) for m in mails], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=MappingProxyType(data), subentry_type="carrier", title="An account", unique_id="account",
    ))
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


# --- Signing in ---


def test_the_page_to_open() -> None:
    for sign_in in (dhl.DhlAccount.sign_in(), inpost.InPost.sign_in("PL", "fr")):
        asked = {k: v[0] for k, v in parse_qs(urlsplit(sign_in.url).query).items()}
        proof = base64.urlsafe_b64encode(hashlib.sha256(sign_in.verifier.encode()).digest()).rstrip(b"=").decode()
        assert (asked["code_challenge"], asked["code_challenge_method"]) == (proof, "S256")
        end = asked["redirect_uri"]
        assert sign_in.code_in(f" {end}?code=C&state={asked['state']} ") == "C"
        for wrong in ("", "https://[", end, f"{end}?code=C", f"{end}?code=C&state=other", f"https://evil.example/?code=C&state={asked['state']}"):
            assert sign_in.code_in(wrong) is None
    assert "post_number" in json.loads(parse_qs(urlsplit(dhl.DhlAccount.sign_in().url).query)["claims"][0])["id_token"]


@pytest.mark.parametrize(("market", "language", "page"), [("PL", "pl", "pl-PL"), ("IT", "it", "it-IT"), ("IT", "fr", "en")])
def test_the_language_of_inpost(market, language, page) -> None:
    asked = parse_qs(urlsplit(inpost.InPost.sign_in(market, language).url).query)
    assert (asked["lang"], asked["supported_markets"]) == ([page], [market])


async def begin(hass, entry, carrier: str, values: dict):
    flow = hass.config_entries.subentries
    result = await flow.async_init((entry.entry_id, "carrier"), context={"source": "user"})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": carrier})
    return await flow.async_configure(result["flow_id"], values)


def ended(result, code: str = "CODE") -> str:
    asked = parse_qs(urlsplit(result["description_placeholders"]["url"]).query)
    return f"{asked['redirect_uri'][0]}?code={code}&state={asked['state'][0]}"


async def test_adding_dhl(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    result = await begin(hass, entry, "dhl", {})
    url = result["description_placeholders"]["url"]
    result = await configure(result["flow_id"], {"link": "https://www.dhl.de/"})
    assert (result["errors"], result["description_placeholders"]["url"]) == ({"link": "dhl_link"}, url)
    assert result["description_placeholders"]["end"] == "dhllogin://de.deutschepost.dhl/login"
    aioclient_mock.post(dhl.SERVICE.token, status=400, json={"error": "invalid_grant"})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["errors"] == {"base": "carrier_auth"} and "invalid_grant" in result["description_placeholders"]["said"]
    assert result["description_placeholders"]["url"] != url  # a code is only good once
    aioclient_mock.clear_requests()
    aioclient_mock.post(dhl.SERVICE.token, status=503)
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["errors"] == {"base": "carrier_unreachable"}
    aioclient_mock.clear_requests()
    renewed(aioclient_mock, id_token=token(email="x"))
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["errors"] == {"base": "carrier_auth"}  # its list would be empty
    aioclient_mock.clear_requests()
    renewed(aioclient_mock)
    aioclient_mock.post(dhl.SERVICE.revoke)
    aioclient_mock.get(dhl.LIST, json={"sendungen": []})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "DHL (test@example.org)")
    body, headers = aioclient_mock.mock_calls[0][2:4]
    assert (body["code"], body["grant_type"]) == ("CODE", "authorization_code") and headers["Authorization"].startswith("Basic ")
    await hass.async_block_till_done(wait_background_tasks=True)
    (sub,) = entry.subentries.values()
    assert (sub.data["token"], sub.unique_id) == ("D2", "dhl:test@example.org") and "PRIVATE" not in str(sub.data)

    result = await begin(hass, entry, "dhl", {})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["reason"] == "already_configured"

    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await configure(result["flow_id"], {})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_adding_inpost(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    aioclient_mock.post(inpost.SERVICE.token, json={
        "access_token": token(market="IT", phone="+390000000"), "refresh_token": "I1",
    })
    aioclient_mock.post(inpost.SERVICE.revoke)
    aioclient_mock.get(inpost.ITALY, json={"parcels": []})
    result = await begin(hass, entry, "inpost", {"market": "pl"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"link": ended(result)})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "InPost (+390000000)")
    assert aioclient_mock.mock_calls[0][2]["client_id"] == "inpost-mobile"
    await hass.async_block_till_done(wait_background_tasks=True)
    (sub,) = entry.subentries.values()
    assert sub.data["market"] == "IT"  # what InPost says, not what was picked


# --- DHL's parcels ---


def test_a_parcel_of_dhl() -> None:
    told = dhl.parcel_from(sent(step=4, details={"zustellung": {"zustellzeitfensterVon": "2026-12-30T13:00:00+01:00"}}), set())
    assert (told.number, told.shop, told.stage, told.done) == (NUMBER, "S & T Shop", "out_for_delivery", False)
    assert (told.status, told.expected) == ("Die Sendung ist unterwegs & bald da.", "2026-12-30T13:00:00+01:00")
    assert [(e["time"], e["place"]) for e in told.events] == [
        ("2026-12-29T09:00:00+01:00", "Bonn"), ("2026-12-28T10:00:00+01:00", ""),
    ]


@pytest.mark.parametrize(("raw_parcel", "stage"), [
    (sent(step=0), "registered"),
    (sent(step=2), "in_transit"),
    (sent(step=5), "delivered"),
    (sent(step=5, details={"istZugestellt": False}), "in_transit"),
    (sent(step=4, details={"istZugestellt": True}), "delivered"),
    (sent(step=3, details={"ruecksendung": True}), "exception"),
    (sent(step=5, details={"ruecksendung": True}), "returned"),
    (sent(step=4, course={"status": "Die Sendung liegt zur Abholung bereit."}), "ready_for_pickup"),
    (sent(step=4, details={"zustellung": {"packageStationType": "PACKAGE_STATION_SMART", "abholcodeAvailable": True}}), "ready_for_pickup"),
    (sent(step=4, course={"status": "Die Sendung wird in die Filiale umgeleitet."}), "in_transit"),
    (sent(step=9), "delivered"),
    (sent(step=None), None),
])
def test_the_stages_of_dhl(raw_parcel, stage) -> None:
    assert dhl.parcel_from(raw_parcel, set()).stage == stage


@pytest.mark.parametrize("raw_parcel", [
    sent(about={"sendungsrichtung": "ABGEHEND"}),
    sent(about={"sendungsliste": "ARCHIVIERT"}),
    sent(details={"briefSendung": True}),
    sent(course={"events": []}),
    {"id": NUMBER, "sendungNichtGefunden": {"keineDatenVerfuegbar": True}},
    {"id": NUMBER, "sendungsinfo": "?", "sendungsdetails": []},
    sent(number=""),
])
def test_what_is_not_a_parcel_to_receive(raw_parcel) -> None:
    assert dhl.parcel_from(raw_parcel, set()) is None


async def test_reading_dhl(hass, aioclient_mock) -> None:
    kept: list[str] = []
    account = dhl.DhlAccount(DHL, kept.append)
    renewed(aioclient_mock)
    aioclient_mock.get(dhl.LIST, json={"sendungen": [sent(), sent("DONE")]})
    async with shop_session(hass) as session:
        assert [p.number for p in await account.async_read(session, {"DONE"}, NOW)] == [NUMBER]
        assert kept == ["D2"]
        await account.async_read(session, set(), NOW)
        assert [c[0] for c in aioclient_mock.mock_calls] == ["POST", "GET", "GET"]  # the access is still good
        assert aioclient_mock.mock_calls[1][3]["Cookie"] == f"dhli={ID}"

        # Accepted no more, even renewed.
        aioclient_mock.clear_requests()
        renewed(aioclient_mock, "D3")
        aioclient_mock.get(dhl.LIST, status=401)
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)
        assert kept == ["D2", "D3"]

        # The access is renewed, but its list would be empty: the new token is kept all the same.
        aioclient_mock.clear_requests()
        renewed(aioclient_mock, "D4", token(email="x"))
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)
        assert kept[-1] == "D4"

        for answer in ({"status": 303}, {"text": "<html>"}, {"json": {"sendungen": [], "rateLimited": True}}):
            aioclient_mock.clear_requests()
            renewed(aioclient_mock, "D4")
            aioclient_mock.get(dhl.LIST, **answer)
            with pytest.raises(ShopError) as err:
                await account.async_read(session, set(), NOW)
            assert not isinstance(err.value, ShopAuthError)


async def test_a_parcel_listed_without_its_steps(hass, aioclient_mock) -> None:
    account = dhl.DhlAccount(DHL)
    bare = {**sent(), "sendungsdetails": {}}
    asked = []

    async def get(session, **query):
        asked.append(query)
        return [{"id": NUMBER, "sendungsdetails": sent(step=4)["sendungsdetails"]}] if query else [bare, sent("OTHER")]

    with patch.object(account, "_async_get", get):
        told = await account.async_read(None, set(), NOW)
    assert [(p.number, p.shop, p.stage) for p in told] == [
        (NUMBER, "S & T Shop", "out_for_delivery"), ("OTHER", "S & T Shop", "in_transit"),
    ]
    assert asked == [{}, {"piececode": NUMBER}]


# --- InPost's parcels ---


def test_parcels_of_inpost() -> None:
    unknown: set[str] = set()

    def read(**changes):
        return inpost.parcel_from({"shipmentNumber": LOCKER, "status": "ready_to_pickup", "sender": {"name": "Shop"}, **changes}, unknown)

    told = read()
    assert (told.number, told.shop, told.stage, told.carrier) == (LOCKER, "Shop", "ready_for_pickup", "inpost")
    assert read(sender="Shop").shop == "Shop" and read(sender=None).shop == ""
    assert read(status="claimed").done
    assert read(status="brand_new", statusGroup="IN_DELIVERY").stage == "in_transit"
    assert read(status="brand_new").stage is None and unknown == {"brand_new"}
    assert read(shipmentNumber=None) is None

    events = [{"status": "IN_TRANSIT", "eventTime": "2026-12-29T10:00:00Z"}, {"status": "AT_THE_ORIGIN", "eventTime": "2026-12-28T10:00:00Z"}]
    told = inpost.parcel_from_italy({"primaryParcelNumber": "IT1", "events": events, "sender": {"representativeName": "Negozio"}}, unknown)
    assert (told.number, told.shop, told.stage) == ("IT1", "Negozio", "in_transit")
    assert inpost.parcel_from_italy({"primaryParcelNumber": "IT1"}, unknown).stage is None


async def test_reading_inpost(hass, aioclient_mock) -> None:
    kept: list[str] = []
    account = inpost.InPost(INPOST, kept.append)
    aioclient_mock.post(inpost.SERVICE.token, json={"access_token": "A"})
    aioclient_mock.get(inpost.POLAND, json={"parcels": [{"shipmentNumber": LOCKER, "status": "delivered"}, {"shipmentNumber": "2"}]})
    async with shop_session(hass) as session:
        assert [p.key for p in await account.async_read(session, {LOCKER}, NOW)] == ["2"]
        assert aioclient_mock.mock_calls[-1][3]["Authorization"] == "Bearer A"
        assert not kept  # the same refresh token stays good
        aioclient_mock.clear_requests()
        aioclient_mock.post(inpost.SERVICE.token, json={"access_token": "B"})
        aioclient_mock.get(inpost.POLAND, status=401)
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)
        aioclient_mock.clear_requests()
        aioclient_mock.post(inpost.SERVICE.token, status=400, json={"error": "invalid_grant"})
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)
        aioclient_mock.clear_requests()
        aioclient_mock.post(inpost.SERVICE.token, json={"access_token": "B"})
        aioclient_mock.get(inpost.POLAND, json={"error": "?"})
        with pytest.raises(ShopError):
            await account.async_read(session, set(), NOW)


async def test_the_pages_of_an_italian_account(hass) -> None:
    account, asked = inpost.InPost({**INPOST, "market": "IT"}), []

    async def get(session, url, query):
        asked.append(query.get("pagingState"))
        return {"parcels": [{"primaryParcelNumber": f"IT{len(asked)}"}], "nextPage": {"pagingState": "P2"} if len(asked) == 1 else None}

    with patch.object(account, "_async_get", get):
        assert [p.key for p in await account.async_read(None, set(), NOW)] == ["IT1", "IT2"]
    assert asked == [None, "P2"]


@pytest.mark.parametrize(("kind", "data"), [(dhl, DHL), (inpost, INPOST)])
async def test_signing_out(hass, aioclient_mock, kind, data) -> None:
    from custom_components.parcel_butler.manager import async_sign_out, shop_client

    aioclient_mock.post(kind.SERVICE.revoke, status=200)
    await async_sign_out(hass, data)
    assert aioclient_mock.mock_calls[0][2]["token"] == data["token"]
    aioclient_mock.clear_requests()
    aioclient_mock.post(kind.SERVICE.revoke, status=400)
    async with shop_session(hass) as session:
        with pytest.raises(ShopError):
            await shop_client(data).async_sign_out(session)


# --- Combined with the mails and the carrier's site ---


@pytest.fixture
def at_dhl():
    """What the account at DHL lists."""
    listed: list[dict] = []

    async def get(self, session, **query):
        if listed and isinstance(listed[0], Exception):
            raise listed[0]
        return listed

    with patch.object(dhl.DhlAccount, "_async_get", get):
        yield listed


async def test_dhl_is_followed_by_the_account(hass, engine, inbox, new_entry, at_dhl) -> None:
    at_dhl.append(sent())
    entry = await add(hass, inbox, new_entry, DHL)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["shop"], parcel["stage"]) == (NUMBER, "dhl", "S & T Shop", "in_transit")
    assert parcel["events"][0]["text"] == "Im Paketzentrum." and not parcel["error"]
    assert engine.asked == []  # the site of DHL refuses programs, the account does not

    at_dhl[:] = [sent(step=5)]
    await again(hass, entry)
    assert (await parcels(hass))[0]["stage"] == "delivered"


async def test_dhl_no_longer_tells(hass, engine, inbox, new_entry, at_dhl) -> None:
    """Archived, or refused: the site of DHL is asked, as without an account."""
    engine.answer = {"carrier": "dhl", "result": {"current_stage": "in_transit"}}
    at_dhl.append(sent())
    entry = await add(hass, inbox, new_entry, DHL)
    at_dhl.clear()
    await again(hass, entry)
    await entry.runtime_data.async_track_due()
    assert engine.asked[-1][:2] == (NUMBER, "dhl")

    at_dhl.append(sent())
    await again(hass, entry)
    asked = len(engine.asked)
    await entry.runtime_data.async_refresh()
    assert len(engine.asked) == asked
    at_dhl[:] = [ShopAuthError("no")]
    await again(hass, entry)
    (key,) = entry.runtime_data.accounts
    assert ir.async_get(hass).async_get_issue("parcel_butler", f"shop_auth_{key}")
    await entry.runtime_data.async_track_due()
    assert len(engine.asked) == asked + 1


async def test_removing_the_account(hass, engine, inbox, new_entry, at_dhl) -> None:
    at_dhl.append(sent())
    entry = await add(hass, inbox, new_entry, DHL)
    (key,) = entry.runtime_data.accounts
    with patch.object(dhl.DhlAccount, "async_sign_out") as out:
        hass.config_entries.async_remove_subentry(entry, key)
        await hass.async_block_till_done(wait_background_tasks=True)
    out.assert_awaited_once()
    assert engine.asked[-1][:2] == (NUMBER, "dhl")


async def test_a_mail_and_an_account_make_one_parcel(hass, engine, inbox, new_entry, at_dhl) -> None:
    engine.answer = EngineError("challenge")
    mail = raw(
        "Lampenladen <versand@lampenladen.example>", "Deine Bestellung wurde versendet",
        html=f"<p>Sendungsnummer DHL: {NUMBER}</p>"
        f'<a href="https://www.dhl.de/de/privatkunden/pakete-empfangen/verfolgen.html?piececode={NUMBER}">Verfolgen</a>',
        ident="<dhl@test>",
    )
    at_dhl.append(sent())
    entry = await add(hass, inbox, new_entry, DHL, mail)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["error"]) == (NUMBER, "dhl", "")
    assert parcel["shop"] != "S & T Shop" and parcel["subject"]  # the mail names the shop better
    await act(hass, "remove_parcel", parcel=NUMBER)
    await again(hass, entry)
    assert await parcels(hass) == []


async def test_inpost_is_also_asked_to_its_site(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    # Its site is late: it does not take the parcel back.
    engine.answer = {"carrier": "inpost", "result": {"current_stage": "in_transit", "last_update": "2026-01-01T10:00:00+00:00"}}
    aioclient_mock.post(inpost.SERVICE.token, json={"access_token": "A"})
    aioclient_mock.post(inpost.SERVICE.revoke)
    aioclient_mock.get(inpost.POLAND, json={"parcels": [{"shipmentNumber": LOCKER, "status": "ready_to_pickup", "sender": "Sklep"}]})
    entry = await add(hass, inbox, new_entry, INPOST)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["stage"]) == (LOCKER, "inpost", "ready_for_pickup")
    assert engine.asked[-1][:2] == (LOCKER, "inpost")
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for private in (LOCKER, "Sklep", "+48", "I1"):
        assert private not in text


# --- Every source, in every order ---

ORDER = "171-0000000-0000009"


@pytest.fixture
def known_number(engine):
    """The engine recognizes the number of DHL. DHL refuses to be asked."""
    detect = engine.detect

    async def seen(text):
        return Detection(NUMBER, "dhl", True, ("dhl",), "://" in text, "") if NUMBER in text else await detect(text)

    engine.answer = EngineError("challenge")
    with patch.object(engine, "detect", seen):
        yield


def order_mail(ident: str = "<order@test>") -> bytes:
    return raw(
        "Amazon.de <versandbestaetigung@amazon.de>", 'Versendet: "Lampe"', ident=ident,
        html=f"<p>Dein Paket wurde versendet.</p><p>Bestellnummer {ORDER}</p>",
    )


def dhl_mail(ident: str = "<dhl@test>") -> bytes:
    return raw(
        "DHL Paket <noreply@dhl.de>", "Ihr Paket ist unterwegs", ident=ident,
        text=f"Ihr Paket {NUMBER} wurde versendet. Referenz: {ORDER}",
    )


@pytest.mark.parametrize("arrival", list(permutations(["shop", "carrier", "account"])))
async def test_two_mails_and_the_account(hass, engine, inbox, new_entry, at_dhl, known_number, arrival) -> None:
    entry = await add(hass, inbox, new_entry, DHL)
    for source in arrival:
        if source == "account":
            at_dhl.append(sent(step=4))
            await again(hass, entry)
        else:
            await bring(entry, inbox, order_mail() if source == "shop" else dhl_mail())
    await entry.runtime_data.async_track_due()
    await again(hass, entry)
    (parcel,) = entry.runtime_data.parcels.values()
    assert (parcel.number, parcel.carrier, parcel.order, parcel.shop) == (NUMBER, "dhl", ORDER, "Amazon")
    assert (parcel.sender, parcel.stage, parcel.error, parcel.title) == ("S & T Shop", "out_for_delivery", "", "Amazon")
    assert parcel.subject and parcel.events


@pytest.mark.parametrize("arrival", list(permutations(["mail", "amazon", "dhl"])))
async def test_the_accounts_of_a_shop_and_of_its_carrier(hass, engine, inbox, new_entry, at_dhl, known_number, arrival) -> None:
    """The mail has no number, Amazon gives it, and DHL knows it too."""
    with patch.object(Amazon, "async_read", AsyncMock(return_value=[])) as amazon:
        entry = await add(hass, inbox, new_entry, DHL)
        hass.config_entries.async_add_subentry(entry, ConfigSubentry(
            data=MappingProxyType(AMAZON), subentry_type="shop", title="A shop", unique_id="shop",
        ))
        await hass.async_block_till_done(wait_background_tasks=True)
        for source in arrival:
            if source == "mail":
                await bring(entry, inbox, order_mail())
            elif source == "dhl":
                at_dhl.append(sent())
            else:
                amazon.return_value = [amazon_parcel(order=ORDER, number=NUMBER, carrier_text="DHL")]
            await again(hass, entry)
        (parcel,) = entry.runtime_data.parcels.values()
        assert (parcel.number, parcel.carrier, parcel.order, parcel.shop) == (NUMBER, "dhl", ORDER, "Amazon")
        assert (parcel.contents, parcel.shipment, parcel.error) == ("A lamp", "SHIP1", "")
        assert parcel.subject and parcel.followed in entry.runtime_data.accounts
        assert parcel.events[0]["text"] == "Im Paketzentrum."


@pytest.mark.parametrize("by_hand_first", [True, False])
async def test_added_by_hand(hass, engine, inbox, new_entry, at_dhl, known_number, by_hand_first) -> None:
    entry = await add(hass, inbox, new_entry, DHL)
    if by_hand_first:
        await act(hass, "add_parcel", number=NUMBER, name="Lamp")
        at_dhl.append(sent())
        await again(hass, entry)
    else:
        at_dhl.append(sent())
        await again(hass, entry)
        await act(hass, "update_parcel", parcel=NUMBER, name="Lamp")
    (parcel,) = await parcels(hass)
    assert (parcel["title"], parcel["stage"], parcel["error"]) == ("Lamp", "in_transit", "")


async def test_the_carrier_guessed_from_the_number_was_wrong(hass, engine, inbox, new_entry, at_dhl, known_number) -> None:
    entry = await add(hass, inbox, new_entry, DHL)
    await act(hass, "add_parcel", number=NUMBER, carrier="ups")
    at_dhl.append(sent())
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["carrier"], parcel["error"]) == ("dhl", "")


async def test_delivered_before_its_mail_is_read(hass, engine, inbox, new_entry, at_dhl, known_number) -> None:
    """The account says it once. The mail only says that it is on its way."""
    at_dhl.append(sent(step=5))
    entry = await add(hass, inbox, new_entry, DHL)
    await bring(entry, inbox, dhl_mail())
    assert not entry.runtime_data.parcels


async def test_nothing_in_common_nothing_is_combined(hass, engine, inbox, new_entry, at_dhl, known_number) -> None:
    """The same shop, and a parcel at DHL: it may be another one."""
    at_dhl.append(sent(about={"sendungsname": "Amazon"}))
    entry = await add(hass, inbox, new_entry, DHL, order_mail())
    assert sorted(p.number for p in entry.runtime_data.parcels.values()) == ["", NUMBER]


async def test_the_same_parcel_in_two_accounts(hass, engine, inbox, new_entry, at_dhl, known_number) -> None:
    """Two people of the same home."""
    at_dhl.append(sent())
    entry = await add(hass, inbox, new_entry, DHL)
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=MappingProxyType({**DHL, "account": "b"}), subentry_type="carrier", title="B", unique_id="b",
    ))
    await hass.async_block_till_done(wait_background_tasks=True)
    await again(hass, entry)
    assert len(entry.runtime_data.parcels) == 1
