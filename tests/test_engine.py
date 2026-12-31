"""The engine's answers, as documented by its API, become results or precise errors."""

import pytest

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.parcel_butler.engine import (
    Engine,
    EngineAuthError,
    EngineError,
    EngineUnreachable,
    InputRequired,
    InvalidNumber,
    NotFound,
)

URL = "http://engine:8080"


@pytest.fixture
def client(hass, aioclient_mock):
    return Engine(async_get_clientsession(hass), f"{URL}/", "token")


async def test_request(client, aioclient_mock) -> None:
    aioclient_mock.post(f"{URL}/v1/track", json={"carrier": "ups", "result": {}})
    assert (await client.track("1Z1", "ups", "fr", {"postcode": "75001", "phoneDigits": ""}))["carrier"] == "ups"
    _, _, body, headers = aioclient_mock.mock_calls[0]
    assert body == {"number": "1Z1", "carrier": "ups", "language": "fr", "budgetMs": 90000, "postcode": "75001"}
    assert headers["Authorization"] == "Bearer token"


@pytest.mark.parametrize(
    ("status", "answer", "error"),
    [
        (401, {}, EngineAuthError),
        (400, {"error": "x", "field": "postcode"}, InputRequired),
        (502, {"hint": {"kind": "input_required", "field": "postcode"}}, InputRequired),
        (400, {"error": "Invalid number"}, InvalidNumber),
        (404, {"error": "x"}, NotFound),
        (502, {"hint": {"kind": "challenge", "retryAfterMs": 60000}}, EngineError),
    ],
)
async def test_errors(client, aioclient_mock, status, answer, error) -> None:
    aioclient_mock.post(f"{URL}/v1/track", status=status, json=answer)
    with pytest.raises(error) as caught:
        await client.track("1Z1", None, "en", {})
    assert type(caught.value) is error
    if status == 502 and error is EngineError:
        assert (caught.value.reason, caught.value.retry) == ("challenge", 60)


async def test_unreachable(client, aioclient_mock) -> None:
    aioclient_mock.get(f"{URL}/health", exc=TimeoutError())
    with pytest.raises(EngineUnreachable):
        await client.check()


async def test_not_an_engine(client, aioclient_mock) -> None:
    aioclient_mock.get(f"{URL}/health", text="<html>")
    with pytest.raises(EngineUnreachable):
        await client.check()


async def test_detection(client, aioclient_mock) -> None:
    aioclient_mock.post(
        f"{URL}/v1/detect", json={"trackingNumber": "1Z1", "carrier": "unknown", "confidence": "low", "candidates": ["ups"]}
    )
    seen = await client.detect("1Z1")
    assert (seen.number, seen.carrier, seen.sure, seen.candidates) == ("1Z1", None, False, ("ups",))
