"""Accounts at carriers: signing in in the browser, reading the parcels, and combining them with those of the mails.

The parcels are invented, on the model of what ha-inpost, ha-dhl and ha-postnl describe. No request leaves the tests.
"""

import base64
from datetime import UTC, datetime
import hashlib
from itertools import permutations
import json
from pathlib import Path
from types import MappingProxyType
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest

from homeassistant.config_entries import ConfigSubentry
from homeassistant.data_entry_flow import FlowResultType

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import Detection, EngineError
from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.shops import NAMES, ShopAuthError, ShopError, dhl_account as dhl, inpost, postnl
from custom_components.parcel_butler.shops.amazon import Amazon
from custom_components.parcel_butler.sources import shop_session

from .conftest import MAILBOX, asked_again
from .samples import UPS, raw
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


async def test_the_accounts_are_said_to_be_experimental(hass, engine, new_entry) -> None:
    """None was tried with a real account. The form that asks for reports offers every one of them."""
    entry = await new_entry()
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "carrier"), context={"source": "user"})
    page, _, template = result["description_placeholders"]["report"].partition("?template=")
    assert page == "https://github.com/vifhlab/parcel-butler/issues/new"
    form = (Path(__file__).parents[1] / ".github" / "ISSUE_TEMPLATE" / template).read_text("utf-8")
    texts = Path(__file__).parents[1] / "custom_components" / "parcel_butler" / "translations"
    for lang, word in {"en": "experimental", "fr": "expérimental", "de": "experimentell", "es": "experimental", "it": "sperimentale"}.items():
        step = json.loads((texts / f"{lang}.json").read_text("utf-8"))["config_subentries"]["carrier"]["step"]["user"]
        assert "{report}" in step["description"]
        assert step["menu_options"].keys() == set(result["menu_options"])
        assert all(word in name for name in step["menu_options"].values()), lang
    for carrier in result["menu_options"]:
        assert f"- {NAMES[carrier]}" in form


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


@pytest.mark.parametrize(("kind", "data"), [(dhl, DHL), (inpost, INPOST), (postnl, {"shop": "postnl", "token": "P1"})])
async def test_signing_out(hass, aioclient_mock, kind, data) -> None:
    from custom_components.parcel_butler.sources import async_sign_out, shop_client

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
    assert asked_again(entry) == [entry.runtime_data.accounts[key].label]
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
    for private in (LOCKER, "Sklep", "+48", '"I1"'):
        assert private not in text


# --- PostNL's parcels ---

BARCODE = "3STEST000000001"
POSTNL = {"shop": "postnl", "account": "test@example.org", "token": "P1", "signed_in": 1}


def listed(number: str = BARCODE, **changes) -> dict:
    return {
        "key": f"{number}-1234AB", "barcode": number, "title": "Lampenwinkel", "delivered": False, "deliveredTimeStamp": None,
        "detailsUrl": f"https://jouw.postnl.nl/track-and-trace/{number}-NL-1234AB", **changes,
    }


def colli(*codes: str, **changes) -> dict:
    """The page of a parcel, with one step every hour."""
    steps = [
        {"observationDate": f"2026-12-30T{8 + i:02}:00:00+01:00", "observationCode": code, "description": f"Step {code}"}
        for i, code in enumerate(codes)
    ]
    return {"statusPhase": {"index": 3, "message": "On its way"}, "analyticsInfo": {"allObservations": steps[::-1]}, **changes}


def at_point(**changes) -> dict:
    return {
        "retailDeliveryLocation": {
            "locationName": "De Winkel",
            "address": {"street": "Dorpsstraat", "houseNumber": 1, "houseNumberSuffix": "A", "postalCode": "1234 AB", "town": "Dorp"},
        },
        "expectedReturnDate": "2027-01-06T00:00:00+01:00", **changes,
    }


def window(start: str, end: str) -> dict:
    return {"startDateTime": f"2026-12-30T{start}:00+01:00", "endDateTime": f"2026-12-30T{end}:00+01:00"}


async def test_adding_postnl(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    result = await begin(hass, entry, "postnl", {})
    assert result["description_placeholders"]["end"] == "https://www.postnl.nl/silent-renew"
    asked = parse_qs(urlsplit(result["description_placeholders"]["url"]).query)
    assert asked["audience"] == ["poa-profiles-api"] and "offline_access" in asked["scope"][0]
    result = await configure(result["flow_id"], {"link": "https://www.postnl.nl/"})
    assert result["errors"] == {"link": "postnl_link"}
    aioclient_mock.post(postnl.SERVICE.token, status=403, json={"error": "invalid_grant"})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["errors"] == {"base": "carrier_auth"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(postnl.SERVICE.token, json={
        "access_token": "A", "refresh_token": "P1", "id_token": token(email="Test@Example.org"), "expires_in": 3600,
    })
    aioclient_mock.post(postnl.SERVICE.revoke)
    aioclient_mock.post(postnl.LIST, json={"data": {"trackedShipments": {"receiverShipments": []}}})
    # The site adds a slash to the address.
    result = await configure(result["flow_id"], {"link": ended(result).replace("renew?", "renew/?")})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "PostNL (test@example.org)")
    await hass.async_block_till_done(wait_background_tasks=True)
    (sub,) = entry.subentries.values()
    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await configure(result["flow_id"], {})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)


def test_everything_that_postnl_says() -> None:
    page = colli("A01", "B01", "A98", "J05", routeInformation={"plannedDeliveryTimeWindow": window("13:00", "15:00")})
    told = postnl.parcel_from(listed(), page, set())
    assert (told.number, told.shop, told.carrier, told.stage) == (BARCODE, "Lampenwinkel", "spring-gds", "out_for_delivery")
    assert (told.status, told.url, told.tells_all) == ("On its way", listed()["detailsUrl"], True)
    assert (told.expected[11:16], told.expected_from[11:16], told.expected_until[11:16]) == ("13:00", "13:00", "15:00")
    assert [(e["text"], e["stage"]) for e in told.events] == [
        ("Step J05", "out_for_delivery"), ("Step B01", "in_transit"), ("Step A01", "registered"),
    ]
    told = postnl.parcel_from(listed(), colli("B01", "J12", **at_point()), set())
    assert (told.stage, told.pickup, told.pickup_until) == ("ready_for_pickup", "De Winkel, Dorpsstraat 1-A, 1234 AB Dorp", "2027-01-06")
    assert told.expected is None
    told = postnl.parcel_from(listed(delivered=True, deliveredTimeStamp="2026-12-30T14:02:00+01:00"), colli("J05"), set())
    assert (told.stage, told.done, told.ended, told.expected) == ("delivered", True, "2026-12-30T14:02:00+01:00", None)


@pytest.mark.parametrize(("title", "sender", "shop"), [
    ("Lampenwinkel", {}, "Lampenwinkel"), ("0", {"companyName": "Winkel BV"}, "Winkel BV"),
    (BARCODE, {"personName": "J. Doe"}, "J. Doe"), (None, None, ""),
])
def test_who_sends_with_postnl(title, sender, shop) -> None:
    assert postnl.parcel_from(listed(title=title), colli("B01", sender={"names": sender}), set()).shop == shop


@pytest.mark.parametrize(("page", "stage"), [
    (colli("A01"), "registered"),
    (colli("J05", "G01"), "in_transit"),
    (colli("J05", "K70"), "failed_attempt"),
    (colli("J05", "K70", "J05"), "out_for_delivery"),
    (colli("J05", "H04"), "exception"),
    (colli("H04", "B01"), "exception"),
    (colli("H04", "B01", "I01"), "returned"),
    (colli("I01", "K50"), "delivered"),
    (colli("B01", isDelivered=True), "delivered"),
    (colli("ZZZ"), "in_transit"),
    (colli(statusPhase={"index": 4}, **at_point()), "ready_for_pickup"),
    (colli(statusPhase={"index": 0}), "registered"),
    ({}, "registered"),
])
def test_the_stages_of_postnl(page, stage) -> None:
    unknown: set[str] = set()
    assert postnl.parcel_from(listed(), page, unknown).stage == stage
    assert unknown == ({"code ZZZ"} if "ZZZ" in str(page) else set())


def on(day: int, hour: str = "00:00") -> str:
    return f"2026-12-{day}T{hour}:00+01:00"


@pytest.mark.parametrize(("raw_parcel", "page", "expected"), [
    # The parcel is on the van: the hour that follows it, within its window, early or late.
    ({}, {"routeInformation": {"plannedDeliveryTimeWindow": window("13:00", "15:00"), "expectedDeliveryTime": on(30, "13:40")}},
     (on(30, "13:40"), on(30, "13:40"), on(30, "15:00"))),
    ({}, {"routeInformation": {"plannedDeliveryTimeWindow": window("13:00", "15:00"), "expectedDeliveryTime": on(30, "15:20")}},
     (on(30, "15:20"), on(30, "15:20"), "")),
    ({}, {"routeInformation": {"plannedDeliveryTimeWindow": window("13:00", "15:00"), "expectedDeliveryTime": on(29, "15:20")}},
     (on(30, "13:00"), on(30, "13:00"), on(30, "15:00"))),
    ({}, {"routeInformation": {"expectedDeliveryTimeWindow": window("13:30", "14:00"), "expectedDeliveryTime": on(30, "13:40")}},
     (on(30, "13:40"), on(30, "13:30"), on(30, "14:00"))),
    ({}, {"eta": {"type": "Specific", "start": on(30, "09:00"), "end": on(30, "11:00")}}, (on(30, "09:00"), on(30, "09:00"), on(30, "11:00"))),
    ({}, {"eta": {"type": "WholeDay", "start": on(30), "end": on(30, "23:59")}}, ("2026-12-30", "", "")),
    ({}, {"eta": {"type": "OnlyFromTime", "start": on(30, "17:00"), "end": None}}, (on(30, "17:00"), on(30, "17:00"), "")),
    ({}, {"eta": {"type": "MultipleDaySpan", "start": on(30), "end": on(31)}}, ("2026-12-31", "2026-12-30", "2026-12-31")),
    ({"deliveryWindowFrom": on(30, "09:00"), "deliveryWindowTo": on(30, "11:00")}, {"eta": {"type": "Unknown"}},
     (on(30, "09:00"), on(30, "09:00"), on(30, "11:00"))),
    ({}, {}, (None, "", "")),
])
def test_when_postnl_comes(raw_parcel, page, expected) -> None:
    told = postnl.parcel_from(listed(**raw_parcel), colli("B01", **page), set())
    assert (told.expected, told.expected_from, told.expected_until) == expected


async def test_reading_postnl(hass, aioclient_mock) -> None:
    kept: list[str] = []
    account = postnl.PostNL(POSTNL, kept.append)
    account.language = "nl-BE"

    def answers(shipments, page=None, status=200) -> None:
        aioclient_mock.clear_requests()
        aioclient_mock.post(postnl.SERVICE.token, json={"access_token": "A", "refresh_token": "P2", "expires_in": 3600})
        aioclient_mock.post(postnl.LIST, json=shipments)
        aioclient_mock.get(f"{postnl.DETAILS}{BARCODE}-1234AB", json=page or {"colli": {}}, status=status)

    def shipments(*raws) -> dict:
        return {"data": {"trackedShipments": {"receiverShipments": list(raws)}}}

    old = listed("OLD", delivered=True, deliveredTimeStamp="2026-11-01T10:00:00+01:00")
    answers(shipments(old, listed("DONE"), listed()), {"colli": {BARCODE: colli("B01")}})
    async with shop_session(hass) as session:
        assert [(p.number, p.stage) for p in await account.async_read(session, {"DONE"}, NOW)] == [
            (BARCODE, "in_transit"), ("OLD", "delivered"),
        ]
        assert kept == ["P2"]
        method, url, _, headers = aioclient_mock.mock_calls[-1]
        assert (method, url.query["language"], headers["Authorization"]) == ("GET", "nl", "Bearer A")
        assert sum(c[0] == "GET" for c in aioclient_mock.mock_calls) == 1  # neither the old one nor the one that is done

        # PostNL has no page for it: its site is asked. When it does not answer, nothing changes.
        answers(shipments(listed()))
        assert [p.tells_all for p in await account.async_read(session, set(), NOW)] == [False]
        answers(shipments(listed()), status=503)
        (told,) = await account.async_read(session, set(), NOW)
        assert told.tells_all and not told.events

        # A refused access comes with HTTP 200.
        answers({"errors": [{"message": "Access denied for field 'trackedShipments'"}], "data": None})
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)
        assert sum(c[1].path == "/oauth/token" for c in aioclient_mock.mock_calls) == 1  # renewed once, not forever
        answers({"data": {}})
        with pytest.raises(ShopError) as err:
            await account.async_read(session, set(), NOW)
        assert not isinstance(err.value, ShopAuthError)


@pytest.fixture
def at_postnl():
    """What the account at PostNL gives: the list, then the page of the parcel."""
    given: dict = {"raw": listed(), "page": colli("B01")}

    async def ask(self, session, method, url, **more):
        if method == "POST":
            return {"data": {"trackedShipments": {"receiverShipments": [given["raw"]]}}}
        if given["page"] is None:
            raise ShopError("no")
        return {"colli": {BARCODE: given["page"]}}

    with patch.object(postnl.PostNL, "_async_ask", ask):
        yield given


async def test_a_parcel_of_postnl_until_it_is_there(hass, engine, inbox, new_entry, at_postnl, freezer) -> None:
    freezer.move_to("2026-12-30T17:00:00+01:00")
    at_postnl["page"] = colli("B01", "J05", routeInformation={"plannedDeliveryTimeWindow": window("18:00", "20:00")})
    entry = await add(hass, inbox, new_entry, POSTNL)
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["shop"]) == (BARCODE, "spring-gds", "Lampenwinkel")
    assert (parcel["stage"], parcel["expected_from"], parcel["expected_until"]) == ("out_for_delivery", on(30, "18:00"), on(30, "20:00"))
    assert engine.asked == []

    # The page does not answer: nothing is lost.
    at_postnl["page"] = None
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["status"], len(parcel["events"])) == ("out_for_delivery", "On its way", 2)

    # Put off: it is no longer out for delivery.
    at_postnl["page"] = {**colli("B01", "J05", "G01"), "eta": {"type": "WholeDay", "start": on(31), "end": on(31, "23:59")}}
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["expected"], parcel["expected_from"]) == ("in_transit", "2026-12-31", None)

    at_postnl["page"] = colli("B01", "J05", "G01", "J12", **at_point())
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["pickup_point"], parcel["pickup_until"]) == (
        "ready_for_pickup", "De Winkel, Dorpsstraat 1-A, 1234 AB Dorp", "2027-01-06",
    )
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    for private in (BARCODE, "Lampenwinkel", "De Winkel", "test@example.org", '"P1"'):
        assert private not in text

    at_postnl["raw"] = listed(delivered=True, deliveredTimeStamp=on(30, "16:30"))
    await again(hass, entry)
    (parcel,) = await parcels(hass)
    assert parcel["stage"] == "delivered" and datetime.fromisoformat(parcel["delivered"]) == datetime(2026, 12, 30, 15, 30, tzinfo=UTC)


# --- What each carrier gives reaches the parcel ---


def test_everything_that_dhl_says() -> None:
    def read(**details):
        return dhl.parcel_from(sent(step=4, details=details), set())

    day = {"zustellzeitfensterVon": on(30, "13:00"), "zustellzeitfensterBis": on(30, "15:00")}
    told = read(zustellung=day)
    assert (told.expected, told.expected_from, told.expected_until) == (on(30, "13:00"), on(30, "13:00"), on(30, "15:00"))
    told = read(zustellung=day, liveTracking={"timeframe": {"from": on(30, "13:30"), "to": on(30, "14:00")}})
    assert (told.expected_from, told.expected_until) == (on(30, "13:30"), on(30, "14:00"))
    assert read(zustellung=day, liveTracking={"timeframe": {"from": "13:30", "to": "14:00"}}).expected_from == on(30, "13:00")
    told = read(zustellung=day, services={"wunschtag": on(31)})
    assert (told.expected, told.expected_from) == ("2026-12-31", "")
    place = {"datum": on(30, "10:00"), "status": 'Liegt in der <a href="https://x.example">Packstation 101,<br>Musterstr. 1, 53113 Musterstadt</a> zur Abholung bereit.'}
    told = dhl.parcel_from(sent(step=4, course={"status": "Zur Abholung bereit", "events": [place]}), set())
    assert (told.stage, told.pickup) == ("ready_for_pickup", "Packstation 101, Musterstr. 1, 53113 Musterstadt")
    told = dhl.parcel_from(sent(step=5, course={"datumAktuellerStatus": on(30, "11:11")}), set())
    assert told.ended == on(30, "11:11")


def test_everything_that_inpost_says() -> None:
    raw_parcel = {
        "shipmentNumber": LOCKER, "status": "ready_to_pickup", "expiryDate": "2027-01-02T23:30:00Z", "openCode": "123456",
        "pickUpPoint": {
            "name": "ABC01M", "locationDescription": "Obok sklepu",
            "addressDetails": {"street": "Prosta", "buildingNumber": "1", "postCode": "00-001", "city": "Warszawa"},
        },
        "eventLog": [{"name": "CONFIRMED", "date": on(28)}, {"name": "READY_TO_PICKUP", "date": on(30)}],
    }
    told = inpost.parcel_from(raw_parcel, set())
    assert (told.pickup, told.pickup_until) == ("ABC01M, Obok sklepu, Prosta 1, 00-001 Warszawa", "2027-01-03")
    assert (told.status, told.events[0]["stage"], len(told.events)) == ("Ready to pickup", "ready_for_pickup", 2)
    assert "123456" not in str(told)  # the code that opens the locker is never kept
    told = inpost.parcel_from({**raw_parcel, "status": "delivered", "pickUpDate": on(31, "08:00")}, set())
    assert (told.done, told.ended) == (True, on(31, "08:00"))
    told = inpost.parcel_from_italy({
        "primaryParcelNumber": "IT1", "events": [{"status": "AWAITING_COLLECTION", "eventTime": on(30)}],
        "pickUp": {"location": {"point": {"name": "Locker Uno"}}},
    }, set())
    assert (told.stage, told.pickup, told.status) == ("ready_for_pickup", "Locker Uno", "Awaiting collection")


async def test_the_window_of_the_carriers_site(hass, engine, inbox, new_entry) -> None:
    engine.answer = {"carrier": "ups", "result": {
        "current_stage": "in_transit", "expected_delivery_from": "2030-01-02T09:00:00+00:00", "expected_delivery": "2030-01-02T12:00:00+00:00",
    }}
    entry = await new_entry(MAILBOX)
    await act(hass, "add_parcel", number=UPS)
    await entry.runtime_data.async_track_due()
    (parcel,) = await parcels(hass)
    assert (parcel["expected_from"][11:13], parcel["expected_until"][11:13]) == ("09", "12")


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
