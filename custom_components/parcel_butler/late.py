"""What only Home Assistant OS has."""

from __future__ import annotations

from types import ModuleType

from homeassistant.core import HomeAssistant
from homeassistant.helpers.importlib import async_import_module


async def async_engine_app(hass: HomeAssistant) -> ModuleType:
    """The module that looks after the apps. It needs the Supervisor, and its files are not read on the event loop."""
    return await async_import_module(hass, f"{__package__}.engine_app")
