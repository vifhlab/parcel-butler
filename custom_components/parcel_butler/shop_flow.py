"""Adding an account at a shop, on top of the mailboxes."""

from __future__ import annotations

import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigSubentryFlow, SubentryFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_SHOP, CONF_SITE, CONF_TOKEN
from .manager import shop_session
from .shops import AMAZON, NAMES, VINTED_GO, ShopAuthError, ShopCaptchaError, ShopError, ShopPageError
from .shops.amazon import SITES, site_for
from .shops.amazon_auth import AmazonAuth
from .shops.vinted_go import VintedGo

_EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="email"))
_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class ShopFlow(ConfigSubentryFlow):
    """An account at a shop."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Which shop?"""
        return self.async_show_menu(step_id="user", menu_options=[AMAZON, VINTED_GO])

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Sign in again."""
        self._data = dict(self._get_reconfigure_subentry().data)
        return await (self.async_step_amazon() if self._data[CONF_SHOP] == AMAZON else self.async_step_vinted_go())

    def _known(self) -> bool:
        """Is this account already read?"""
        if self.source == SOURCE_RECONFIGURE:
            return False
        return any(s.unique_id == self._unique_id for s in self._get_entry().subentries.values())

    @property
    def _unique_id(self) -> str:
        return f"{self._data[CONF_SHOP]}:{self._data[CONF_EMAIL]}"

    def _done(self, token: str) -> SubentryFlowResult:
        # `signed_in` changes at every sign-in: that tells the integration to reload.
        data = {**self._data, CONF_TOKEN: token, "signed_in": time.time()}
        title = f"{NAMES[data[CONF_SHOP]]} ({data[CONF_EMAIL]})"
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(), self._get_reconfigure_subentry(), data=data, title=title, unique_id=self._unique_id
            )
        return self.async_create_entry(title=title, data=data, unique_id=self._unique_id)

    async def async_step_amazon(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The password and the code are used once, and not kept."""
        errors: dict[str, str] = {}
        said = ""
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            self._data = {CONF_SHOP: AMAZON, CONF_SITE: user_input[CONF_SITE], CONF_EMAIL: email.lower()}
            if self._known():
                return self.async_abort(reason="already_configured")
            try:
                async with shop_session(self.hass, cookies=True) as session:
                    token = await AmazonAuth(session).async_login(
                        email, user_input[CONF_PASSWORD], user_input["code"].replace(" ", "")
                    )
            except ShopCaptchaError:
                errors["base"] = "shop_captcha"
            except ShopPageError as err:
                errors["base"], said = "amazon_page", str(err)
            except ShopAuthError as err:
                errors["base"], said = "amazon_auth", str(err)
            except ShopError:
                errors["base"] = "shop_unreachable"
            else:
                return self._done(token)
        schema = vol.Schema({
            vol.Required(CONF_SITE): SelectSelector(
                SelectSelectorConfig(options=list(SITES), mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Required(CONF_EMAIL): _EMAIL, vol.Required(CONF_PASSWORD): _PASSWORD, vol.Required("code"): str,
        })
        return self.async_show_form(
            step_id="amazon", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_SITE: site_for(self.hass.config.country), **self._data}
            ),
            description_placeholders={"said": said},
        )

    async def async_step_vinted_go(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Vinted Go sends a link by mail."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._data = {CONF_SHOP: VINTED_GO, CONF_EMAIL: user_input[CONF_EMAIL].strip().lower()}
            if self._known():
                return self.async_abort(reason="already_configured")
            try:
                async with shop_session(self.hass) as session:
                    await VintedGo({}).async_send_link(session, self._data[CONF_EMAIL])
            except ShopError:
                errors["base"] = "shop_unreachable"
            else:
                return await self.async_step_vinted_go_link()
        return self.async_show_form(
            step_id="vinted_go", errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema({vol.Required(CONF_EMAIL): _EMAIL}), self._data),
        )

    async def async_step_vinted_go_link(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                async with shop_session(self.hass) as session:
                    return self._done(await VintedGo({}).async_sign_in(session, user_input["link"]))
            except ShopAuthError:
                errors["link"] = "vinted_go_link"
            except ShopError:
                errors["base"] = "shop_unreachable"
        return self.async_show_form(
            step_id="vinted_go_link", errors=errors, data_schema=vol.Schema({vol.Required("link"): str}),
            description_placeholders={"email": self._data[CONF_EMAIL]},
        )
