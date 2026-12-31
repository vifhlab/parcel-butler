"""What the user confirms before anything changes in the apps: update them, start them, or give the engine its settings."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .const import CONF_POSTAL_UNION
from .manager import ParcelButlerEntry

_LOGGER = logging.getLogger(__name__)


class AppsFlow(RepairsFlow):
    """Asks, does it while the user waits, then says if it failed."""

    def __init__(self, issue: str, entry_id: str) -> None:
        self._issue, self._entry_id = issue, entry_id
        self._work: asyncio.Task[None] | None = None
        self._waiting: asyncio.Task[None] | None = None
        self._error = ""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            return await self.async_step_work()
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}))

    async def async_step_work(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if self._waiting is None:
            # Closing the window stops the waiting, not the work: no app is left half updated.
            work = self._work = self.hass.async_create_task(self._async_work(), eager_start=False)

            async def wait() -> None:
                await asyncio.wait([work])

            self._waiting = self.hass.async_create_task(wait(), eager_start=False)
        if not self._waiting.done():
            return self.async_show_progress(step_id="work", progress_action="work", progress_task=self._waiting)
        return self.async_show_progress_done(next_step_id="failed" if self._error else "done")

    async def _async_work(self) -> None:
        from homeassistant.components.hassio import AddonError  # noqa: PLC0415

        from .engine_app import async_fix  # noqa: PLC0415

        entry: ParcelButlerEntry | None = self.hass.config_entries.async_get_entry(self._entry_id)
        if not entry:
            return  # removed in the meantime
        try:
            await async_fix(self.hass, self._issue, entry.options.get(CONF_POSTAL_UNION, True))
        except AddonError as err:
            _LOGGER.error("%s", err)
            self._error = str(err)
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data.watch:
            await entry.runtime_data.watch.async_check()

    async def async_step_failed(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return self.async_abort(reason="failed", description_placeholders={"error": self._error})

    async def async_step_done(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return self.async_create_entry(data={})


async def async_create_fix_flow(hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None) -> RepairsFlow:
    assert data
    return AppsFlow(issue_id, data["entry_id"])
