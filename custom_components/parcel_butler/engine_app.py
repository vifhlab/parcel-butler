"""The "Parcel Engine" and "Parcel Browser" apps, which the user installs: found, looked after, and named when missing.

Nothing is changed in the Supervisor without the user's confirmation: see `repairs.py` and the settings.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
import logging
from typing import TYPE_CHECKING, Any

from aiohasupervisor import SupervisorError, SupervisorNotFoundError
from aiohasupervisor.models import AddonState
from awesomeversion import AwesomeVersion

from homeassistant.components.hassio import AddonError, AddonManager, get_supervisor_client
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import (
    APP_NAMES,
    APP_PAGES,
    APP_SLUGS,
    BROWSER_PORT,
    BROWSER_VERSION,
    CONF_POSTAL_UNION,
    DOMAIN,
    ENGINE_PORT,
    ENGINE_VERSION,
)

if TYPE_CHECKING:
    from .manager import ParcelButlerEntry

_LOGGER = logging.getLogger(__name__)
OPTION_BROWSER_URL = "browser_url"
ENGINE, BROWSER = APP_NAMES
VERSIONS = {ENGINE: ENGINE_VERSION, BROWSER: BROWSER_VERSION}
PORTS = {ENGINE: ENGINE_PORT, BROWSER: BROWSER_PORT}
# The issues that a confirmation fixes.
OUTDATED, STOPPED, SETTINGS = "apps_outdated", "apps_stopped", "engine_settings"


@dataclass(frozen=True)
class App:
    """An installed app."""

    key: str
    version: str
    running: bool
    url: str
    options: Mapping[str, Any]

    @property
    def outdated(self) -> bool:
        """Older than what this version of the integration was made for. It still serves meanwhile."""
        return AwesomeVersion(self.version) < AwesomeVersion(VERSIONS[self.key])


async def async_look(hass: HomeAssistant) -> dict[str, App]:
    """Those of our apps that are installed. Raises AddonError if the Supervisor does not tell."""
    addons, found = get_supervisor_client(hass).addons, {}
    try:
        installed = {addon.slug for addon in await addons.list()}
        for key, slug in APP_SLUGS.items():
            if slug in installed:
                info = await addons.addon_info(slug)
                found[key] = App(
                    key, str(info.version), info.state is AddonState.STARTED, f"http://{info.hostname}:{PORTS[key]}", dict(info.options)
                )
    except SupervisorNotFoundError:
        found.pop(key, None)  # uninstalled in the meantime
    except SupervisorError as err:
        raise AddonError(f"The apps could not be listed: {err}") from err
    return found


def new_options(apps: Mapping[str, App], postal_union: bool) -> dict[str, Any] | None:
    """The options that the engine should have, None if it has them."""
    if not (engine := apps.get(ENGINE)):
        return None
    browser = apps.get(BROWSER)
    wanted = {CONF_POSTAL_UNION: postal_union, OPTION_BROWSER_URL: browser.url if browser else ""}
    # An older engine does not know the newer options: leave them out.
    options = {**engine.options, **{key: value for key, value in wanted.items() if key in engine.options}}
    return None if options == engine.options else options


def _manager(hass: HomeAssistant, key: str) -> AddonManager:
    return AddonManager(hass, _LOGGER, APP_NAMES[key], APP_SLUGS[key])


async def async_fix(hass: HomeAssistant, issue: str, postal_union: bool) -> None:
    """Do what the user has just confirmed, for the apps that are already installed. Raises AddonError."""
    apps = await async_look(hass)
    if issue == SETTINGS:
        if options := new_options(apps, postal_union):
            manager = _manager(hass, ENGINE)
            await manager.async_configure_addon(options)
            if apps[ENGINE].running:
                await manager.async_restart_addon()
        return
    for app in apps.values():
        manager = _manager(hass, app.key)
        if issue == STOPPED and not app.running:
            await manager.async_start_addon()
        elif issue == OUTDATED and app.outdated:
            try:
                # The Supervisor may not have read the repository since the integration was updated.
                await get_supervisor_client(hass).store.reload()
            except SupervisorError as err:
                raise AddonError(f"The app store could not be read again: {err}") from err
            await manager.async_update_addon()
            if (after := (await async_look(hass)).get(app.key)) and after.outdated:
                raise AddonError(f"{APP_NAMES[app.key]} is still at version {after.version}")


@dataclass
class Watch:
    """Looks at the apps every minute, and tells the user what is missing or waits for them. Changes nothing itself."""

    hass: HomeAssistant
    entry: ParcelButlerEntry
    _before: tuple[Any, ...] | None = None
    _stopped: set[str] = field(default_factory=set)

    async def async_check(self, _: datetime | None = None) -> None:
        manager = self.entry.runtime_data
        try:
            apps = await async_look(self.hass)
        except AddonError as err:
            _LOGGER.debug("%s", err)
            return
        engine, browser = apps.get(ENGINE), apps.get(BROWSER)
        options = new_options(apps, self.entry.options.get(CONF_POSTAL_UNION, True))
        linked = bool(engine and browser and engine.options.get(OPTION_BROWSER_URL) == browser.url)
        # An app also stops for a moment when it is updated or restarted: only tell what lasts.
        stopped = {app.key for app in apps.values() if not app.running}
        lasting, self._stopped = stopped & self._stopped, stopped

        manager.async_set_apps(
            versions={key: app.version for key, app in apps.items()},
            browser_url=browser.url if browser and browser.running and linked else "", linked=linked,
            engine_down=not engine or ENGINE in lasting,
        )
        missing = manager.missing_apps
        for key in APP_NAMES:
            self._tell(
                f"{key}_missing", key in missing, ir.IssueSeverity.ERROR if key == ENGINE else ir.IssueSeverity.WARNING,
                url=APP_PAGES[key], carriers=manager.browser_carriers,
            )
        self._tell(STOPPED, lasting, ir.IssueSeverity.ERROR, fix=True, apps=_listed(lasting))
        outdated = {app.key for app in apps.values() if app.outdated}
        self._tell(OUTDATED, outdated, ir.IssueSeverity.WARNING, fix=True, apps=_listed(outdated))
        self._tell(SETTINGS, options, ir.IssueSeverity.WARNING, fix=True)

        before, self._before = self._before, (engine.version if engine else "", linked, not stopped)
        if self._before != before and engine and engine.running:
            # A newer engine, or one that has its browser: ask again for what failed, without waiting.
            self.entry.async_create_background_task(self.hass, manager.async_retry(), f"{DOMAIN}_retry")

    @callback
    def _tell(self, issue: str, wanted: object, severity: ir.IssueSeverity, fix: bool = False, url: str = "", **about: str) -> None:
        if not wanted:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            self.hass, DOMAIN, issue, is_fixable=fix, severity=severity, learn_more_url=url or None, translation_key=issue,
            translation_placeholders={**about, **({"url": url} if url else {})}, data={"entry_id": self.entry.entry_id} if fix else None,
        )


def _listed(keys: set[str]) -> str:
    return ", ".join(name for key, name in APP_NAMES.items() if key in keys)
