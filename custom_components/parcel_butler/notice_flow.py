"""Adding a notification: who is told, and of what."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigSubentryFlow, SubentryFlowResult
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .const import CONF_EVENTS, CONF_PHONES_ONLY, CONF_REMINDER, CONF_TARGETS, DEFAULT_EVENTS, DEFAULT_REMINDER, NOTICE_ORDER
from .notices import SCREEN, SERVICE, targets


class NotificationFlow(ConfigSubentryFlow):
    """One form, the same when adding a notification and later."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_notification()

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_notification()

    async def async_step_notification(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        names = targets(self.hass)
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_TARGETS]:
                errors[CONF_TARGETS] = "no_target"
            elif not user_input[CONF_EVENTS] and not user_input[CONF_REMINDER]:
                errors[CONF_EVENTS] = "no_event"
            else:
                title = ", ".join(names.get(target, "Home Assistant") for target in user_input[CONF_TARGETS])
                if self.source == SOURCE_RECONFIGURE:
                    return self.async_update_and_abort(
                        self._get_entry(), self._get_reconfigure_subentry(), data=user_input, title=title
                    )
                return self.async_create_entry(title=title, data=user_input)
        shown = user_input or (dict(self._get_reconfigure_subentry().data) if self.source == SOURCE_RECONFIGURE else {})
        options = [SelectOptionDict(value=key, label=name) for key, name in names.items()]
        options.append(SelectOptionDict(value=SCREEN, label="Home Assistant"))
        if CONF_TARGETS in shown:  # a phone that was removed can no longer be chosen
            shown = {**shown, CONF_TARGETS: [t for t in shown[CONF_TARGETS] if t in names or t == SCREEN]}
        # Only useful to groups of the configuration file, which are services.
        groups = any(name.startswith(f"{SERVICE}:") for name in names)
        schema = vol.Schema({
            vol.Required(CONF_TARGETS, default=[]): SelectSelector(SelectSelectorConfig(
                options=options, multiple=True, mode=SelectSelectorMode.DROPDOWN,
            )),
            **({vol.Required(CONF_PHONES_ONLY, default=False): bool} if groups else {}),
            vol.Required(CONF_EVENTS, default=list(DEFAULT_EVENTS)): SelectSelector(SelectSelectorConfig(
                options=list(NOTICE_ORDER), multiple=True, mode=SelectSelectorMode.LIST, translation_key="notification_event",
            )),
            vol.Required(CONF_REMINDER, default=DEFAULT_REMINDER): bool,
        })
        return self.async_show_form(
            step_id="notification", errors=errors, data_schema=self.add_suggested_values_to_schema(schema, shown),
        )
