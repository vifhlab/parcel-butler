"""What Home Assistant asks for when a mailbox or an account refuses the sign-in."""

from __future__ import annotations

import time
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.config_entries import ConfigSubentry
from homeassistant.data_entry_flow import FlowResultType

from custom_components.parcel_butler.mail.imap import MailAuthError, MailFolderError
from custom_components.parcel_butler.shops import ShopAuthError, ShopError
from custom_components.parcel_butler.shops.airmee import Airmee
from custom_components.parcel_butler.shops.amazon import Amazon
from custom_components.parcel_butler.shops.amazon_auth import AmazonAuth
from custom_components.parcel_butler.shops.vinted_go import API, VintedGo

from .conftest import MAILBOX, asked_again
from .test_carrier_accounts import dhl, ended, renewed, token
from .test_config_flow import FLOW
from .test_mailbox_sign_in import CLIENT, CODE, MICROSOFT, TOKEN

AMAZON = {"shop": "amazon", "site": "amazon.fr", "email": "test@example.org", "token": "old"}


async def go_on(hass, result, answer=None):
    return await hass.config_entries.flow.async_configure(result["flow_id"], answer)


async def opened(hass, entry):
    """What the user sees after pressing "Repair"."""
    (flow,) = entry.async_get_active_flows(hass, {"reauth"})
    return await go_on(hass, flow)


async def refused(hass, new_entry, kind: str, data: dict):
    """An account whose access is no longer accepted."""
    entry = await new_entry()
    client = {"amazon": Amazon, "vinted_go": VintedGo, "dhl": dhl.DhlAccount, "airmee": Airmee}[data["shop"]]
    with patch.object(client, "async_read", side_effect=ShopAuthError("no")):
        hass.config_entries.async_add_subentry(entry, ConfigSubentry(
            data=MappingProxyType(data), subentry_type=kind, title="An account", unique_id="account",
        ))
        await hass.async_block_till_done(wait_background_tasks=True)
    return entry


@pytest.fixture(autouse=True)
def shops():
    """The two shops, once signed in again: nothing to follow."""
    with (
        patch.object(Amazon, "async_read", return_value=[]), patch.object(VintedGo, "async_read", return_value=[]),
        patch.object(Amazon, "async_sign_out") as out, patch.object(VintedGo, "async_sign_out", out),
    ):
        yield out


async def test_a_new_app_password(hass, engine, inbox, new_entry) -> None:
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry(MAILBOX)
    result = await opened(hass, entry)
    assert result["step_id"] == "reauth_app_password"
    assert result["description_placeholders"]["account"] == MAILBOX["email"]
    assert result["description_placeholders"]["help_url"].startswith("https://myaccount.google.com/")
    with patch(f"{FLOW}.check", side_effect=MailAuthError("no")):
        result = await go_on(hass, result, {"password": "bad"})
    assert result["type"] is FlowResultType.FORM and result["errors"]
    inbox.side_effect = None
    with patch(f"{FLOW}.check"):
        result = await go_on(hass, result, {"password": "abcd efgh"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    (box,) = entry.subentries.values()
    assert dict(box.data) == {**MAILBOX, "password": "abcdefgh"}
    assert inbox.call_args.args[0].password == "abcdefgh"
    assert not asked_again(entry)


@pytest.mark.parametrize("way", ["reauth", "reconfigure"])
async def test_the_same_password_is_tried_again(hass, engine, inbox, new_entry, way) -> None:
    """The provider had blocked the account for a while: nothing changes, but the mailbox is read again."""
    box = {**MAILBOX, "provider": "orange", "server": "imap.orange.fr", "folders": ["INBOX"]}
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry(box)
    calls, inbox.side_effect = inbox.call_count, None
    with patch(f"{FLOW}.check", return_value=["INBOX"]):
        if way == "reauth":
            result = await opened(hass, entry)
            assert result["step_id"] == "reauth_password"
            result = await go_on(hass, result, {"password": box["password"]})
        else:
            (key,) = entry.subentries
            result = await entry.start_subentry_reconfigure_flow(hass, key)
            for answer in (
                {"next_step_id": "change_sign_in"}, {k: box[k] for k in ("email", "password")}, {"folders": box["folders"]}
            ):
                result = await hass.config_entries.subentries.async_configure(result["flow_id"], answer)
    assert result["reason"] == f"{way}_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert inbox.call_count > calls and not asked_again(entry)


async def test_a_folder_that_is_gone_does_not_hold_the_sign_in(hass, engine, inbox, new_entry) -> None:
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry(MAILBOX)
    result = await opened(hass, entry)
    with patch(f"{FLOW}.check", side_effect=MailFolderError("Old", ["INBOX"])):
        result = await go_on(hass, result, {"password": "x"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_mailbox_signed_in_with_google(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry({
        **{k: v for k, v in MAILBOX.items() if k != "password"}, "client_id": CLIENT, "client_secret": "s", "signed_in": 1,
        "token": {"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 3600},
    })
    result = await opened(hass, entry)
    assert result["step_id"] == "reauth_app_password"
    with patch(f"{FLOW}.check"):
        result = await go_on(hass, result, {"password": "x"})
    assert result["reason"] == "reauth_successful"
    (box,) = entry.subentries.values()
    assert dict(box.data) == {**MAILBOX, "password": "x"}
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_mailbox_at_microsoft(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry({
        "provider": "outlook", "server": "outlook.office365.com", "email": "test@example.org", "client_id": "mine",
        "tenant": "common", "folders": ["INBOX"],
        "token": {"access_token": "a", "refresh_token": "old", "expires_at": time.time() + 3600},
    })
    result = await opened(hass, entry)
    assert result["step_id"] == "reauth_confirm"
    assert not aioclient_mock.mock_calls  # a code does not live long
    aioclient_mock.post(f"{MICROSOFT}/devicecode", status=503)
    result = await go_on(hass, result, {})
    assert (result["step_id"], result["errors"]) == ("reauth_confirm", {"base": "microsoft_unreachable"})
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{MICROSOFT}/devicecode", json=CODE)
    aioclient_mock.post(f"{MICROSOFT}/token", json=TOKEN)
    inbox.side_effect = None
    with patch(f"{FLOW}.check"):
        result = await go_on(hass, result, {})
        await hass.async_block_till_done()
        while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
            result = await go_on(hass, result)
        if result["type"] is FlowResultType.MENU:
            result = await go_on(hass, result, {"next_step_id": "microsoft_no_links"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    (box,) = entry.subentries.values()
    assert (box.data["token"]["refresh_token"], box.data["client_id"]) == ("r", "mine")
    assert not asked_again(entry)


async def test_amazon(hass, engine, inbox, new_entry, shops) -> None:
    entry = await refused(hass, new_entry, "shop", AMAZON)
    assert asked_again(entry) == ["Amazon (amazon.fr)"]
    result = await go_on(hass, await opened(hass, entry), {})
    assert result["step_id"] == "amazon_link"
    with patch.object(AmazonAuth, "async_register", return_value="NEW"):
        result = await go_on(hass, result, {"link": "https://www.amazon.com/ap/maplanding?openid.oa2.authorization_code=C"})
    assert result["reason"] == "reauth_successful"
    (account,) = entry.subentries.values()
    assert (account.data["token"], account.data["site"]) == ("NEW", "amazon.fr")
    await hass.async_block_till_done(wait_background_tasks=True)
    assert shops.call_count == 1  # the former access
    assert not asked_again(entry)


async def test_vinted_go(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry = await refused(hass, new_entry, "shop", {"shop": "vinted_go", "email": "test@example.org", "token": "old"})
    result = await opened(hass, entry)
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/registrations", status=500)
    result = await go_on(hass, result, {})
    assert (result["step_id"], result["errors"]) == ("reauth_confirm", {"base": "shop_unreachable"})
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/registrations", json={})
    aioclient_mock.post(f"{API}/registrations/confirm", json={"session_token": "S", "refresh_token": "R1"})
    result = await go_on(hass, result, {})
    assert result["step_id"] == "vinted_go_link"
    result = await go_on(hass, result, {"link": "https://app.vintedgo.com/auth/verify?token=abc"})
    assert result["reason"] == "reauth_successful"
    (account,) = entry.subentries.values()
    assert account.data["token"] == "R1"
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize("same", [True, False])
async def test_a_carrier_by_link(hass, engine, inbox, new_entry, aioclient_mock, same) -> None:
    """Another account would mix its parcels with those of the first one."""
    entry = await refused(hass, new_entry, "carrier", {"shop": "dhl", "account": "test@example.org", "token": "D1"})
    result = await go_on(hass, await opened(hass, entry), {})
    assert result["step_id"] == "dhl_link"
    aioclient_mock.clear_requests()
    if same:
        renewed(aioclient_mock)
    else:
        real = token(email="other@example.org", post_number="1")
        renewed(aioclient_mock, id_token=real)
    aioclient_mock.post(dhl.SERVICE.revoke)
    aioclient_mock.get(dhl.LIST, json={"sendungen": []})
    result = await go_on(hass, result, {"link": ended(result)})
    await hass.async_block_till_done(wait_background_tasks=True)
    (account,) = entry.subentries.values()
    if same:
        assert result["reason"] == "reauth_successful" and account.data["token"] == "D2"
    else:
        assert result["reason"] == "other_account" and account.data["token"] == "D1"
        assert str(aioclient_mock.mock_calls[-1][1]) == dhl.SERVICE.revoke


async def test_a_carrier_by_code(hass, engine, inbox, new_entry) -> None:
    data = {"shop": "airmee", "market": "SE", "account": "+46700000000", "token": "old"}
    entry = await refused(hass, new_entry, "carrier", data)
    result = await opened(hass, entry)
    with patch.object(Airmee, "async_send_code", new=AsyncMock(side_effect=ShopError("no"))):
        result = await go_on(hass, result, {})
    assert result["errors"] == {"base": "shop_unreachable"}
    with patch.object(Airmee, "async_send_code", new=AsyncMock(return_value="sent")) as send:
        result = await go_on(hass, result, {})
    assert result["step_id"] == "airmee_code"
    assert send.call_args.args[1:] == ("SE", "+46700000000")


async def test_one_after_the_other(hass, engine, inbox, new_entry) -> None:
    """Home Assistant asks once for the whole integration: the next one follows."""
    inbox.side_effect = MailAuthError("no")
    second = {**MAILBOX, "email": "second@example.org"}
    entry = await new_entry(MAILBOX, second)
    assert asked_again(entry) == ["Gmail"]
    result = await opened(hass, entry)
    inbox.side_effect = lambda account, *_, **__: {} if account.password == "x" else (_ for _ in ()).throw(MailAuthError("no"))
    with patch(f"{FLOW}.check"):
        await go_on(hass, result, {"password": "x"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert asked_again(entry) == ["Gmail 2"]


async def test_nothing_left_to_sign_in(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    result = await entry.start_reauth_flow(hass)
    assert result["reason"] == "nothing_refused"
