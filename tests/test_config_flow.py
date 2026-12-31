"""Adding the integration, its settings and its mailboxes."""

from dataclasses import replace
from pathlib import Path
import re
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.components.hassio import AddonError
from homeassistant.config_entries import ConfigFlow
from homeassistant.data_entry_flow import FlowResultType

from custom_components.parcel_butler.const import APP_PAGES, DOMAIN, ENGINE_VERSION
from custom_components.parcel_butler.engine import EngineAuthError, EngineUnreachable
from custom_components.parcel_butler.engine_app import App
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError, MailFolderError
from custom_components.parcel_butler.mail.providers import PROVIDERS

from .conftest import MAILBOX, URL

FLOW = "custom_components.parcel_butler.config_flow"


@pytest.fixture
def supervisor():
    """An installation with apps: what it says of ours, and what a confirmation asks of it."""
    look = AsyncMock(return_value={"engine": App("engine", ENGINE_VERSION, True, URL, {"postal_union": True})})
    with (
        patch(f"{FLOW}.is_hassio", return_value=True),
        patch(f"{FLOW}.ENGINE_SECONDS", 0),
        patch("custom_components.parcel_butler.engine_app.async_look", look),
        patch("custom_components.parcel_butler.engine_app.async_fix") as look.fix,
    ):
        yield look


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def go_on(hass, result, answer=None):
    result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    return result


async def test_the_engine_that_the_user_installed(hass, engine, supervisor) -> None:
    result = await start(hass)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "user")
    result = await go_on(hass, result, {"postcode": " 75001 ", "gift_mode": True, "keep_days": 7.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"engine_url": URL, "engine_app": True}
    assert result["options"] == {
        "postcode": "75001", "show_ordered": True, "show_unnumbered": True, "keep_unconfirmed": True, "gift_mode": True,
        "gift_hide_shop": False, "share_mails": False, "scan_minutes": 10, "keep_days": 7, "lookback_days": 14, "log_ignored": True,
    }
    supervisor.fix.assert_not_called()


async def test_the_user_is_led_to_the_engine(hass, engine, supervisor) -> None:
    """Each step says what is still missing. Nothing is installed nor started for them."""
    ready = supervisor.return_value
    supervisor.return_value = {}
    result = await start(hass)
    assert (result["step_id"], result["errors"]) == ("engine", {})
    assert result["description_placeholders"] == {"engine_url": APP_PAGES["engine"], "browser_url": APP_PAGES["browser"]}
    assert "addon=7bb59d6c_parcel_engine&repository_url=https%3A%2F%2Fgithub.com%2Fvifhlab%2Fparcel-butler" in APP_PAGES["engine"]
    assert (await go_on(hass, result, {}))["errors"] == {"base": "engine_missing"}
    supervisor.return_value = {"engine": replace(ready["engine"], running=False)}
    assert (await go_on(hass, result, {}))["errors"] == {"base": "engine_stopped"}
    supervisor.side_effect = AddonError("not ready")
    assert (await go_on(hass, result, {}))["errors"] == {"base": "supervisor"}
    supervisor.side_effect, supervisor.return_value = None, ready
    engine.down = EngineUnreachable("refused")
    assert (await go_on(hass, result, {}))["errors"] == {"base": "engine_starting"}
    engine.down = None
    result = await go_on(hass, result, {})
    assert (result["step_id"], result["type"]) == ("user", FlowResultType.FORM)
    supervisor.fix.assert_not_called()


async def test_an_engine_that_has_just_started(hass, engine, supervisor) -> None:
    engine.down = EngineUnreachable("refused")
    result = await start(hass)

    async def later(_) -> None:
        engine.down = None

    with patch(f"{FLOW}.ENGINE_SECONDS", 5), patch(f"{FLOW}.asyncio.sleep", later):
        assert (await go_on(hass, result, {}))["step_id"] == "user"


async def test_the_same_settings_when_adding_and_later(hass, engine, supervisor, new_entry) -> None:
    adding = (await start(hass))["data_schema"]
    entry = await new_entry(data={"engine_app": True})
    later = (await hass.config_entries.options.async_init(entry.entry_id))["data_schema"]
    # The engine has to restart for the last one: it comes later, and is confirmed.
    assert [key for key in later.schema if key != "postal_union"] == list(adding.schema)
    # Someone who was never asked about the list of the ignored mails has it off.
    assert later({}) == {**adding({}), "postal_union": True, "log_ignored": False}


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


async def test_reconfigure_finds_the_engine_again(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True, "engine_watchdog": True}, postal_union=False)
    engine_app = supervisor.return_value["engine"]
    supervisor.return_value = {}
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "engine"
    supervisor.return_value = {"engine": replace(engine_app, url="http://moved:8080")}
    result = await go_on(hass, result, {})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["engine_url"] == "http://moved:8080"
    assert entry.options["postal_union"] is False


@pytest.mark.parametrize("failure", [None, AddonError("no")])
async def test_engine_settings(hass, engine, supervisor, new_entry, failure) -> None:
    entry = await new_entry(data={"engine_app": True}, browser=True)  # the browser was a setting, up to 0.5.0-beta.5
    supervisor.fix.side_effect = failure
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"postal_union": False, "keep_days": 3})
    assert result["step_id"] == "engine"  # it restarts: confirm
    supervisor.fix.assert_not_called()
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    supervisor.fix.assert_awaited_once_with(hass, "engine_settings", False)
    assert (entry.options["postal_union"], entry.options["keep_days"], "browser" in entry.options) == (False, 3, False)


async def test_other_settings_leave_the_engine_alone(hass, engine, supervisor, new_entry) -> None:
    entry = await new_entry(data={"engine_app": True})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"keep_days": 3})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    supervisor.fix.assert_not_called()


async def test_no_engine_settings_without_the_app(hass, engine, new_entry) -> None:
    entry = await new_entry()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert not {"postal_union", "browser"} & result["data_schema"].schema.keys()
    assert result["data_schema"]({})["show_unnumbered"] is True
    assert result["data_schema"]({})["keep_unconfirmed"] is True
    assert result["data_schema"]({})["keep_days"] == 5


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
