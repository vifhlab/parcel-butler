"""DHL's page, read in the browser app when DHL refuses the engine. Numbers and people are invented."""

import json
import re
from unittest.mock import patch

from aiohttp import ClientError
import pytest

from custom_components.parcel_butler import dhl
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import EngineError, NotFound

from .test_integration import act, parcels

NUMBER = "00340430000000000000"
BROWSER = "http://browser:8191"


def answer(*events, delivered=False, back=False, **shipment):
    return {"sendungen": [{
        "id": NUMBER,
        "sendungsdetails": {
            "istZugestellt": delivered, "ruecksendung": back,
            "zustellung": {"zustellzeitfensterVon": "2026-12-30T09:00:00+01:00"},
            "panEmpfaenger": {"name": "Jane Example"},
            "sendungsverlauf": {
                "status": "On its way",
                "events": [{"datum": f"2026-12-2{i}T10:00:00+01:00", "status": text, "ort": "Bonn"} for i, text in enumerate(events)],
            },
        },
        **shipment,
    }]}


def browser(mock, *, opened=None, again=None, status=200):
    """The browser app: what the page heard from DHL, then what it got by asking again."""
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
        ("The shipment is returned to the sender", "exception"),
        ("The shipment has been handed over to customs", "customs"),
        ("The shipment has been cleared by customs", "in_transit"),
    ],
)
def test_stages(text, stage) -> None:
    result = dhl.parse(answer("First scan", text), NUMBER)["result"]
    assert (result["current_stage"], result["events"][0]["description"]) == (stage, text)


def test_what_is_kept() -> None:
    data = dhl.parse(answer("Posted", "Delivered <b>today</b>", delivered=True), NUMBER)
    assert data["carrier"] == "dhl"
    result = data["result"]
    assert (result["current_stage"], result["expected_delivery"]) == ("delivered", "2026-12-30")
    assert result["events"][0] == {
        "time": "2026-12-21T10:00:00+01:00", "description": "Delivered today", "location": "Bonn", "stage": "delivered",
    }
    assert "Jane" not in json.dumps(data)
    assert dhl.parse(answer("Back", delivered=True, back=True), NUMBER)["result"]["current_stage"] == "returned"


@pytest.mark.parametrize(
    ("body", "error", "reason"),
    [
        (answer(), NotFound, "not_found"),
        (answer(plzBenoetigt=True), EngineError, "browser_postcode"),
        ({"rateLimited": True}, EngineError, "browser_limited"),
        ({"sendungen": []}, EngineError, "browser_answer: 0 shipments, sendungen"),
        (
            {"sendungen": [{"id": "OTHER", "plzBenoetigt": True, "1 Example St": "Jane"}]}, EngineError,
            "browser_answer: 1 shipments, sendungen id plzBenoetigt=true",
        ),
        ({"message": "Jane Example"}, EngineError, "browser_answer: no shipments, message"),
        ([], EngineError, "browser_answer: list"),
    ],
)
def test_no_tracking(body, error, reason) -> None:
    with pytest.raises(error) as raised:
        dhl.parse(body, NUMBER)
    assert raised.value.reason == reason


@pytest.mark.parametrize("number", ["340430000000000000", "0034 0430 0000 0000 0000"])
def test_the_same_number_written_otherwise(number) -> None:
    assert dhl.parse(answer("Posted"), number)["result"]["events"]


@pytest.fixture
async def refused(hass, engine, aioclient_mock, new_entry):
    """DHL refused the engine, and the browser app runs."""
    with (
        patch("custom_components.parcel_butler.engine_app.async_ensure"),
        patch("custom_components.parcel_butler.engine_app.async_browser_url", return_value=BROWSER),
    ):
        entry = await new_entry(data={"engine_app": True}, browser=True)
    engine.answer = EngineError("challenge")
    entry.runtime_data.carriers["dhl"] = {"name": "DHL", "color": "", "url": ""}
    return entry


async def test_the_page_answers(hass, refused, aioclient_mock) -> None:
    browser(aioclient_mock, again={"status": 200, "body": json.dumps(answer("Posted", "Loaded onto the delivery vehicle"))})
    await act(hass, "add_parcel", number=NUMBER, carrier="dhl")
    (parcel,) = await parcels(hass)
    assert (parcel["stage"], parcel["error"]) == ("out_for_delivery", "")
    assert calls(aioclient_mock) == [("POST", "sessions"), ("POST", "scrape"), ("POST", "eval"), ("DELETE", "")]
    tab, opened, asked = (call[2] for call in aioclient_mock.mock_calls[:3])
    assert opened["url"] == f"https://www.dhl.de/en/privatkunden/dhl-sendungsverfolgung.html?piececode={NUMBER}"
    assert (opened["sessionId"], opened["solveEmbeddedCaptchas"]) == (tab["id"], False)
    assert '"https://www.dhl.de/int-verfolgen/data/search?x=1"' in asked["expression"]


@pytest.mark.parametrize(
    ("reply", "reason", "asked_again"),
    [
        ({"opened": {"capturedResponses": [{"status": 403}]}}, "browser_refused", False),
        ({"opened": {}}, "browser_silent", False),
        ({"opened": {"error": "Max tier reached without success"}, "status": 500}, "browser_page", False),
        (
            {"opened": {"capturedResponses": [{"status": 200, "headers": {"content-type": "text/html; charset=utf-8"}}]}},
            "browser_refused: text/html", False,
        ),
        ({"again": {"status": 403, "body": ""}}, "browser_refused: again", True),
        (
            {"again": {"status": 200, "type": "text/html", "body": "", "token": True, "dates": 2, "around": ["ul.a/li/b:c"]}},
            "browser_refused: again, text/html, token, 2 dates ul.a/li/bc", True,
        ),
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
