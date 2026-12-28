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
    ENGINE_APP_SLUG,
    ENGINE_REPOSITORY,
    ENGINE_REPOSITORY_SLUG,
    ENGINE_VERSION,
)
from custom_components.parcel_butler.engine import EngineUnreachable
from homeassistant.components.hassio import AddonError


class Supervisor:
    """What the Supervisor remembers, and the calls that change something."""

    def __init__(self, *, installed: str | None = None, running: bool = False) -> None:
        self.known = installed is not None
        self.version = installed
        self.latest = installed or ENGINE_VERSION
        self.running = running
        self.watchdog = False
        self.options = {"postal_union": True}
        self.calls: list[str] = []
        self.fail: set[str] = set()
        self.store = self.addons = self.backups = self

    def _do(self, call: str) -> None:
        self.calls.append(call)
        if call in self.fail:
            raise SupervisorError(f"{call} refused")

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
        self.latest = ENGINE_VERSION

    async def addon_info(self, slug):
        assert slug == ENGINE_APP_SLUG
        if not self.known:
            raise SupervisorNotFoundError("unknown")
        return SimpleNamespace(
            installed=self.version is not None, available=True, version=self.version, options=dict(self.options),
            update_available=self.version != self.latest, hostname="engine-host",
            state=AddonState.STARTED if self.running else AddonState.STOPPED, to_dict=dict,
        )

    async def addon_availability(self, slug):
        pass

    async def partial_backup(self, options):
        self._do("backup")

    async def install_addon(self, slug):
        self._do("install")
        self.version = self.latest

    async def update_addon(self, slug, options):
        self._do("update")
        self.version = self.latest

    async def set_addon_options(self, slug, options):
        if options.watchdog is not None:
            assert options.to_dict() == {"watchdog": True}  # and the app keeps its settings
            self._do("watchdog")
            self.watchdog = True
            return
        self._do("options")
        self.options = dict(options.config)

    async def start_addon(self, slug):
        self._do("start")
        self.running = True

    async def restart_addon(self, slug):
        self._do("restart")

    async def uninstall_addon(self, slug):
        self._do("uninstall")
        self.version, self.running = None, False


@pytest.fixture
def use(monkeypatch):
    """Puts a Supervisor in place. The engine answers when it runs, unless `answers` is false."""

    def put(supervisor: Supervisor, answers: bool = True) -> Supervisor:
        async def check(engine) -> None:
            if not (answers and supervisor.running):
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
    assert supervisor.options == {"postal_union": False}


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


def test_the_app_is_the_one_in_this_repository() -> None:
    """The Supervisor derives the prefix of the app from the repository's address."""
    config = yaml.safe_load((Path(__file__).parents[1] / "parcel_engine" / "config.yaml").read_text("utf-8"))
    assert ENGINE_APP_SLUG == f"{hashlib.sha1(ENGINE_REPOSITORY.lower().encode()).hexdigest()[:8]}_{config['slug']}"
    assert config["version"] == ENGINE_VERSION
    dockerfile = (Path(__file__).parents[1] / "parcel_engine" / "Dockerfile").read_text("utf-8")
    assert f"universal-parcel-scraper:{ENGINE_VERSION}" in dockerfile
