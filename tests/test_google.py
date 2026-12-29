"""The Gmail sign-in with the user's own key."""

import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from yarl import URL

from custom_components.parcel_butler.const import MICROSOFT_CLIENT_ID
from custom_components.parcel_butler.google import SCOPE, TOKEN_URL, Google
from custom_components.parcel_butler.mail.imap import MailAuthError, MailFolderError
from custom_components.parcel_butler.microsoft import LINK_SCOPE, SCOPE as MAIL_SCOPE
from custom_components.parcel_butler.signin import SignInAuthError, SignInError
from homeassistant.components.http import KEY_HASS
from homeassistant.data_entry_flow import FlowResultType, UnknownFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2AuthorizeCallbackView

from .conftest import MAILBOX
from .test_config_flow import FLOW, add_mailbox

CLIENT = "123-abc.apps.googleusercontent.com"
ANSWER = {"email": "Test@Example.org", "client_id": CLIENT, "client_secret": "secret"}
MICROSOFT = "https://login.microsoftonline.com/common/oauth2/v2.0"
TOKEN = {"access_token": "a", "refresh_token": "r", "expires_in": 3600}


@pytest.fixture
def browser(hass, engine, inbox):
    """Comes back from Google's page, to the address Home Assistant gave."""

    async def back(result, **answer):
        url = URL(result["url"])
        assert (url.host, url.query["scope"], url.query["access_type"]) == ("accounts.google.com", SCOPE, "offline")
        request = SimpleNamespace(app={KEY_HASS: hass}, query={"state": url.query["state"], **answer})
        assert (await OAuth2AuthorizeCallbackView().get(request)).status == 200
        return url

    return back


async def configure(hass, result, answer=None):
    return await hass.config_entries.subentries.async_configure(result["flow_id"], answer)


async def test_sign_in(hass, browser, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    aioclient_mock.post(TOKEN_URL, json=TOKEN)
    result = await add_mailbox(hass, entry, "gmail", "google")
    redirect = result["description_placeholders"]["redirect"]
    result = await configure(hass, result, dict(ANSWER))
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    url = await browser(result, code="the-code")
    assert (url.query["login_hint"], url.query["redirect_uri"]) == ("test@example.org", redirect)
    with patch(f"{FLOW}.check") as check:
        result = await configure(hass, result)
    assert check.call_args.args[0].access_token == "a"
    assert result["type"] is FlowResultType.CREATE_ENTRY
    sent = aioclient_mock.mock_calls[-1][2]
    assert (sent["code"], sent["redirect_uri"], sent["client_secret"]) == ("the-code", redirect, "secret")
    (box,) = entry.subentries.values()
    assert (box.title, box.data["token"]["refresh_token"], box.data["folders"]) == ("test@example.org", "r", ["INBOX"])
    assert not hass.config_entries.flow.async_progress()
    await hass.async_block_till_done(wait_background_tasks=True)

    # The key serves again for a second mailbox.
    result = await add_mailbox(hass, entry, "gmail", "google")
    result = await configure(hass, result, {"email": "other@example.org", "client_id": CLIENT})
    assert result["type"] is FlowResultType.EXTERNAL_STEP


async def test_back_to_an_app_password(hass, engine, inbox, new_entry) -> None:
    signed_in = {
        **{k: v for k, v in MAILBOX.items() if k != "password"}, "client_id": CLIENT, "client_secret": "secret",
        "token": {"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}, "signed_in": 1,
    }
    entry = await new_entry(signed_in)
    (box,) = entry.subentries.values()
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "mailbox"), context={"source": "reconfigure", "subentry_id": box.subentry_id}
    )
    result = await configure(hass, result, {"next_step_id": "app_password"})
    with patch(f"{FLOW}.check"):
        result = await configure(hass, result, {"email": MAILBOX["email"], "password": "x", "folders": ["INBOX"]})
    assert result["reason"] == "reconfigure_successful"
    (box,) = entry.subentries.values()
    assert box.data["password"] == "x"
    assert not {"token", "client_id", "client_secret", "signed_in"} & box.data.keys()
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(
    ("answer", "status", "reason"),
    [
        ({"error": "access_denied"}, 200, "google_declined"),
        ({"code": "c"}, 400, "google_refused"),
        ({"code": "c"}, 503, "google_unreachable"),
        ({"code": "c"}, 200, "google_mail_auth"),
    ],
)
async def test_failed_sign_in(hass, browser, new_entry, aioclient_mock, answer, status, reason) -> None:
    entry = await new_entry()
    aioclient_mock.post(TOKEN_URL, status=status, json=TOKEN if status == 200 else {"error": "invalid_client"})
    result = await configure(hass, await add_mailbox(hass, entry, "gmail", "google"), dict(ANSWER))
    await browser(result, **answer)
    with patch(f"{FLOW}.check", side_effect=MailAuthError()):
        result = await configure(hass, result)
    assert result["reason"] == reason


async def test_a_missing_folder_is_picked_without_signing_in_again(hass, browser, new_entry, aioclient_mock) -> None:
    entry = await new_entry()
    aioclient_mock.post(TOKEN_URL, json=TOKEN)
    result = await configure(hass, await add_mailbox(hass, entry, "gmail", "google"), {**ANSWER, "folders": ["x"]})
    await browser(result, code="c")
    with patch(f"{FLOW}.check", side_effect=MailFolderError("x", ["INBOX", "Parcels"])):
        result = await configure(hass, result)
    assert (result["step_id"], result["errors"]) == ("folders", {"folders": "mail_folder"})
    (field,) = result["data_schema"].schema
    assert result["data_schema"].schema[field].config["options"] == ["INBOX", "Parcels"]
    with patch(f"{FLOW}.check"):
        result = await configure(hass, result, {"folders": ["Parcels"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (box,) = entry.subentries.values()
    assert (box.data["folders"], box.data["token"]["refresh_token"]) == (["Parcels"], "r")
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_wrong_key_is_refused_before_google(hass, engine, inbox, new_entry) -> None:
    result = await add_mailbox(hass, await new_entry(), "gmail", "google")
    result = await configure(hass, result, {"email": "test@example.org", "client_id": "123"})
    assert result["errors"] == {"client_id": "invalid_google_id", "client_secret": "google_secret_missing"}


async def test_a_closed_window(hass, browser, new_entry) -> None:
    """Nothing is left waiting, and a late answer does no harm."""
    result = await configure(hass, await add_mailbox(hass, await new_entry(), "gmail", "google"), dict(ANSWER))
    (relay,) = hass.config_entries.flow.async_progress()
    hass.config_entries.subentries.async_abort(result["flow_id"])
    assert not hass.config_entries.flow.async_progress()
    with pytest.raises(UnknownFlow):
        await hass.config_entries.flow.async_configure(relay["flow_id"], {"code": "c"})


async def test_renewal(hass, aioclient_mock) -> None:
    google = Google(async_get_clientsession(hass), CLIENT, "secret")
    aioclient_mock.post(TOKEN_URL, json={"access_token": "b"})
    token = await google.refresh({"access_token": "a", "refresh_token": "r", "expires_at": time.time()})
    assert (token["access_token"], token["refresh_token"]) == ("b", "r")
    assert await google.refresh(token) is token
    for status, error, kind in ((400, "invalid_grant", SignInAuthError), (503, "busy", SignInError)):
        aioclient_mock.clear_requests()
        aioclient_mock.post(TOKEN_URL, status=status, json={"error": error})
        with pytest.raises(SignInError) as caught:
            await google.refresh({"refresh_token": "r"})
        assert type(caught.value) is kind


async def test_the_manager_renews_the_token(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    aioclient_mock.post(TOKEN_URL, json={"access_token": "new"})
    box = {**MAILBOX, "client_id": CLIENT, "client_secret": "s", "token": {"refresh_token": "r", "expires_at": 0}}
    entry = await new_entry(box)
    (saved,) = entry.subentries.values()
    assert saved.data["token"]["access_token"] == "new"
    assert inbox.call_args.args[0].access_token == "new"


@pytest.fixture
async def outlook(hass, engine, inbox, new_entry, aioclient_mock):
    """Adds an Outlook mailbox with Parcel Butler's key, up to the question about the links."""
    code = {"user_code": "ABC", "verification_uri": "https://microsoft.com/devicelogin", "device_code": "d", "interval": 0}
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=code)
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    entry = await new_entry()
    result = await add_mailbox(hass, entry, "outlook")
    assert result["step_id"] == "microsoft_shared"
    with patch(f"{FLOW}.check") as check:
        result = await code_entered(hass, await configure(hass, result, {"email": "test@example.org"}))
        assert result["step_id"] == "microsoft_links"
        yield entry, result, check
        await hass.async_block_till_done(wait_background_tasks=True)


async def code_entered(hass, result):
    await hass.async_block_till_done()
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        result = await configure(hass, result)
    return result


async def test_microsoft_without_the_links(hass, outlook) -> None:
    entry, result, _ = outlook
    result = await configure(hass, result, {"next_step_id": "microsoft_no_links"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (box,) = entry.subentries.values()
    assert (box.data["client_id"], box.data["tenant"]) == (MICROSOFT_CLIENT_ID, "common")
    assert box.data["token"]["refresh_token"] == "r"


async def test_microsoft_with_the_links(hass, outlook, aioclient_mock) -> None:
    entry, result, _ = outlook
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json={
        "user_code": "DEF", "verification_uri": "https://microsoft.com/devicelogin", "device_code": "d", "interval": 0,
    })
    aioclient_mock.post(f"{MICROSOFT}/token", json={**TOKEN, "refresh_token": "both"})
    result = await code_entered(hass, await configure(hass, result, {"next_step_id": "microsoft_allow_links"}))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (box,) = entry.subentries.values()
    assert box.data["token"]["refresh_token"] == "both"
    scopes = [call[2]["scope"] for call in aioclient_mock.mock_calls if "scope" in call[2]]
    assert scopes[:2] == [LINK_SCOPE, MAIL_SCOPE]


async def test_microsoft_links_refused(hass, outlook, aioclient_mock) -> None:
    """Refused, or entered with another account: the mailbox is still added."""
    entry, result, check = outlook
    check.side_effect = MailAuthError("another account")
    result = await code_entered(hass, await configure(hass, result, {"next_step_id": "microsoft_allow_links"}))
    assert result["step_id"] == "microsoft_links_failed"
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{MICROSOFT}/devicecode", status=400, json={})
    result = await configure(hass, result, {"next_step_id": "microsoft_allow_links"})
    assert result["step_id"] == "microsoft_links_failed"
    result = await configure(hass, result, {"next_step_id": "microsoft_no_links"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.subentries) == 1
