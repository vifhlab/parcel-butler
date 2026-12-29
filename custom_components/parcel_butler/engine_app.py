"""The "Parcel Engine" and "Parcel Browser" apps: installed, updated, started and removed through the Supervisor."""

from __future__ import annotations

import asyncio
import logging

from aiohasupervisor import SupervisorError
from aiohasupervisor.models import AddonsOptions, StoreAddRepository
from awesomeversion import AwesomeVersion

from homeassistant.components.hassio import (
    AddonError,
    AddonInfo,
    AddonManager,
    AddonState,
    get_supervisor_client,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.singleton import singleton

from .const import (
    BROWSER_APP_SLUG,
    BROWSER_PORT,
    BROWSER_VERSION,
    CONF_POSTAL_UNION,
    DOMAIN,
    ENGINE_APP_SLUG,
    ENGINE_PORT,
    ENGINE_REPOSITORY,
    ENGINE_REPOSITORY_SLUG,
    ENGINE_VERSION,
)
from .engine import Engine, EngineError

_LOGGER = logging.getLogger(__name__)
_REPOSITORY_SECONDS = 90
_START_SECONDS = 120
_PAUSE = 2
OPTION_BROWSER_URL = "browser_url"


@singleton(f"{DOMAIN}_engine_app")
def _manager(hass: HomeAssistant) -> AddonManager:
    return AddonManager(hass, _LOGGER, "Parcel Engine", ENGINE_APP_SLUG)


@singleton(f"{DOMAIN}_browser_app")
def _browser(hass: HomeAssistant) -> AddonManager:
    return AddonManager(hass, _LOGGER, "Parcel Browser", BROWSER_APP_SLUG)


async def _async_add_repository(hass: HomeAssistant) -> None:
    """Make the app known to the Supervisor, which clones the repository. Does nothing if it already is."""
    store = get_supervisor_client(hass).store
    failure: SupervisorError | None = None
    try:
        async with asyncio.timeout(_REPOSITORY_SECONDS):
            while ENGINE_REPOSITORY_SLUG not in {r.slug for r in await store.repositories_list()}:
                if failure is None:
                    try:
                        await store.add_repository(StoreAddRepository(repository=ENGINE_REPOSITORY))
                    except SupervisorError as err:
                        # The clone can outlast the request: look again before giving up.
                        failure = err
                await asyncio.sleep(_PAUSE)
    except TimeoutError:
        raise AddonError(f"The app repository could not be added: {failure or 'timeout'}") from failure
    except SupervisorError as err:
        raise AddonError(f"The app repository could not be added: {err}") from err


async def _async_update(hass: HomeAssistant, manager: AddonManager, info: AddonInfo, version: str) -> None:
    """Bring an older app to the version this integration needs. The old one still serves if that fails."""
    if not info.version or AwesomeVersion(info.version) >= AwesomeVersion(version):
        return
    try:
        if not info.update_available:
            # The Supervisor has not read the repository since the integration was updated.
            await get_supervisor_client(hass).store.reload()
        await manager.async_schedule_update_addon()
    except (AddonError, SupervisorError) as err:
        _LOGGER.warning("%s could not be updated to %s: %s", manager.addon_name, version, err)


async def _async_watch(hass: HomeAssistant, manager: AddonManager) -> None:
    """Have the Supervisor start the app again when it crashes. The app works without that."""
    try:
        await get_supervisor_client(hass).addons.set_addon_options(manager.addon_slug, AddonsOptions(watchdog=True))
    except SupervisorError as err:
        _LOGGER.warning("The watchdog of %s could not be turned on: %s", manager.addon_name, err)


async def _async_install(hass: HomeAssistant, manager: AddonManager, version: str, watchdog: bool = False) -> AddonInfo:
    """Install the app, or update it if it is older."""
    info = await manager.async_get_addon_info()
    if info.state is AddonState.NOT_INSTALLED:
        if not info.available:
            # Added to the repository since the Supervisor last read it.
            await get_supervisor_client(hass).store.reload()
        try:
            await manager.async_schedule_install_addon()
        except AddonError:
            # A reload during a long installation asks for it twice: the second one finds the app there.
            if (await manager.async_get_addon_info()).state is AddonState.NOT_INSTALLED:
                raise
        watchdog = True
    else:
        await _async_update(hass, manager, info, version)
    if watchdog:
        await _async_watch(hass, manager)
    return await manager.async_get_addon_info()


async def _async_browser_url(hass: HomeAssistant, wanted: bool, watchdog: bool) -> str:
    """Install and start the browser app, or remove it. Returns its address, empty without a browser.

    The engine works without it, for fewer carriers: a failure is reported, and tried again at the next start.
    """
    manager = _browser(hass)
    issue = "browser_unavailable"
    try:
        if not wanted:
            ir.async_delete_issue(hass, DOMAIN, issue)
            if (await manager.async_get_addon_info()).state is not AddonState.NOT_INSTALLED:
                await manager.async_uninstall_addon()
            return ""
        info = await _async_install(hass, manager, BROWSER_VERSION, watchdog)
        if info.state is not AddonState.RUNNING:
            await manager.async_schedule_start_addon()
            info = await manager.async_get_addon_info()
    except (AddonError, SupervisorError) as err:
        _LOGGER.error("%s", err)
        if wanted:
            ir.async_create_issue(
                hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key=issue, translation_placeholders={"error": str(err)},
            )
        return ""
    ir.async_delete_issue(hass, DOMAIN, issue)
    return f"http://{info.hostname}:{BROWSER_PORT}"


async def async_ensure(
    hass: HomeAssistant, postal_union: bool = True, watchdog: bool = False, browser: bool = False
) -> str:
    """Install, update, set and start the engine as needed, with its browser if wanted. Returns its address once it answers.

    The watchdog of each app is turned on when it is new, that of the engine also if asked. Otherwise the user's choice is kept.
    """
    manager = _manager(hass)
    # First, because older Supervisor clients cannot describe an app whose repository is unknown.
    await _async_add_repository(hass)
    info = await _async_install(hass, manager, ENGINE_VERSION, watchdog)
    # Until the engine knows its browser, that one is new, even if a restart interrupted its installation.
    new_browser = info.options.get(OPTION_BROWSER_URL) == ""
    browser_url = await _async_browser_url(hass, browser, new_browser)
    wanted = {CONF_POSTAL_UNION: postal_union, OPTION_BROWSER_URL: browser_url}
    # An engine that could not be updated does not know the newer settings: leave them out.
    options = {**info.options, **{key: value for key, value in wanted.items() if key in info.options}}
    if options != info.options:
        await manager.async_configure_addon(options)
        if info.state is AddonState.RUNNING:
            await manager.async_schedule_restart_addon()
            info = await manager.async_get_addon_info()
    if info.state is not AddonState.RUNNING:
        await manager.async_schedule_start_addon()
        info = await manager.async_get_addon_info()

    url = f"http://{info.hostname}:{ENGINE_PORT}"
    engine = Engine(async_get_clientsession(hass), url)
    last: EngineError | None = None
    try:
        async with asyncio.timeout(_START_SECONDS):
            while True:
                try:
                    await engine.check()
                except EngineError as err:
                    last = err
                else:
                    return url
                await asyncio.sleep(_PAUSE)
    except TimeoutError:
        raise AddonError(f"Parcel Engine started but does not answer: {last or 'timeout'}") from last


async def async_browser_url(hass: HomeAssistant) -> str:
    """The address of the browser app, empty if it does not run."""
    try:
        info = await _browser(hass).async_get_addon_info()
    except AddonError:
        return ""
    return f"http://{info.hostname}:{BROWSER_PORT}" if info.state is AddonState.RUNNING else ""


async def async_remove(hass: HomeAssistant) -> None:
    """Remove the apps and their repository: they only serve this integration."""
    try:
        for manager in (_browser(hass), _manager(hass)):
            if (await manager.async_get_addon_info()).state is not AddonState.NOT_INSTALLED:
                await manager.async_uninstall_addon()
        store = get_supervisor_client(hass).store
        if ENGINE_REPOSITORY_SLUG in {r.slug for r in await store.repositories_list()}:
            await store.remove_repository(ENGINE_REPOSITORY_SLUG)
    except (AddonError, SupervisorError) as err:
        _LOGGER.error("Parcel Engine could not be removed, uninstall it from the app list: %s", err)
