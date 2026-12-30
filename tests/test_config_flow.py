"""Adding the integration, its settings and its mailboxes."""

from pathlib import Path
import re
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.parcel_butler.const import DOMAIN
from custom_components.parcel_butler.engine import EngineAuthError, EngineUnreachable
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError, MailFolderError
from custom_components.parcel_butler.mail.providers import PROVIDERS
from homeassistant.components.hassio import AddonError
from homeassistant.config_entries import ConfigFlow
from homeassistant.data_entry_flow import FlowResultType

from .conftest import MAILBOX, URL

FLOW = "custom_components.parcel_butler.config_flow"


@pytest.fixture
def supervisor():
    """An installation with apps: returns what installs the engine."""
    ensure = AsyncMock(return_value=URL)
    with (
        patch(f"{FLOW}.is_hassio", return_value=True),
        patch("custom_components.parcel_butler.engine_app.async_ensure", ensure),
        patch("custom_components.parcel_butler.engine_app.async_browser_url", return_value=""),
        patch("custom_components.parcel_butler.engine_app.async_remove") as ensure.remove,
    ):
        yield ensure


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def go_on(hass, result, answer=None):
    result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    if result["type"] is FlowResultType.SHOW_PROGRESS:
        await hass.async_block_till_done()
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def test_the_engine_is_installed(hass, engine, supervisor) -> None:
    result = await start(hass)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "user")
    result = await go_on(hass, result, {"postcode": " 75001 ", "postal_union": False, "gift_mode": True, "keep_days": 7.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"engine_url": URL, "engine_app": True, "engine_watchdog": True}
    assert result["options"] == {
        "postcode": "75001", "browser": True, "postal_union": False, "show_ordered": True, "show_unnumbered": True,
        "keep_unconfirmed": True, "gift_mode": True, "gift_hide_shop": False, "scan_minutes": 10, "keep_days": 7,
        "lookback_days": 14,
    }
    # The engine alone while the user waits, then its browser in the background.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert [(call.args, call.kwargs["browser"]) for call in supervisor.await_args_list] == [
        ((hass, False), False), ((hass, False), True),
    ]


async def test_the_same_settings_when_adding_and_later(hass, engine, supervisor, new_entry) -> None:
    adding = (await start(hass))["data_schema"]
    entry = await new_entry(data={"engine_app": True})
    later = (await hass.config_entries.options.async_init(entry.entry_id))["data_schema"]
    assert list(adding.schema) == list(later.schema)
    # Who already has the integration does not get the browser unasked.
    assert adding({}) == {**later({}), "browser": True}
    assert later({})["browser"] is False


async def test_a_failed_installation_can_be_tried_again(hass, engine, supervisor) -> None:
    supervisor.side_effect = AddonError("no space left")
    result = await go_on(hass, await start(hass), {})
    assert result["step_id"] == "engine_failed"
    assert result["description_placeholders"] == {"error": "no space left"}
    supervisor.side_effect = None
    result = await go_on(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_without_apps(hass, engine) -> None:
    result = await start(hass)
    assert result["step_id"] == "manual"
    for url, down, errors in (
        ("engine:8080", None, {"engine_url": "invalid_url"}),
        (URL, EngineUnreachable("x"), {"base": "engine_unreachable"}),
        (URL, EngineAuthError("x"), {"engine_token": "engine_auth"}),
    ):
        engine.down = down
        result = await go_on(hass, result, {"engine_url": url})
        assert result["errors"] == errors
    engine.down = None
    result = await go_on(hass, result, {"engine_url": URL})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"engine_url": URL}
    assert not {"postal_union", "browser"} & result["options"].keys()  # set in the environment of the engine
    assert (result["options"]["postcode"], result["options"]["keep_days"]) == ("", 5)


@pytest.mark.skipif(not hasattr(ConfigFlow, "async_on_create_entry"), reason="Home Assistant does not chain them yet")
async def test_the_first_mailbox_comes_next(hass, engine, inbox) -> None:
    """Without a mailbox, a new user would see an empty page, and not know what to do."""
    result = await go_on(hass, await start(hass), {"engine_url": URL})
    kind, flow_id = result["next_flow"]
    assert kind == "config_subentries_flow"
    (flow,) = hass.config_entries.subentries.async_progress()
    assert (flow["flow_id"], flow["step_id"], flow["handler"]) == (flow_id, "user", (result["result"].entry_id, "mailbox"))


async def test_only_once(hass, engine, new_entry) -> None:
    await new_entry()
    assert (await start(hass))["reason"] == "single_instance_allowed"


async def test_reconfigure_repairs_the_engine(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True}, postal_union=False)
    supervisor.reset_mock()
    supervisor.return_value = "http://moved:8080"
    result = await entry.start_reconfigure_flow(hass)
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["engine_url"] == "http://moved:8080"
    # The setting that was turned off stays off.
    assert supervisor.await_args_list[0].args == (hass, False)
    # So does the watchdog, which was already turned on once.
    assert supervisor.await_args_list[0].kwargs == {"watchdog": False, "browser": False}


async def test_the_watchdog_is_turned_on_once(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True})
    assert supervisor.await_args.kwargs == {"watchdog": True, "browser": False}
    assert entry.data["engine_watchdog"] is True
    supervisor.assert_awaited_once()  # noting it does not reload the integration
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert supervisor.await_args.kwargs == {"watchdog": False, "browser": False}


async def test_engine_settings(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True})
    assert supervisor.await_args.args == (hass, True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    answer = {"postal_union": False, "browser": True, "scan_minutes": 10, "keep_days": 3, "lookback_days": 14}
    result = await hass.config_entries.options.async_configure(result["flow_id"], answer)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert supervisor.await_args.args == (hass, False)
    assert supervisor.await_args.kwargs["browser"] is True


async def test_no_engine_settings_without_the_app(hass, engine, new_entry) -> None:
    entry = await new_entry()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert not {"postal_union", "browser"} & result["data_schema"].schema.keys()
    assert result["data_schema"]({})["show_unnumbered"] is True
    assert result["data_schema"]({})["keep_unconfirmed"] is True
    assert result["data_schema"]({})["keep_days"] == 5


async def test_removal_removes_the_engine(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True})
    await hass.config_entries.async_remove(entry.entry_id)
    supervisor.remove.assert_awaited_once()


async def test_removal_leaves_a_docker_engine_alone(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry()
    await hass.config_entries.async_remove(entry.entry_id)
    supervisor.remove.assert_not_awaited()


async def add_mailbox(hass, entry, provider):
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "mailbox"), context={"source": "user"})
    return await hass.config_entries.subentries.async_configure(result["flow_id"], {"provider": provider})


async def test_add_a_mailbox(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry()
    result = await add_mailbox(hass, entry, "gmail")
    assert result["step_id"] == "app_password"
    answer = {"email": "Test@Example.org", "password": "abcd efgh ijkl mnop", "folders": ["INBOX"]}
    with patch(f"{FLOW}.check") as check:
        for failure, errors in (
            (MailAuthError(), {"base": "mail_auth"}),
            (MailFolderError("TRASH"), {"folders": "mail_folder"}),
            (MailError(), {"base": "mail_unreachable"}),
        ):
            check.side_effect = failure
            result = await hass.config_entries.subentries.async_configure(result["flow_id"], dict(answer))
            assert result["errors"] == errors
        check.side_effect = None
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], dict(answer))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (box,) = entry.subentries.values()
    assert (box.title, box.data["password"]) == ("test@example.org", "abcdefghijklmnop")
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_missing_folder_is_replaced_from_a_list(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry()
    result = await add_mailbox(hass, entry, "gmail")
    answer = {"email": "test@example.org", "password": "x", "folders": ["INBOX", "TRASH"]}
    with patch(f"{FLOW}.check", side_effect=MailFolderError("TRASH", ["INBOX", "[Gmail]/Corbeille"])):
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], dict(answer))
    assert result["description_placeholders"]["folder"] == "TRASH"
    field = next(key for key in result["data_schema"].schema if key == "folders")
    assert field.description == {"suggested_value": ["INBOX"]}
    assert result["data_schema"].schema[field].config["options"] == ["INBOX", "[Gmail]/Corbeille"]
    answer["folders"] = ["INBOX", "[Gmail]/Corbeille"]
    with patch(f"{FLOW}.check"):
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], answer)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert next(iter(entry.subentries.values())).data["folders"] == answer["folders"]
    await hass.async_block_till_done(wait_background_tasks=True)


def sections(name: str) -> set[str]:
    """The addresses GitHub gives to the titles of a page."""
    titles = re.findall(r"^#+ (.+)$", (Path(__file__).parents[1] / name).read_text("utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in titles}


@pytest.mark.parametrize(("language", "page"), [("en", "README.md"), ("fr", "README.fr.md"), ("de", "README.md")])
async def test_every_provider_leads_to_its_part_of_the_guide(hass, engine, inbox, new_entry, language, page) -> None:
    entry = await new_entry()
    hass.config.language = language
    seen = {}
    for provider in PROVIDERS:
        result = await add_mailbox(hass, entry, provider)
        guide, section = result["description_placeholders"]["folders_url"].split("#")
        assert guide.endswith(f"/blob/main/{page}")
        assert section in sections(page)
        seen[provider] = section
    assert len({seen[key] for key in ("gmail", "outlook", "icloud", "yahoo", "fastmail", "ovh", "custom")}) == 7


async def test_the_same_mailbox_twice(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    result = await add_mailbox(hass, entry, "gmail")
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"email": MAILBOX["email"], "password": "x"}
    )
    assert result["reason"] == "already_configured"
