"""DHL's page, read in the browser app when DHL refuses the engine. Numbers and people are invented."""

import re
from unittest.mock import patch

from aiohttp import ClientError
import pytest

from custom_components.parcel_butler import dhl
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import EngineError
from custom_components.parcel_butler.engine_app import App

from .test_integration import act, parcels

NUMBER = "00340430000000000000"
BROWSER = "http://browser:8191"


def shown(*texts, **page):
    """What the page shows, the latest first."""
    steps = [
        {"time": f"2026-12-{28 - i}T10:00:00+01:00", "shown": "", "texts": ["Bonn", text]} for i, text in enumerate(texts)
    ]
    return {"same": True, "dates": len(steps) + 1, "steps": steps, "around": ["ul.a/li/time"], **page}


def browser(mock, *, opened=None, again=None, status=200):
    """The browser app: what the page heard from DHL, then what it shows."""
    heard = {"capturedResponses": [{"url": "https://www.dhl.de/int-verfolgen/data/search?x=1", "status": 200, "body": None,
                                    "headers": {"content-type": "application/json;charset=UTF-8"}}]}
    mock.post(f"{BROWSER}/sessions", json={"id": "x"}, status=201)
    mock.post(f"{BROWSER}/scrape", json=heard if opened is None else opened, status=status)
    mock.post(re.compile("/eval$"), json={"value": again})
    mock.delete(re.compile(f"{BROWSER}/sessions/.+"), json={"status": "ok"})


def calls(mock):
    return [(method, url.path.split("/")[-1] if method == "POST" else "") for method, url, *_ in mock.mock_calls]


@pytest.mark.parametrize(
    ("text", "stage"),
    [
        ("The instruction data for this shipment have been provided by the sender to DHL electronically", "registered"),
        ("The shipment has been processed in the parcel center", "in_transit"),
        ("The shipment has been loaded onto the delivery vehicle", "out_for_delivery"),
        ("Die Sendung wurde in das Zustellfahrzeug geladen.", "out_for_delivery"),
        ("The shipment is ready for pick-up at the Packstation", "ready_for_pickup"),
        ("Die Sendung liegt in der Filiale zur Abholung bereit.", "ready_for_pickup"),
        ("Available for pickup shortly", "in_transit"),
        ("The shipment will be delivered tomorrow", "in_transit"),
        ("Die Sendung wird voraussichtlich morgen zugestellt.", "in_transit"),
        ("The shipment could not be delivered", "failed_attempt"),
        ("Die Sendung konnte nicht zugestellt werden.", "failed_attempt"),
        ("Unfortunately delivery of the shipment was not possible. The shipment is returned to the sender.", "exception"),
        ("The recipient could not be found at the address on the shipment.", "failed_attempt"),
        ("The shipment has been delivered to the sender", "in_transit"),
        ("The shipment has been delivered to the retail outlet", "in_transit"),
        ("The shipment has been successfully delivered", "delivered"),
        ("Die Sendung wurde erfolgreich zugestellt.", "delivered"),
        ("Abholung aus Packstation", "delivered"),
        ("The shipment has been handed over to customs", "customs"),
        ("The shipment has been cleared by customs", "in_transit"),
    ],
)
def test_stages(text, stage) -> None:
    result = dhl.parse(shown(text, "First scan"))["result"]
    assert (result["current_stage"], result["last_status_text"]) == (stage, text)


def test_what_is_kept() -> None:
    page = shown("The shipment has been delivered", "Posted at the retail outlet")
    page["steps"][1].update(time="", shown="Mon, 21.12.2026, 08:05", texts=["Posted at the retail outlet"])
    page["steps"].append({"time": "", "shown": "12/11/2026", "texts": ["Announced"]})  # which month?
    page["steps"].append({"time": "2026-12-01", "shown": "", "texts": ["10:00", "-"]})
    data = dhl.parse({**page, "steps": page["steps"][::-1]})
    assert data["result"]["events"] == [
        {"time": "2026-12-28T10:00:00+01:00", "description": "The shipment has been delivered", "location": "Bonn", "stage": "delivered"},
        {"time": "2026-12-21T08:05:00+01:00", "description": "Posted at the retail outlet", "location": "", "stage": "in_transit"},
    ]


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("12/28/2026, 1:05 PM", "12/11/2026", ["2026-12-28T13:05:00+01:00", "2026-12-11T00:00:00+01:00"]),
        ("28/12/2026 13:05", "12/11/2026", ["2026-12-28T13:05:00+01:00", "2026-11-12T00:00:00+01:00"]),
    ],
)
def test_dates_as_shown(first, second, expected) -> None:
    steps = [{"time": "", "shown": text, "texts": ["Processed"]} for text in (first, second)]
    events = dhl.parse({"same": True, "steps": steps})["result"]["events"]
    assert [e["time"] for e in events] == expected


def test_dates_that_cannot_be_read() -> None:
    with pytest.raises(EngineError) as raised:
        dhl.parse({"same": True, "dates": 1, "steps": [{"time": None, "shown": "Mon, 12/11/2026 10:00", "texts": ["Jane"]}]})
    assert raised.value.reason == "browser_answer: same number, 1 dates aaa, 00/00/0000 00.00"


@pytest.mark.parametrize(
    ("page", "reason"),
    [
        (shown("Posted", same=False), "browser_answer: no number, 2 dates ul.a/li/time"),
        (shown(), "browser_answer: same number, 1 dates ul.a/li/time"),
        (None, "browser_answer: no number, 0 dates"),
        ({"around": ["p.x:<Jane>/time"], "same": True}, "browser_answer: same number, 0 dates p.xJane/time"),
    ],
)
def test_no_tracking(page, reason) -> None:
    with pytest.raises(EngineError) as raised:
        dhl.parse(page)
    assert raised.value.reason == reason


@pytest.fixture
async def refused(hass, engine, aioclient_mock, new_entry):
    """DHL refused the engine, and the browser app runs."""
    look = {
        "engine": App("engine", "9", True, "http://engine", {"postal_union": True, "browser_url": BROWSER}),
        "browser": App("browser", "9", True, BROWSER, {}),
    }
    with patch("custom_components.parcel_butler.engine_app.async_look", return_value=look):
        entry = await new_entry(data={"engine_app": True})
    engine.answer = EngineError("challenge")
    entry.runtime_data.carriers["dhl"] = {"name": "DHL", "color": "", "url": ""}
    return entry


@pytest.mark.parametrize("opened", [None, {}], ids=["heard", "slow"])
async def test_the_page_answers(hass, refused, aioclient_mock, opened) -> None:
    browser(aioclient_mock, opened=opened, again=shown("Loaded into the delivery vehicle", "Posted"))
    await act(hass, "add_parcel", number=NUMBER, carrier="dhl")
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["error"]) == ("out_for_delivery", "")
    assert calls(aioclient_mock) == [("POST", "sessions"), ("POST", "scrape"), ("POST", "eval"), ("DELETE", "")]
    tab, opened, asked = (call[2] for call in aioclient_mock.mock_calls[:3])
    assert opened["url"] == f"https://www.dhl.de/en/privatkunden/dhl-sendungsverfolgung.html?piececode={NUMBER}"
    assert (opened["sessionId"], opened["solveEmbeddedCaptchas"]) == (tab["id"], False)
    assert f'"{NUMBER}"' in asked["expression"]


@pytest.mark.parametrize(
    ("reply", "reason", "asked_again"),
    [
        ({"opened": {"capturedResponses": [{"status": 403}]}}, "browser_refused", False),
        (
            {"opened": {}, "again": {"title": "Access Denied 12", "dates": 0}},
            "browser_silent: no number, 0 dates Access Denied", True,
        ),
        ({"opened": {"error": "Max tier reached without success"}, "status": 500}, "browser_page", False),
        (
            {"opened": {"capturedResponses": [{"status": 200, "headers": {"content-type": "text/html; charset=utf-8"}}]}},
            "browser_refused: text/html", False,
        ),
        ({"again": {"same": True, "dates": 0}}, "browser_answer: same number, 0 dates", True),
    ],
)
async def test_the_page_is_refused_too(hass, refused, aioclient_mock, reply, reason, asked_again) -> None:
    browser(aioclient_mock, **reply)
    await act(hass, "add_parcel", number=NUMBER, carrier="dhl")
    (parcel,) = (await async_get_config_entry_diagnostics(hass, refused))["parcels"]
    assert (parcel["error"], parcel["reason"]) == ("carrier_unavailable", reason)
    # The tab is always closed, and nothing is asked again after a refusal.
    assert calls(aioclient_mock)[-1][0] == "DELETE"
    assert (("POST", "eval") in calls(aioclient_mock)) is asked_again


async def test_no_browser_at_that_address(hass, refused, aioclient_mock) -> None:
    aioclient_mock.post(f"{BROWSER}/sessions", exc=ClientError())
    await act(hass, "add_parcel", number=NUMBER, carrier="dhl")
    (parcel,) = (await async_get_config_entry_diagnostics(hass, refused))["parcels"]
    assert parcel["reason"] == "browser_unreachable"


async def test_only_when_dhl_refuses_and_with_the_browser(hass, engine, refused, aioclient_mock) -> None:
    engine.answer = EngineError("rate_limited")
    await act(hass, "add_parcel", number=NUMBER, carrier="dhl")
    engine.answer = EngineError("challenge")
    await act(hass, "add_parcel", number="1Z999AA10123456784")
    refused.runtime_data.browser_url = ""
    await refused.runtime_data.async_retry()
    assert aioclient_mock.call_count == 0
