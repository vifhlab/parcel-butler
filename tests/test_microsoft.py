"""The Outlook sign-in."""

import time
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.parcel_butler.microsoft import LINK_SCOPE, SCOPE, Code, Microsoft
from custom_components.parcel_butler.signin import SignInAuthError, SignInError

BASE = "https://login.microsoftonline.com/common/oauth2/v2.0"
MESSAGES = "https://graph.microsoft.com/v1.0/me/messages"
CODE = Code("ABC", "https://microsoft.com/devicelogin", "device", 0, 5)


@pytest.fixture
def microsoft(hass, aioclient_mock):
    return Microsoft(async_get_clientsession(hass), "client")


async def test_sign_in(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", json={"access_token": "a", "refresh_token": "r", "expires_in": 3600})
    token = await microsoft.wait(CODE)
    assert (token["access_token"], token["refresh_token"]) == ("a", "r")
    assert await microsoft.refresh(token) is token
    assert aioclient_mock.call_count == 1


async def test_declined(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", status=400, json={"error": "authorization_declined"})
    with pytest.raises(SignInError, match="microsoft_declined"):
        await microsoft.wait(CODE)


async def test_renewal_keeps_the_refresh_token(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", json={"access_token": "b"})
    token = await microsoft.refresh({"access_token": "a", "refresh_token": "r", "expires_at": time.time()})
    assert (token["access_token"], token["refresh_token"]) == ("b", "r")


@pytest.mark.parametrize(
    ("status", "error", "kind"), [(400, "invalid_grant", SignInAuthError), (503, "busy", SignInError)]
)
async def test_failed_renewal(microsoft, aioclient_mock, status, error, kind) -> None:
    aioclient_mock.post(f"{BASE}/token", status=status, json={"error": error})
    with pytest.raises(SignInError) as caught:
        await microsoft.refresh({"refresh_token": "r"})
    assert type(caught.value) is kind


async def test_one_code_for_each_permission(microsoft, aioclient_mock) -> None:
    answer = {"user_code": "ABC", "verification_uri": "https://microsoft.com/devicelogin", "device_code": "d"}
    aioclient_mock.post(f"{BASE}/devicecode", json=answer)
    for scope in (SCOPE, LINK_SCOPE):
        await microsoft.code(scope)
        assert aioclient_mock.mock_calls[-1][2]["scope"] == scope


async def test_refusal_is_logged_without_the_account(microsoft, aioclient_mock, caplog) -> None:
    text = "AADSTS70011: The scope is not valid for me@example.org"
    aioclient_mock.post(f"{BASE}/token", status=400, json={"error": "invalid_scope", "error_description": text})
    with pytest.raises(SignInError, match="microsoft_refused"):
        await microsoft.wait(CODE)
    assert "invalid_scope AADSTS70011" in caplog.text
    assert "me@example.org" not in caplog.text


@pytest.mark.parametrize(("found", "link"), [
    ([{"webLink": "https://outlook.live.com/owa/?ItemID=1"}], "https://outlook.live.com/owa/?ItemID=1"),
    ([{"webLink": "https://example.org/"}], ""),
    ([], ""),
])
async def test_address_of_a_mail(microsoft, aioclient_mock, found, link) -> None:
    aioclient_mock.get(MESSAGES, json={"value": found})
    assert await microsoft.link({"access_token": "a"}, "<it's+1@test>") == link
    _, url, _, headers = aioclient_mock.mock_calls[-1]
    assert url.query["$filter"] == "internetMessageId eq '<it''s+1@test>'"
    assert headers["Authorization"] == "Bearer a"


async def test_address_refused(microsoft, aioclient_mock) -> None:
    aioclient_mock.get(MESSAGES, status=403, json={})
    with pytest.raises(SignInError, match="403"):
        await microsoft.link({"access_token": "a"}, "<1@test>")


async def test_waits_for_the_code_to_be_entered(microsoft) -> None:
    """Asked to slow down, cut off, then told to go on: only the end counts."""
    answers = [
        (400, {"error": "slow_down"}), TimeoutError(), (400, {"error": "authorization_pending"}), (503, {}),
        (200, {"access_token": "a", "refresh_token": "r"}),
    ]
    with (
        patch.object(microsoft, "_post", AsyncMock(side_effect=answers)),
        patch("custom_components.parcel_butler.microsoft.asyncio.sleep") as sleep,
    ):
        assert (await microsoft.wait(CODE))["access_token"] == "a"
    assert [call.args[0] for call in sleep.call_args_list] == [CODE.interval] + [CODE.interval + 5] * 4


async def test_code_never_entered(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", status=400, json={"error": "expired_token"})
    with pytest.raises(SignInError, match="microsoft_expired"):
        await microsoft.wait(CODE)


async def test_microsoft_out_of_reach(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", exc=TimeoutError())
    aioclient_mock.get(MESSAGES, exc=TimeoutError())
    for asked in (microsoft.refresh({"refresh_token": "r"}), microsoft.link({"access_token": "a"}, "<1@test>")):
        with pytest.raises(SignInError, match="microsoft_unreachable") as caught:
            await asked
        assert type(caught.value) is SignInError
