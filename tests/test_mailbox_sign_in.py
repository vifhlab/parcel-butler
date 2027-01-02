"""Adding an Outlook mailbox, and what becomes of a Gmail one that was signed in with Google."""

import time
from unittest.mock import patch

import pytest

from homeassistant.data_entry_flow import FlowResultType

from custom_components.parcel_butler.const import MICROSOFT_CLIENT_ID
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError, MailFolderError
from custom_components.parcel_butler.microsoft import LINK_SCOPE, SCOPE as MAIL_SCOPE

from .conftest import MAILBOX, asked_again
from .test_config_flow import FLOW, add_mailbox

CLIENT = "123-abc.apps.googleusercontent.com"
MICROSOFT = "https://login.microsoftonline.com/common/oauth2/v2.0"
TOKEN = {"access_token": "a", "refresh_token": "r", "expires_in": 3600}
CODE = {"user_code": "ABC", "verification_uri": "https://microsoft.com/devicelogin", "device_code": "d", "interval": 0}


def offered(result) -> list[str]:
    """The folders in the list."""
    (field,) = result["data_schema"].schema
    return result["data_schema"].schema[field].config["options"]


async def configure(hass, result, answer=None):
    return await hass.config_entries.subentries.async_configure(result["flow_id"], answer)


async def test_a_mailbox_signed_in_with_google_asks_for_an_app_password(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    """Up to 0.1.0-beta.17, Gmail could be signed in with Google."""
    signed_in = {
        **{k: v for k, v in MAILBOX.items() if k != "password"}, "client_id": CLIENT, "client_secret": "secret",
        "token": {"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600}, "signed_in": 1,
    }
    entry = await new_entry(signed_in)
    (box,) = entry.subentries.values()
    assert asked_again(entry) == ["Gmail"]
    assert not inbox.called
    assert not aioclient_mock.mock_calls
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "mailbox"), context={"source": "reconfigure", "subentry_id": box.subentry_id}
    )
    assert result["step_id"] == "app_password"
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        result = await configure(hass, result, {"email": MAILBOX["email"], "password": "x"})
        result = await configure(hass, result, {"folders": ["INBOX"]})
    assert result["reason"] == "reconfigure_successful"
    (box,) = entry.subentries.values()
    assert box.data["password"] == "x"
    assert not {"token", "client_id", "client_secret", "signed_in"} & box.data.keys()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert inbox.call_args.args[0].password == "x"
    assert not asked_again(entry)


@pytest.fixture
async def outlook(hass, engine, inbox, new_entry, aioclient_mock):
    """Adds an Outlook mailbox with Parcel Butler's key, up to the question about the links."""
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=CODE)
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    entry = await new_entry()
    result = await add_mailbox(hass, entry, "outlook")
    assert result["step_id"] == "microsoft_shared"
    with patch(f"{FLOW}.check", return_value=["INBOX", "Parcels"]) as check:
        result = await code_entered(hass, await configure(hass, result, {"email": "test@example.org"}))
        assert (result["step_id"], result["errors"], offered(result)) == ("folders", {}, ["INBOX", "Parcels"])
        result = await configure(hass, result, {"folders": ["Parcels"]})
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
    assert (box.data["token"]["refresh_token"], box.data["folders"]) == ("r", ["Parcels"])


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


async def test_a_missing_folder_is_picked_without_signing_in_again(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=CODE)
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    entry = await new_entry()
    result = await add_mailbox(hass, entry, "outlook")
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        result = await code_entered(hass, await configure(hass, result, {"email": "test@example.org"}))
    with patch(f"{FLOW}.check", side_effect=MailFolderError("x", ["INBOX", "Parcels"])):
        result = await configure(hass, result, {"folders": ["x"]})
    assert (result["step_id"], result["errors"]) == ("folders", {"folders": "mail_folder"})
    assert offered(result) == ["INBOX", "Parcels"]
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        result = await configure(hass, result, {"folders": ["Parcels"]})
    result = await configure(hass, result, {"next_step_id": "microsoft_no_links"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (box,) = entry.subentries.values()
    assert (box.data["folders"], box.data["token"]["refresh_token"]) == (["Parcels"], "r")
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize("failure", [MailAuthError(), MailError()])
async def test_a_mailbox_that_cannot_be_read(hass, engine, inbox, new_entry, aioclient_mock, failure) -> None:
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=CODE)
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    result = await add_mailbox(hass, await new_entry(), "outlook")
    with patch(f"{FLOW}.check", side_effect=failure):
        result = await code_entered(hass, await configure(hass, result, {"email": "test@example.org"}))
    assert result["reason"] == ("mail_auth" if isinstance(failure, MailAuthError) else "mail_unreachable")


async def test_own_app_registration(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    """A mailbox added with one's own Microsoft app keeps it when it is signed in again."""
    base = "https://login.microsoftonline.com/my-tenant/oauth2/v2.0"
    aioclient_mock.post(f"{base}/devicecode", json=CODE)
    aioclient_mock.post(f"{base}/token", json=TOKEN)
    entry = await new_entry({
        "provider": "outlook", "server": "outlook.office365.com", "email": "test@example.org", "client_id": "mine", "tenant": "old",
        "folders": ["INBOX"], "token": {"access_token": "a", "refresh_token": "old", "expires_at": time.time() + 3600},
    })
    (box,) = entry.subentries.values()
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "mailbox"), context={"source": "reconfigure", "subentry_id": box.subentry_id}
    )
    result = await configure(hass, result, {"next_step_id": "change_sign_in"})
    assert result["step_id"] == "microsoft"
    suggested = {str(key): key.description["suggested_value"] for key in result["data_schema"].schema}
    assert suggested == {"email": "test@example.org", "client_id": "mine", "tenant": "old"}
    typed = {"email": " Test@example.org ", "client_id": " mine "}
    result = await configure(hass, result, {**typed, "tenant": "evil.example/x?"})
    assert result["errors"] == {"tenant": "invalid_tenant"}
    assert not aioclient_mock.mock_calls
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        result = await code_entered(hass, await configure(hass, result, {**typed, "tenant": "my-tenant"}))
        result = await configure(hass, result, {"folders": ["INBOX"]})
        if result["type"] is FlowResultType.MENU:
            result = await configure(hass, result, {"next_step_id": "microsoft_no_links"})
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done(wait_background_tasks=True)
    (box,) = entry.subentries.values()
    assert (box.data["email"], box.data["client_id"], box.data["tenant"]) == ("test@example.org", "mine", "my-tenant")
    assert box.data["token"]["refresh_token"] == "r"


async def test_microsoft_declined(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=CODE)
    aioclient_mock.post(f"{MICROSOFT}/token", status=400, json={"error": "authorization_declined"})
    entry = await new_entry()
    result = await code_entered(hass, await configure(hass, await add_mailbox(hass, entry, "outlook"), {"email": "test@example.org"}))
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "microsoft_declined")
    assert not entry.subentries


async def edited(hass, entry, choice):
    """The window that edits the only mailbox."""
    (key,) = entry.subentries
    result = await entry.start_subentry_reconfigure_flow(hass, key)
    assert (result["type"], result["menu_options"]) == (FlowResultType.MENU, ["choose_folders", "change_sign_in"])
    return await configure(hass, result, {"next_step_id": choice})


async def test_other_folders_without_the_password(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry({**MAILBOX, "folders": ["INBOX", "Old"]})
    with patch(f"{FLOW}.check", side_effect=MailFolderError("Old", ["INBOX", "Parcels"]), return_value=["INBOX"]) as check:
        result = await edited(hass, entry, "choose_folders")
        assert (result["step_id"], result["errors"], offered(result)) == ("folders", {"folders": "mail_folder"}, ["INBOX", "Parcels"])
        (field,) = result["data_schema"].schema
        assert field.description == {"suggested_value": ["INBOX"]}, "the one that is gone is not suggested"
        check.side_effect = MailError()
        result = await configure(hass, result, {"folders": ["Parcels"]})
        assert result["errors"] == {"base": "mail_unreachable"}
        assert offered(result) == ["INBOX", "Parcels"], "the list stays"
        check.side_effect = None
        result = await configure(hass, result, {"folders": ["inbox", "Parcels", "INBOX"]})
    assert result["reason"] == "reconfigure_successful"
    assert check.call_args.args[0].password == MAILBOX["password"]
    (box,) = entry.subentries.values()
    assert (box.data["folders"], box.data["password"]) == (["INBOX", "Parcels"], MAILBOX["password"])
    await hass.async_block_till_done(wait_background_tasks=True)
    assert inbox.call_args.args[0].folders == ["INBOX", "Parcels"]


async def test_a_refused_password_is_asked_for(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    with patch(f"{FLOW}.check", side_effect=MailAuthError()):
        result = await edited(hass, entry, "choose_folders")
    assert (result["step_id"], result["errors"]) == ("edit_app_password", {"base": "mail_auth"})


async def test_no_folders_when_the_server_does_not_answer(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    with patch(f"{FLOW}.check", side_effect=MailError()):
        result = await edited(hass, entry, "choose_folders")
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "mail_unreachable")


@pytest.mark.parametrize("typed", [{}, {"password": ""}])
async def test_an_empty_password_stays(hass, engine, inbox, new_entry, typed) -> None:
    """Even after a wrong one was tried."""
    entry = await new_entry({
        "provider": "custom", "server": "imap.example.org", "port": 993, "email": "test@example.org", "password": "kept",
        "folders": ["Parcels"],
    })
    result = await edited(hass, entry, "change_sign_in")
    assert result["step_id"] == "edit_custom"
    form = {"email": "test@example.org", "server": " IMAP.example.org", "port": 143}
    with patch(f"{FLOW}.check", side_effect=MailAuthError(), return_value=["INBOX"]) as check:
        result = await configure(hass, result, {**form, "password": "wrong"})
        assert (result["step_id"], result["errors"]) == ("edit_custom", {"base": "mail_auth"})
        check.side_effect = None
        result = await configure(hass, result, {**form, **typed})
        assert result["step_id"] == "folders"
        result = await configure(hass, result, {"folders": ["Parcels"]})
    assert result["reason"] == "reconfigure_successful"
    (box,) = entry.subentries.values()
    assert (box.data["server"], box.data["port"], box.data["password"]) == ("IMAP.example.org", 143, "kept")
    assert box.data["folders"] == ["Parcels"]
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_the_saved_password_never_goes_to_another_server(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry({
        "provider": "custom", "server": "imap.example.org", "port": 993, "email": "test@example.org", "password": "kept",
    })
    result = await edited(hass, entry, "change_sign_in")
    form = {"email": "test@example.org", "server": "mail.example.net", "port": 993}
    with patch(f"{FLOW}.check", side_effect=MailAuthError(), return_value=["INBOX"]) as check:
        for _ in range(2):  # insisting changes nothing
            result = await configure(hass, result, form)
            assert (result["step_id"], result["errors"]) == ("edit_custom", {"password": "password_for_server"})
        assert not check.called
        await configure(hass, result, {**form, "password": "wrong"})
        check.reset_mock()
        result = await configure(hass, result, form)  # nor does a wrong one typed before
        assert result["errors"] == {"password": "password_for_server"} and not check.called
        check.side_effect = None
        result = await configure(hass, result, {**form, "password": "typed"})
        result = await configure(hass, result, {"folders": ["INBOX"]})
    assert result["reason"] == "reconfigure_successful"
    (box,) = entry.subentries.values()
    assert (box.data["server"], box.data["password"]) == ("mail.example.net", "typed")
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_another_password(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    result = await edited(hass, entry, "change_sign_in")
    assert result["step_id"] == "edit_app_password"
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        result = await configure(hass, result, {"email": MAILBOX["email"], "password": "ab cd"})
        result = await configure(hass, result, {})
    (box,) = entry.subentries.values()
    assert (box.data["password"], box.data["folders"]) == ("abcd", ["INBOX"])
    await hass.async_block_till_done(wait_background_tasks=True)


def signed_in(expires_in: float) -> dict:
    return {
        "provider": "outlook", "server": "outlook.office365.com", "email": "test@example.org", "client_id": MICROSOFT_CLIENT_ID,
        "tenant": "common", "folders": ["INBOX"], "signed_in": 1,
        "token": {"access_token": "old", "refresh_token": "old", "expires_at": time.time() + expires_in},
    }


async def test_other_folders_at_microsoft_without_a_code(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry = await new_entry(signed_in(3600))
    (box,) = entry.subentries.values()
    hass.config_entries.async_update_subentry(entry, box, data=signed_in(0))
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    with patch(f"{FLOW}.check", return_value=["INBOX", "Parcels"]) as check:
        result = await edited(hass, entry, "choose_folders")
        assert check.call_args.args[0].access_token == "a", "renewed"
        # A reading renews it too, while the window is open.
        (box,) = entry.subentries.values()
        newer = {**box.data["token"], "refresh_token": "newer", "expires_at": time.time() + 3600}
        hass.config_entries.async_update_subentry(entry, box, data={**box.data, "token": newer})
        result = await configure(hass, result, {"folders": ["Parcels"]})
    assert result["reason"] == "reconfigure_successful"
    (box,) = entry.subentries.values()
    assert box.data["folders"] == ["Parcels"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert aioclient_mock.mock_calls[-1][2]["refresh_token"] == "newer", "the reading that follows uses the latest one"


@pytest.mark.parametrize(("status", "answer"), [(400, {"error": "invalid_grant"}), (500, {})])
async def test_microsoft_no_longer_lets_in(hass, engine, inbox, new_entry, aioclient_mock, status, answer) -> None:
    entry = await new_entry(signed_in(3600))
    (box,) = entry.subentries.values()
    hass.config_entries.async_update_subentry(entry, box, data=signed_in(0))
    aioclient_mock.post(f"{MICROSOFT}/token", status=status, json=answer)
    result = await edited(hass, entry, "choose_folders")
    if status == 400:
        assert (result["step_id"], result["errors"]) == ("microsoft_shared", {"base": "mail_auth"})
    else:
        assert result["reason"] == "microsoft_unreachable"
