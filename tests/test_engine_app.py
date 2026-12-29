"""The engine app is installed, updated, set and started through the Supervisor, here a stand-in."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

from aiohasupervisor import SupervisorError, SupervisorNotFoundError
from aiohasupervisor.models import AddonState
import pytest
import yaml

from custom_components.parcel_butler import engine_app
from custom_components.parcel_butler.const import (
    BROWSER_APP_SLUG,
    BROWSER_VERSION,
    DOMAIN,
    ENGINE_APP_SLUG,
    ENGINE_REPOSITORY,
    ENGINE_REPOSITORY_SLUG,
    ENGINE_VERSION,
)
from custom_components.parcel_butler.engine import EngineUnreachable
from homeassistant.components.hassio import AddonError
from homeassistant.helpers import issue_registry as ir

BROWSER_URL = "http://browser-host:8191"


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
        self.known = installed is not None
        self.engine = App(installed or ENGINE_VERSION, {"postal_union": True, "browser_url": ""})
        self.engine.version, self.engine.running = installed, running
        self.browser = App(BROWSER_VERSION, {})
        if browser:
            self.browser.version, self.browser.running = BROWSER_VERSION, True
            self.engine.options["browser_url"] = BROWSER_URL
        self.calls: list[str] = []
        self.fail: set[str] = set()
        self.store = self.addons = self.backups = self

    def _do(self, call: str, slug: str = ENGINE_APP_SLUG) -> App:
        call = f"browser {call}" if slug == BROWSER_APP_SLUG else call
        self.calls.append(call)
        if call in self.fail:
            raise SupervisorError(f"{call} refused")
        return self._app(slug)

    def _app(self, slug: str) -> App:
        return {ENGINE_APP_SLUG: self.engine, BROWSER_APP_SLUG: self.browser}[slug]

    async def repositories_list(self):
        return [SimpleNamespace(slug=ENGINE_REPOSITORY_SLUG)] if self.known else []

    async def add_repository(self, options):
        assert options.repository == ENGINE_REPOSITORY
        self._do("add_repository")
        self.known = True

    async def remove_repository(self, slug):
        assert slug == ENGINE_REPOSITORY_SLUG
        self._do("remove_repository")
        self.known = False

    async def reload(self):
        self._do("reload")
        self.engine.latest = ENGINE_VERSION

    async def addon_info(self, slug):
        app = self._app(slug)
        if not self.known:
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

    async def install_addon(self, slug):
        app = self._do("install", slug)
        app.version = app.latest

    async def update_addon(self, slug, options):
        app = self._do("update", slug)
        app.version = app.latest

    async def set_addon_options(self, slug, options):
        if options.watchdog is not None:
            assert options.to_dict() == {"watchdog": True}  # and the app keeps its settings
            self._do("watchdog", slug)
            return
        self._do("options", slug).options = dict(options.config)

    async def start_addon(self, slug):
        self._do("start", slug).running = True

    async def restart_addon(self, slug):
        self._do("restart", slug)

    async def uninstall_addon(self, slug):
        app = self._do("uninstall", slug)
        app.version, app.running = None, False


@pytest.fixture
def use(monkeypatch):
    """Puts a Supervisor in place. The engine answers when it runs, unless `answers` is false."""

    def put(supervisor: Supervisor, answers: bool = True) -> Supervisor:
        async def check(engine) -> None:
            if not (answers and supervisor.engine.running):
                raise EngineUnreachable("refused")

        monkeypatch.setattr("homeassistant.components.hassio.addon_manager.get_supervisor_client", lambda _: supervisor)
        monkeypatch.setattr(engine_app, "get_supervisor_client", lambda _: supervisor)
        monkeypatch.setattr(engine_app.Engine, "check", check)
        monkeypatch.setattr(engine_app, "_PAUSE", 0)
        monkeypatch.setattr(engine_app, "_START_SECONDS", 0.05)
        monkeypatch.setattr(engine_app, "_REPOSITORY_SECONDS", 0.05)
        return supervisor

    return put


async def test_first_install(hass, use) -> None:
    supervisor = use(Supervisor())
    assert await engine_app.async_ensure(hass) == "http://engine-host:8080"
    assert supervisor.calls == ["add_repository", "install", "watchdog", "start"]


@pytest.mark.parametrize(
    ("version", "running", "calls"),
    [
        pytest.param(ENGINE_VERSION, True, [], id="nothing to do"),
        pytest.param(ENGINE_VERSION, False, ["start"], id="stopped"),
        pytest.param("0.1000.0", True, ["reload", "backup", "update"], id="older"),
        pytest.param("0.9999.0", True, [], id="newer"),
    ],
)
async def test_already_installed(hass, use, version, running, calls) -> None:
    supervisor = use(Supervisor(installed=version, running=running))
    await engine_app.async_ensure(hass)
    assert supervisor.calls == calls


async def test_a_failed_update_keeps_the_old_engine(hass, use) -> None:
    supervisor = use(Supervisor(installed="0.1000.0", running=True))
    supervisor.fail = {"update"}
    assert await engine_app.async_ensure(hass) == "http://engine-host:8080"


async def test_watchdog_of_an_engine_already_there(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    await engine_app.async_ensure(hass, watchdog=True)
    assert supervisor.calls == ["watchdog"]


async def test_the_engine_starts_without_its_watchdog(hass, use) -> None:
    supervisor = use(Supervisor())
    supervisor.fail = {"watchdog"}
    assert await engine_app.async_ensure(hass) == "http://engine-host:8080"


async def test_postal_union_setting_restarts_the_engine(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    await engine_app.async_ensure(hass, postal_union=False)
    assert supervisor.calls == ["options", "restart"]
    assert supervisor.engine.options == {"postal_union": False, "browser_url": ""}


@pytest.mark.parametrize("refused", ["add_repository", "install", "start"])
async def test_failure_is_reported(hass, use, refused) -> None:
    use(Supervisor()).fail = {refused}
    with pytest.raises(AddonError):
        await engine_app.async_ensure(hass)


async def test_engine_that_never_answers(hass, use) -> None:
    use(Supervisor(installed=ENGINE_VERSION), answers=False)
    with pytest.raises(AddonError, match="does not answer"):
        await engine_app.async_ensure(hass)


async def test_removal(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    await engine_app.async_remove(hass)
    assert supervisor.calls == ["uninstall", "remove_repository"]


async def test_a_failed_removal_is_only_logged(hass, use, caplog) -> None:
    use(Supervisor(installed=ENGINE_VERSION)).fail = {"uninstall"}
    await engine_app.async_remove(hass)
    assert "could not be removed" in caplog.text


async def test_the_browser_is_installed_when_wanted(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    await engine_app.async_ensure(hass, browser=True)
    assert supervisor.calls == ["browser install", "browser watchdog", "browser start", "options", "restart"]
    assert supervisor.engine.options == {"postal_union": True, "browser_url": BROWSER_URL}
    supervisor.calls.clear()
    await engine_app.async_ensure(hass, browser=True)
    assert supervisor.calls == []
    assert await engine_app.async_browser_url(hass) == BROWSER_URL


async def test_no_address_without_a_running_browser(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    assert await engine_app.async_browser_url(hass) == ""
    supervisor.fail = {"browser info"}
    assert await engine_app.async_browser_url(hass) == ""


async def test_a_browser_installed_meanwhile_gets_its_watchdog(hass, use) -> None:
    """A reload during the installation asks for it again, and the Supervisor refuses the second one."""
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))

    async def install_addon(slug):
        supervisor.browser.version = BROWSER_VERSION
        raise SupervisorError("already installed")

    supervisor.install_addon = install_addon
    await engine_app.async_ensure(hass, browser=True)
    assert supervisor.calls == ["browser watchdog", "browser start", "options", "restart"]
    assert not ir.async_get(hass).async_get_issue(DOMAIN, "browser_unavailable")


async def test_a_browser_whose_installation_was_interrupted_gets_its_watchdog(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    supervisor.browser.version = BROWSER_VERSION  # installed, but Home Assistant restarted before the rest
    await engine_app.async_ensure(hass, browser=True)
    assert supervisor.calls == ["browser watchdog", "browser start", "options", "restart"]


async def test_the_browser_is_removed_when_no_longer_wanted(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True, browser=True))
    await engine_app.async_ensure(hass)
    assert supervisor.calls == ["browser uninstall", "options", "restart"]
    assert supervisor.engine.options["browser_url"] == ""


async def test_the_engine_works_without_its_browser(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True))
    supervisor.fail = {"browser install"}
    assert await engine_app.async_ensure(hass, browser=True) == "http://engine-host:8080"
    issues = ir.async_get(hass)
    assert "refused" in issues.async_get_issue(DOMAIN, "browser_unavailable").translation_placeholders["error"]
    supervisor.fail = set()
    await engine_app.async_ensure(hass, browser=True)
    assert not issues.async_get_issue(DOMAIN, "browser_unavailable")


async def test_an_old_engine_is_not_given_settings_it_does_not_know(hass, use) -> None:
    supervisor = use(Supervisor(installed="0.1000.0", running=True))
    supervisor.fail = {"update"}
    supervisor.engine.options = {"postal_union": True}
    await engine_app.async_ensure(hass, browser=True)
    assert "options" not in supervisor.calls


async def test_removal_with_the_browser(hass, use) -> None:
    supervisor = use(Supervisor(installed=ENGINE_VERSION, running=True, browser=True))
    await engine_app.async_remove(hass)
    assert supervisor.calls == ["browser uninstall", "uninstall", "remove_repository"]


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
    for readme in ("README.md", "README.fr.md"):
        assert f"{image}`" in (root / readme).read_text("utf-8")
