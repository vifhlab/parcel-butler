"""The "Parcel Engine" app: installed, updated, started and removed by the integration, through the Supervisor."""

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
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.singleton import singleton

from .const import (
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


@singleton(f"{DOMAIN}_engine_app")
def _manager(hass: HomeAssistant) -> AddonManager:
    return AddonManager(hass, _LOGGER, "Parcel Engine", ENGINE_APP_SLUG)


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


async def _async_update(hass: HomeAssistant, info: AddonInfo) -> None:
    """Bring an older engine to the version this integration needs. The old one still serves if that fails."""
    if not info.version or AwesomeVersion(info.version) >= AwesomeVersion(ENGINE_VERSION):
        return
    try:
        if not info.update_available:
            # The Supervisor has not read the repository since the integration was updated.
            await get_supervisor_client(hass).store.reload()
        await _manager(hass).async_schedule_update_addon()
    except (AddonError, SupervisorError) as err:
        _LOGGER.warning("Parcel Engine could not be updated to %s: %s", ENGINE_VERSION, err)


async def _async_watch(hass: HomeAssistant) -> None:
    """Have the Supervisor start the engine again when it crashes. The engine works without that."""
    try:
        await get_supervisor_client(hass).addons.set_addon_options(ENGINE_APP_SLUG, AddonsOptions(watchdog=True))
    except SupervisorError as err:
        _LOGGER.warning("The watchdog of Parcel Engine could not be turned on: %s", err)


async def async_ensure(hass: HomeAssistant, postal_union: bool = True, watchdog: bool = False) -> str:
    """Install, update, set and start the engine as needed. Returns its address once it answers.

    The watchdog is turned on with a new engine, or if asked. Otherwise the user's choice is kept.
    """
    manager = _manager(hass)
    # First, because older Supervisor clients cannot describe an app whose repository is unknown.
    await _async_add_repository(hass)
    info = await manager.async_get_addon_info()
    if info.state is AddonState.NOT_INSTALLED:
        await manager.async_schedule_install_addon()
        watchdog = True
    else:
        await _async_update(hass, info)
    if watchdog:
        await _async_watch(hass)
    info = await manager.async_get_addon_info()
    if info.options.get(CONF_POSTAL_UNION, True) != postal_union:
        await manager.async_configure_addon({CONF_POSTAL_UNION: postal_union})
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


async def async_remove(hass: HomeAssistant) -> None:
    """Remove the app and its repository: they only serve this integration."""
    manager = _manager(hass)
    try:
        if (await manager.async_get_addon_info()).state is not AddonState.NOT_INSTALLED:
            await manager.async_uninstall_addon()
        store = get_supervisor_client(hass).store
        if ENGINE_REPOSITORY_SLUG in {r.slug for r in await store.repositories_list()}:
            await store.remove_repository(ENGINE_REPOSITORY_SLUG)
    except (AddonError, SupervisorError) as err:
        _LOGGER.error("Parcel Engine could not be removed, uninstall it from the app list: %s", err)
