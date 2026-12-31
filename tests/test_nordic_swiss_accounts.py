"""Accounts at Swiss Post, Airmee and Instabox: signing in, reading, and combining with the other sources.

The parcels are invented, on the model of what ha-swiss-post, ha-airmee and ha-instabox describe. No request leaves the tests.
"""

from datetime import UTC, datetime, timedelta

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.data_entry_flow import FlowResultType

from custom_components.parcel_butler.shop_flow import contact_in
from custom_components.parcel_butler.shops import ShopAuthError, ShopError, airmee, instabox, swiss_post
from custom_components.parcel_butler.sources import shop_session

from .samples import raw as mail
from .test_carrier_accounts import add, begin, ended, token
from .test_integration import act, parcels

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
SWISS = {"shop": "swiss_post", "account": "test@example.org", "token": "S1", "device": "D", "signed_in": 1}
AIRMEE = {"shop": "airmee", "account": "+46700000000", "market": "SE", "token": "A1", "signed_in": 1}
INSTABOX = {"shop": "instabox", "account": "test@example.org", "market": "SE", "token": "I1", "signed_in": 1}
NUMBER = "990011112222333344"
UUID = "ibee-session-id"


def ms(day: int, hour: int = 12) -> int:
    return int(datetime(2026, 12, day, hour, tzinfo=UTC).timestamp() * 1000)


def ago(hours: float) -> int:
    return int((datetime.now(UTC) - timedelta(hours=hours)).timestamp())


# --- Swiss Post ---


def swiss(code: str = "ON_GOING_DELIVERY", **changes) -> dict:
    return {
        "mailpieceId": NUMBER, "mailpieceStatusType": code, "statusTimestamp": ms(29), "summaryDescription": "EXAMPLE SHOP AG",
        "deliveryAddress": {"addressDetail": {"city": "PRIVATE"}, "timeRange": {"from": ms(30, 23)}}, **changes,
    }


def test_everything_that_swiss_post_says() -> None:
    told = swiss_post.parcel_from(swiss(hasOpenImportPayment=True), set())
    assert (told.number, told.carrier, told.shop, told.stage) == (NUMBER, "swiss-post", "EXAMPLE SHOP AG", "in_transit")
    assert (told.expected, told.action, told.tells_all) == ("2026-12-31", "duties", False)  # midnight in Zurich
    told = swiss_post.parcel_from(swiss("WAITING_FOR_PICKUP", deliveryAddress={"pickupOffice": "Bern 1"}), set())
    assert (told.stage, told.pickup) == ("ready_for_pickup", "Bern 1")
    told = swiss_post.parcel_from(swiss("DELIVERED", summaryDescription="99.00.111122.22333344"), set())
    assert told.done and told.ended == "2026-12-29T12:00:00+00:00" and not told.shop and not told.expected
    assert swiss_post.parcel_from(swiss(userIsSender=True), set()) is None
    unknown: set[str] = set()
    assert swiss_post.parcel_from(swiss("NEW_CODE"), unknown).stage is None and unknown == {"NEW_CODE"}


def swiss_access(mock, refresh: str = "S2", **claims) -> None:
    mock.post(swiss_post.SERVICE.token, json={
        "access_token": "opaque", "refresh_token": refresh,
        "id_token": token(email="Test@Example.org", exp=ago(-1), **claims),
    })


async def test_adding_swiss_post(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    result = await begin(hass, entry, "swiss_post", {})
    result = await configure(result["flow_id"], {"link": "https://www.post.ch/"})
    assert result["errors"] == {"link": "swiss_post_link"}
    swiss_access(aioclient_mock)
    aioclient_mock.post(swiss_post.SERVICE.revoke)
    aioclient_mock.get(swiss_post.LIST, json={"inProgress": [], "completed": []})
    result = await configure(result["flow_id"], {"link": ended(result)})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "Swiss Post (test@example.org)")
    (sub,) = entry.subentries.values()
    assert sub.data["token"] == "S2" and len(sub.data["device"]) == 36
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_reading_swiss_post(hass, aioclient_mock) -> None:
    kept: list[str] = []
    account = swiss_post.SwissPost(SWISS, kept.append)
    swiss_access(aioclient_mock)
    aioclient_mock.get(swiss_post.LIST, json={"inProgress": [swiss()], "completed": [swiss("DELIVERED", mailpieceId="1")]})
    async with shop_session(hass) as session:
        assert [p.key for p in await account.async_read(session, {"1"}, NOW)] == [NUMBER]
        headers = aioclient_mock.mock_calls[-1][3]
        assert headers["Authorization"].startswith("Bearer x.") and headers["x-device-id"] == "D" and kept == ["S2"]
        # Several profiles: that of the person is chosen, then asked for.
        aioclient_mock.clear_requests()
        profiles = {"klpProfileVerification": {"profiles": [
            {"role": "ADMIN", "profileId": "company"}, {"role": "PRIVATE_USER", "profileId": "me"},
        ]}}
        aioclient_mock.get(swiss_post.LIST, status=403, headers={"x-problem-id": "KLP_SHOW_PROFILE_CHOOSER"}, json=profiles)
        with pytest.raises(ShopError, match="no profile"):
            await account.async_read(session, set(), NOW)
        assert aioclient_mock.mock_calls[-1][3]["x-klp-profile"] == "me" and len(aioclient_mock.mock_calls) == 2
        aioclient_mock.clear_requests()
        aioclient_mock.get(swiss_post.LIST, status=403, headers={"x-problem-id": "KLP_SHOW_GTC"})
        with pytest.raises(ShopError, match="terms") as refusal:
            await account.async_read(session, set(), NOW)
        assert not isinstance(refusal.value, ShopAuthError)  # signing in again would not help
        aioclient_mock.clear_requests()
        swiss_access(aioclient_mock)
        aioclient_mock.get(swiss_post.LIST, status=401)
        with pytest.raises(ShopAuthError):
            await account.async_read(session, set(), NOW)


async def test_swiss_post_with_its_site(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    """The account finds the parcel and says that duties are due, the site gives the steps."""
    fired = async_capture_events(hass, "parcel_butler_event")
    engine.answer = {"carrier": "swiss-post", "result": {"current_stage": "customs", "events": [
        {"time": "2026-12-29T10:00:00+01:00", "stage": "customs", "status_text": "At customs"},
    ]}}
    swiss_access(aioclient_mock)
    aioclient_mock.get(swiss_post.LIST, json={"inProgress": [swiss(hasOpenImportPayment=True)]})
    entry = await add(hass, inbox, new_entry, SWISS)
    await act(hass, "refresh")
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["shop"], parcel["stage"], parcel["action"]) == (NUMBER, "EXAMPLE SHOP AG", "customs", "duties")
    assert parcel["expected"] == "2026-12-31" and engine.asked
    assert [e.data["type"] for e in fired].count("action_needed") == 1
    assert entry.runtime_data.parcels


# --- Airmee ---


def order(*codes: str, **changes) -> dict:
    timeline = [{"courier_status": code, "time_of_event": str(ago(len(codes) - i))} for i, code in enumerate(codes)]
    return {
        "id": 200200, "sender_name": "Example Shop", "courier_status_formatted": "Out for delivery", "pin": "PRIVATE",
        "dropoff_earliest_time": str(ago(-1)), "dropoff_latest_time": str(ago(-3)), "new_timeline": timeline, **changes,
    }


def test_everything_that_airmee_says() -> None:
    told = airmee.parcel_from(order("REGISTERED", "PICKUP_CONFIRMED", "ON_WAY_TO_DROPOFF", "ON_WAY_TO_DROPOFF", "EDIT"), set())
    assert (told.number, told.shop, told.stage, told.status) == ("200200", "Example Shop", "out_for_delivery", "Out for delivery")
    assert [e["text"] for e in told.events] == ["On way to dropoff", "Pickup confirmed", "Registered"]
    assert told.expected == told.expected_until > told.expected_from and "PRIVATE" not in str(told)
    told = airmee.parcel_from(order("ON_WAY_TO_DROPOFF", "DROPOFF_CONFIRMED"), set())
    assert told.done and told.ended and not told.expected
    unknown: set[str] = set()
    assert airmee.parcel_from(order("ON_WAY_TO_DROPOFF", "NEW"), unknown).stage == "out_for_delivery" and unknown == {"NEW"}
    assert airmee.parcel_from({}, set()) is None


@pytest.mark.parametrize(("link", "number"), [
    ("https://tracking.airmee.com/#/track/am123456789/hash", "AM123456789"),
    ("https://tracking.airmee.com/#/shipment-track/AM123456789?startDate=1", "AM123456789"),
    ("https://tracking.airmee.com/#/track/Ab3-Ab3x", "200200"),  # a private link, not a number
])
def test_the_public_number_of_airmee(link, number) -> None:
    assert airmee.parcel_from(order("SCAN", tracking_url=link), set()).number == number


async def test_adding_airmee(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    result = await begin(hass, entry, "airmee", {"market": "se", "contact": "test@example.org"})
    assert result["errors"] == {"contact": "airmee_contact"} and not aioclient_mock.mock_calls
    aioclient_mock.post(f"{airmee.API}/register/sendOtp", status=503)
    result = await configure(result["flow_id"], {"market": "se", "contact": "070-000 00 00"})
    assert result["errors"] == {"base": "code_unreachable"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{airmee.API}/register/sendOtp", json={"temp_token": "T", "otp_hash_code": "H"})
    result = await configure(result["flow_id"], {"market": "se", "contact": "070-000 00 00"})
    assert aioclient_mock.mock_calls[0][2] == {"country_code": "+46", "phone_number": "700000000"}
    assert result["step_id"] == "airmee_code" and result["description_placeholders"]["contact"] == "+46700000000"
    aioclient_mock.post(f"{airmee.API}/register/verifyOtp", status=400)
    result = await configure(result["flow_id"], {"code": "0000"})
    assert result["errors"] == {"code": "code"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{airmee.API}/register/verifyOtp", json={"access_token": "A", "refresh_token": "R"})
    aioclient_mock.post(f"{airmee.API}/register/refreshToken", json={"access_token": "A", "refresh_token": "R"})
    aioclient_mock.get(f"{airmee.API}/deliveries", json=[])
    aioclient_mock.get(f"{airmee.API}/deliveries/completed", json=[])
    result = await configure(result["flow_id"], {"code": "12 34"})
    assert aioclient_mock.mock_calls[0][2]["otp_code"] == "1234" and aioclient_mock.mock_calls[0][3]["Authorization"] == "T"
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "Airmee (+46700000000)")
    (sub,) = entry.subentries.values()
    assert sub.data["token"] == "R" and sub.unique_id == "airmee:+46700000000"
    await hass.async_block_till_done(wait_background_tasks=True)
    # Signing in again: the number is already there.
    aioclient_mock.post(f"{airmee.API}/register/sendOtp", json={"temp_token": "T", "otp_hash_code": "H"})
    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await configure(result["flow_id"], {"market": "se", "contact": "+46700000000"})
    result = await configure(result["flow_id"], {"code": "1234"})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_reading_airmee(hass, engine, inbox, new_entry, aioclient_mock, freezer) -> None:
    freezer.move_to(NOW)  # far from midnight, that the hours of the delivery would cross
    aioclient_mock.post(f"{airmee.API}/register/refreshToken", json={"access_token": "A", "refresh_token": "A2"})
    aioclient_mock.get(f"{airmee.API}/deliveries", json=[order("PICKUP_CONFIRMED", "ON_WAY_TO_DROPOFF")])
    aioclient_mock.get(f"{airmee.API}/deliveries/completed", json=[])
    entry = await add(hass, inbox, new_entry, AIRMEE)
    (parcel,) = await parcels(hass)
    assert (parcel["carrier"], parcel["stage"], parcel["shop"]) == ("airmee", "out_for_delivery", "Example Shop")
    assert parcel["expected_from"] and len(parcel["events"]) == 2 and not engine.asked, "the account tells everything"
    (sub,) = [s for s in entry.subentries.values() if s.subentry_type == "carrier"]
    assert sub.data["token"] == "A2"
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{airmee.API}/register/refreshToken", status=401)
    async with shop_session(hass) as session:
        with pytest.raises(ShopAuthError):
            await airmee.Airmee(AIRMEE).async_read(session, set(), NOW)


# --- Instabox ---

LOCKER = {
    "name": "Example Store", "street": "Exempelgatan 1", "city": "Exempelstad", "postalCode": "000 00",
}


def locker(state: str = "Delivered", **changes) -> dict:
    return {
        "status": state, "timeZone": "Europe/Stockholm", "latestPickupDate": "2027-01-02T23:30:00Z", "eta": None,
        "consignment": {"type": "DELIVERY"}, "merchant": {"name": "Example Shop"}, "lockerAddress": LOCKER,
        "openHours": {"monday": {"open": "08:00", "close": "22:00"}}, "identificationAtLocker": {"code": "PRIVATE"}, **changes,
    }


def door(state: str = "OnRouteDelivery", **changes) -> dict:
    return {
        "status": {"state": state, "date": "2026-12-30T11:00:00Z"}, "timeZone": "Europe/Stockholm",
        "consignment": {"type": "DELIVERY", "start": "2026-12-30T13:00:00Z", "stop": "2026-12-30T15:00:00Z"},
        "eta": {"date": "2026-12-30T13:40:00Z", "remainingStopCount": 4}, "merchant": {"name": "Example Shop"}, **changes,
    }


def test_everything_that_instabox_says() -> None:
    told = instabox.parcel_from("Tok1", locker(), NOW, set())
    assert (told.number, told.stage, told.done, told.shop) == ("TOK1", "ready_for_pickup", False, "Example Shop")
    assert told.pickup == "Example Store, Exempelgatan 1, 000 00 Exempelstad" and told.pickup_until == "2027-01-03"
    assert told.hours["week"] == [[["08:00", "22:00"]], *[None] * 6] and "PRIVATE" not in str(told)
    assert instabox.parcel_from("T", locker("PickedUp"), NOW, set()).done
    told = instabox.parcel_from("T", door(), NOW, set())
    assert (told.stage, told.stops, told.expected) == ("out_for_delivery", 4, "2026-12-30T13:40:00+00:00")
    told = instabox.parcel_from("T", door("Collected", eta=None), NOW, set())
    assert (told.expected_from, told.expected_until) == ("2026-12-30T13:00:00+00:00", "2026-12-30T15:00:00+00:00")
    told = instabox.parcel_from("T", door("Delivered"), NOW, set())
    assert told.done and told.ended == "2026-12-30T11:00:00+00:00"
    assert instabox.parcel_from("T", locker(consignment={"type": "RETURN"}), NOW, set()) is None
    unknown: set[str] = set()
    assert instabox.parcel_from("T", door("New"), NOW, unknown).stage == "registered" and unknown == {"door New"}


async def test_adding_instabox(hass, engine, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    configure = hass.config_entries.subentries.async_configure
    aioclient_mock.post(f"{instabox.AUTH}/init", status=400, json={"error": {"code": "validation_failed", "message": "x"}})
    result = await begin(hass, entry, "instabox", {"market": "nl", "contact": "Test@Example.org"})
    assert result["errors"] == {"contact": "instabox_contact"}
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{instabox.AUTH}/init", json={"verificationId": "V"})
    result = await configure(result["flow_id"], {"market": "nl", "contact": "0612345678"})
    assert aioclient_mock.mock_calls[0][2] == {"input": "+31612345678", "channel": "sms"}
    assert not any("platform" in name for name in aioclient_mock.mock_calls[0][3]), "never passes for the app"
    aioclient_mock.post(f"{instabox.AUTH}/confirm", json={"verificationId": "V2"})
    aioclient_mock.post(f"{instabox.AUTH}/login", status=400, json={"error": {"message": "Email is required"}})
    result = await configure(result["flow_id"], {"code": "1234"})
    assert result["errors"] == {"base": "carrier_auth"} and "phone number" in result["description_placeholders"]["said"]
    aioclient_mock.clear_requests()
    instabox_answers(aioclient_mock)
    aioclient_mock.post(f"{instabox.AUTH}/confirm", json={"verificationId": "V2"})
    aioclient_mock.post(f"{instabox.AUTH}/login", json={"accessToken": "A", "refreshToken": "R"})
    result = await configure(result["flow_id"], {"code": "1234"})
    assert (result["type"], result["title"]) == (FlowResultType.CREATE_ENTRY, "Instabox (+31612345678)")
    asked = aioclient_mock.mock_calls[1][2]
    assert (asked["verificationId"], asked["locale"], asked["countryCode"]) == ("V2", "nl-NL", "NL")
    await hass.async_block_till_done(wait_background_tasks=True)


def instabox_answers(mock, active=(), inactive=()) -> None:
    mock.post(f"{instabox.AUTH}/refresh-token", json={
        "accessToken": "A", "refreshToken": "I2", "accessTokenExpiresAt": ago(-1) * 1000,
    })
    for which, listed in (("active", active), ("inactive", inactive)):
        mock.get(f"{instabox.API}/jwt/cards/{which}", json={
            "receiving": [{"meta": {"token": t}} for t in listed], "sending": [{"meta": {"token": "MINE"}}],
        })


async def test_reading_instabox(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    instabox_answers(aioclient_mock, ["LOCK1", "DOOR1"], ["OLD1"])
    aioclient_mock.get(f"{instabox.TRACKING}/box/LOCK1", json=locker())
    aioclient_mock.get(f"{instabox.TRACKING}/box/DOOR1", status=404)
    aioclient_mock.get(f"{instabox.TRACKING}/v3/orders/DOOR1", json={"status": "OK", "payload": {"conspectus": door()}})
    aioclient_mock.get(f"{instabox.TRACKING}/box/OLD1", status=404)
    aioclient_mock.get(f"{instabox.TRACKING}/v3/orders/OLD1", json={"status": "FAILED", "payload": None})
    await add(hass, inbox, new_entry, INSTABOX, mail("friend@example.org", "Hello", "Nothing here"))
    listed = {p["number"]: p for p in await parcels(hass)}
    assert set(listed) == {"LOCK1", "DOOR1"} and not engine.asked
    assert listed["DOOR1"]["stops"] == 4 and listed["LOCK1"]["stops"] is None
    assert listed["LOCK1"]["pickup_point"].startswith("Example Store") and listed["LOCK1"]["pickup_until"] == "2027-01-03"
    assert any(d["hours"] == ["08:00 - 22:00"] for d in listed["LOCK1"]["pickup_hours"])


@pytest.mark.parametrize(("name", "day"), [
    ("Europe/Stockholm", "2027-01-03"), ("Europe/London", "2027-01-02"), ("UTC", "2027-01-02"),
    ("", "2027-01-03"), ("Nowhere/Else", "2027-01-03"), ("../../etc/passwd", "2027-01-03"), (7, "2027-01-03"),
])
async def test_the_last_day_is_the_one_of_the_locker(name, day) -> None:
    """The name of the zone comes from Instabox: it is looked for outside of the event loop, and may mean nothing."""
    zone = await instabox._async_zone({"timeZone": name})
    assert instabox.parcel_from("T", locker(), NOW, set(), zone).pickup_until == day


@pytest.mark.parametrize(("text", "contact"), [
    ("070 000 00 00", "+46700000000"), ("0046 70 0000000", "+46700000000"), ("+45 12345678", "+4512345678"),
    (" Test@Example.org ", "test@example.org"), ("test@", ""), ("abc", ""), ("12", ""),
])
def test_where_to_send_the_code(text, contact) -> None:
    assert contact_in(text, "46") == contact
