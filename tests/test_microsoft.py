"""The Outlook sign-in."""

import time

import pytest

from custom_components.parcel_butler.microsoft import LINK_SCOPE, SCOPE, SIGN_IN_SCOPE, Code, Microsoft
from custom_components.parcel_butler.signin import SignInAuthError, SignInError
from homeassistant.helpers.aiohttp_client import async_get_clientsession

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


async def test_both_permissions_are_asked_at_once(microsoft, aioclient_mock) -> None:
    assert SIGN_IN_SCOPE.split() == [SCOPE.split()[0], *LINK_SCOPE.split()]
    answer = {"user_code": "ABC", "verification_uri": "https://microsoft.com/devicelogin", "device_code": "d"}
    aioclient_mock.post(f"{BASE}/devicecode", json=answer)
    await microsoft.code()
    assert aioclient_mock.mock_calls[-1][2]["scope"] == SIGN_IN_SCOPE


async def test_a_token_for_something_else_is_exchanged(microsoft, aioclient_mock) -> None:
    aioclient_mock.post(f"{BASE}/token", json={"access_token": "a", "refresh_token": "r", "scope": "Mail.ReadBasic"})
    await microsoft.wait(CODE)
    assert aioclient_mock.mock_calls[-1][2]["scope"] == SCOPE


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
