"""The apps are installed by the user: found, looked after, and changed only once confirmed. The Supervisor is a stand-in."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohasupervisor import SupervisorError, SupervisorNotFoundError
from aiohasupervisor.models import AddonState
import pytest
import yaml

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.parcel_butler import engine_app
from custom_components.parcel_butler.const import (
    APP_PAGES,
    BROWSER_APP_SLUG,
    BROWSER_VERSION,
    DOMAIN,
    ENGINE_APP_SLUG,
    ENGINE_REPOSITORY,
    ENGINE_VERSION,
)
from custom_components.parcel_butler.engine import EngineError, EngineUnreachable

from .samples import UPS
from .test_automations import entity
from .test_integration import act, parcels

BROWSER_URL = "http://browser-host:8191"


def shown_missing(hass) -> list[str]:
    """What the page of the parcels is told."""
    return [app["app"] for app in entity(hass, "in_progress").attributes["missing_apps"]]


class App:
    """An app as the Supervisor sees it."""

    def __init__(self, latest: str, options: dict) -> None:
        self.version: str | None = None
        self.latest = latest
        self.running = False
        self.options = options


class Supervisor:
    """What the Supervisor remembers, and the calls that change something. Those about the browser say so."""

    def __init__(self, *, installed: str | None = None, running: bool = False, browser: bool = False) -> None:
        self.engine = App(installed or ENGINE_VERSION, {"postal_union": True, "browser_url": ""})
        self.engine.version, self.engine.running = installed, running
        self.browser = App(BROWSER_VERSION, {})
        if browser:
            self.browser.version, self.browser.running = BROWSER_VERSION, True
            self.engine.options["browser_url"] = BROWSER_URL
        self.calls: list[str] = []
        self.fail: set[str | None] = set()
        self.published = ENGINE_VERSION
        self.gone = False
        self.store = self.addons = self.backups = self

    def _do(self, call: str, slug: str = ENGINE_APP_SLUG) -> App:
        call = f"browser {call}" if slug == BROWSER_APP_SLUG else call
        self.calls.append(call)
        if call in self.fail:
            raise SupervisorError(f"{call} refused")
        return self._app(slug)

    def _app(self, slug: str) -> App:
        return {ENGINE_APP_SLUG: self.engine, BROWSER_APP_SLUG: self.browser}[slug]

    async def reload(self):
        self._do("reload")
        self.engine.latest = self.published

    async def list(self):
        if "list" in self.fail:
            raise SupervisorError("not ready")
        return [SimpleNamespace(slug=slug) for slug in (ENGINE_APP_SLUG, BROWSER_APP_SLUG) if self._app(slug).version]

    async def addon_info(self, slug):
        app = self._app(slug)
        if self.gone:
            raise SupervisorNotFoundError("unknown")
        return SimpleNamespace(
            installed=app.version is not None, available=True, version=app.version, options=dict(app.options),
            update_available=app.version != app.latest, hostname="engine-host" if app is self.engine else "browser-host",
            state=AddonState.STARTED if app.running else AddonState.STOPPED, to_dict=dict,
        )

    async def addon_availability(self, slug):
        pass

    async def partial_backup(self, options):
        self._do("backup")

    async def update_addon(self, slug, options):
        app = self._do("update", slug)
        app.version = app.latest

    async def set_addon_options(self, slug, options):
        self._do("options", slug).options = dict(options.config)

    async def start_addon(self, slug):
        self._do("start", slug).running = True

    async def restart_addon(self, slug):
        self._do("restart", slug)


@pytest.fixture
def use(monkeypatch):
    """Puts a Supervisor in place."""

    def put(supervisor: Supervisor) -> Supervisor:
        monkeypatch.setattr("homeassistant.components.hassio.addon_manager.get_supervisor_client", lambda _: supervisor)
        monkeypatch.setattr(engine_app, "get_supervisor_client", lambda _: supervisor)
        return supervisor

    return put


@pytest.fixture
async def watched(hass, engine, use, new_entry):
    """The integration beside these apps, and what a look at them tells the user."""

    async def add(supervisor: Supervisor, **options):
        use(supervisor)
        entry = await new_entry(data={"engine_app": True}, **options)

        async def look() -> dict[str, ir.IssueEntry]:
            await entry.runtime_data.watch.async_check()
            await hass.async_block_till_done(wait_background_tasks=True)
            return {issue: found for (domain, issue), found in ir.async_get(hass).issues.items() if domain == DOMAIN}

        look.entry = entry
        return look

    return add


@pytest.fixture
def confirm(hass):
    """What the user does in the repairs: open, read, submit, wait. Gives how it ends."""

    async def run(issue: str) -> dict:
        assert await async_setup_component(hass, "repairs", {})
        await hass.async_block_till_done()
        repairs = hass.data["repairs"]
        flows = repairs["flow_manager"] if isinstance(repairs, dict) else repairs.flow_manager  # until 2026
        result = await flows.async_init(DOMAIN, context={"issue_id": issue}, data={"issue_id": issue})
        assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "confirm")
        result = await flows.async_configure(result["flow_id"], {})
        if result["type"] is not FlowResultType.SHOW_PROGRESS:
            return result  # already over
        await hass.async_block_till_done(wait_background_tasks=True)
        return await flows.async_configure(result["flow_id"])

    return run


async def test_nothing_is_changed_without_the_user(hass, watched) -> None:
    """Whatever the state of the apps, starting and looking at them only reads."""
    for supervisor in (
        Supervisor(), Supervisor(installed=ENGINE_VERSION), Supervisor(installed="0.1000.0", running=True),
        Supervisor(installed=ENGINE_VERSION, running=True, browser=True),
    ):
        supervisor.engine.options["postal_union"] = False
        look = await watched(supervisor)
        await look()
        await look()
        assert supervisor.calls == []
        await hass.config_entries.async_remove(look.entry.entry_id)
        assert supervisor.calls == []


async def test_all_is_well(watched) -> None:
    look = await watched(Supervisor(installed=ENGINE_VERSION, running=True, browser=True))
    assert await look() == {}
    assert look.entry.runtime_data.browser_url == BROWSER_URL


async def test_the_engine_is_missing(hass, engine, watched) -> None:
    supervisor = Supervisor()
    look = await watched(supervisor)
    issue = (await look())["engine_missing"]
    assert (issue.severity, issue.is_fixable) == (ir.IssueSeverity.ERROR, False)
    assert issue.learn_more_url == issue.translation_placeholders["url"] == APP_PAGES["engine"]
    assert shown_missing(hass) == ["engine"]
    # That it does not answer is no other problem.
    engine.down = EngineUnreachable("refused")
    await look.entry.runtime_data.async_retry()
    assert (await look()).keys() == {"engine_missing"}
    # The user installs it.
    engine.down = None
    supervisor.engine.version, supervisor.engine.running = ENGINE_VERSION, True
    assert await look() == {}
    assert shown_missing(hass) == []


async def test_the_browser_is_missing_for_a_parcel(hass, engine, watched, confirm) -> None:
    """Only once a parcel needs it: most users do not."""
    supervisor = Supervisor(installed=ENGINE_VERSION, running=True)
    look = await watched(supervisor)
    assert await look() == {}
    engine.answer = EngineError("indeterminate", 60)
    with patch("custom_components.parcel_butler.tracking.BROWSER_CARRIERS", {"ups"}):
        await act(hass, "add_parcel", number=UPS)
    assert shown_missing(hass) == ["browser"]
    issue = (await look())["browser_missing"]
    assert (issue.severity, issue.learn_more_url) == (ir.IssueSeverity.WARNING, APP_PAGES["browser"])
    assert issue.translation_placeholders["carriers"] == "UPS"
    # Installed, it waits for the user to connect it. Then the parcel is asked about at once.
    supervisor.browser.version, supervisor.browser.running = BROWSER_VERSION, True
    assert (await look()).keys() == {"engine_settings"}
    engine.answer = {"carrier": "ups", "result": {"current_stage": "in_transit"}}
    assert (await confirm("engine_settings"))["type"] == "create_entry"
    assert supervisor.calls == ["options", "restart"]
    assert supervisor.engine.options == {"postal_union": True, "browser_url": BROWSER_URL}
    assert await look() == {}
    assert (await parcels(hass))[0]["stage"] == "in_transit"


async def test_dhl_that_refuses_the_engine_needs_the_browser(hass, engine, watched) -> None:
    look = await watched(Supervisor(installed=ENGINE_VERSION, running=True))
    engine.answer = EngineError("challenge")
    look.entry.runtime_data.carriers["dhl"] = {"name": "DHL", "color": "", "url": ""}
    await act(hass, "add_parcel", number="00340434161094042557", carrier="dhl")
    assert (await look()).keys() == {"browser_missing"}


async def test_the_browser_was_removed(hass, watched, confirm) -> None:
    supervisor = Supervisor(installed=ENGINE_VERSION, running=True, browser=True)
    look = await watched(supervisor)
    supervisor.browser.version = None
    assert (await look()).keys() == {"engine_settings"}
    assert look.entry.runtime_data.browser_url == ""
    await confirm("engine_settings")
    assert supervisor.engine.options["browser_url"] == ""
    assert await look() == {}


async def test_an_app_that_stays_stopped(hass, watched, confirm) -> None:
    supervisor = Supervisor(installed=ENGINE_VERSION, running=True, browser=True)
    look = await watched(supervisor)
    supervisor.browser.running = supervisor.engine.running = False
    assert await look() == {}  # it may only restart
    issue = (await look())["apps_stopped"]
    assert issue.translation_placeholders == {"apps": "Parcel Engine, Parcel Browser"}
    await confirm("apps_stopped")
    assert supervisor.calls == ["start", "browser start"]
    assert await look() == {}


async def test_an_older_app(hass, watched, confirm) -> None:
    supervisor = Supervisor(installed="0.1000.0", running=True)
    look = await watched(supervisor)
    assert (await look())["apps_outdated"].translation_placeholders == {"apps": "Parcel Engine"}
    await confirm("apps_outdated")
    assert supervisor.calls == ["reload", "backup", "update"]
    assert supervisor.engine.version == ENGINE_VERSION
    assert await look() == {}


@pytest.mark.parametrize(
    ("refused", "said"), [("reload", "could not be read again"), ("update", "Failed to update"), (None, "still at version 0.1000.0")]
)
async def test_an_update_that_fails(hass, watched, confirm, refused, said) -> None:
    supervisor = Supervisor(installed="0.1000.0", running=True)
    supervisor.fail = {refused}
    if not refused:
        supervisor.published = "0.1000.0"  # the Supervisor does not see the new one yet
    look = await watched(supervisor)
    result = await confirm("apps_outdated")
    assert (result["type"], result["reason"]) == ("abort", "failed")
    assert said in result["description_placeholders"]["error"]
    assert (await look()).keys() == {"apps_outdated"}  # and the older one still serves


async def test_a_newer_app_is_left_alone(watched) -> None:
    look = await watched(Supervisor(installed="0.9999.0", running=True))
    assert await look() == {}


async def test_an_old_engine_is_not_given_settings_it_does_not_know(watched) -> None:
    supervisor = Supervisor(installed="0.1000.0", running=True, browser=True)
    supervisor.engine.options = {"postal_union": True}
    look = await watched(supervisor)
    assert (await look()).keys() == {"apps_outdated"}


async def test_a_supervisor_that_does_not_answer(hass, watched) -> None:
    """Nothing is known then: no alarm."""
    supervisor = Supervisor(installed=ENGINE_VERSION, running=True)
    supervisor.fail = {"list"}
    look = await watched(supervisor)
    assert await look() == {}
    assert look.entry.runtime_data.app_versions is None
    supervisor.fail = set()
    supervisor.gone = True  # uninstalled between the list and the question
    assert (await look()).keys() == {"engine_missing"}


async def test_a_repair_after_the_integration_is_gone(hass, use, confirm) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION))
    ir.async_create_issue(
        hass, DOMAIN, "apps_stopped", is_fixable=True, severity=ir.IssueSeverity.ERROR, translation_key="apps_stopped", data={"entry_id": "gone"},
    )
    assert (await confirm("apps_stopped"))["type"] == "create_entry"
    assert supervisor.calls == []


@pytest.mark.parametrize(
    ("folder", "slug", "version", "image"),
    [
        # The first three numbers are those of the image, a fourth one counts our changes to the app.
        ("parcel_engine", ENGINE_APP_SLUG, ENGINE_VERSION, f"universal-parcel-scraper:{'.'.join(ENGINE_VERSION.split('.')[:3])}"),
        ("parcel_browser", BROWSER_APP_SLUG, BROWSER_VERSION, f"trawl:{'.'.join(BROWSER_VERSION.split('.')[:3])}"),
    ],
)
def test_the_apps_are_those_of_this_repository(folder, slug, version, image) -> None:
    """The Supervisor derives the prefix of an app from the repository's address."""
    root = Path(__file__).parents[1]
    config = yaml.safe_load((root / folder / "config.yaml").read_text("utf-8"))
    assert slug == f"{hashlib.sha1(ENGINE_REPOSITORY.lower().encode()).hexdigest()[:8]}_{config['slug']}"
    assert config["version"] == version
    assert f"{image}\n" in (root / folder / "Dockerfile").read_text("utf-8")
    # Without apps, the engine is our own image, and the browser the published one.
    run = f"{config['image']}:{version}" if "image" in config else image
    for readme in ("README.md", "README.fr.md"):
        assert f"{run}\n" in (root / readme).read_text("utf-8")
