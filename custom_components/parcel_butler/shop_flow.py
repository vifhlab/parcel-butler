"""Adding an account at a shop or a carrier, on top of the mailboxes."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigSubentryFlow, SubentryFlowResult
from homeassistant.const import CONF_EMAIL
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_ACCOUNT, CONF_SHOP, CONF_SITE, CONF_TOKEN
from .manager import shop_session
from .shops import AMAZON, CONF_MARKET, DHL, INPOST, NAMES, POSTNL, VINTED_GO, ShopAuthError, ShopError
from .shops.amazon import SITES, site_for
from .shops.amazon_auth import AmazonAuth, SignIn, code_in
from .shops.browser import SignIn as BrowserSignIn
from .shops.dhl_account import DhlAccount
from .shops.inpost import MARKETS, InPost
from .shops.postnl import PostNL
from .shops.vinted_go import VintedGo

_CARRIERS = {DHL: DhlAccount, INPOST: InPost, POSTNL: PostNL}
_EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="email"))


class ShopFlow(ConfigSubentryFlow):
    """An account at a shop."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._sign_in: SignIn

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
        """Which account? The address only names it here."""
        if user_input is not None:
            self._data = {
                CONF_SHOP: AMAZON, CONF_SITE: user_input[CONF_SITE], CONF_EMAIL: user_input[CONF_EMAIL].strip().lower()
            }
            if self._known():
                return self.async_abort(reason="already_configured")
            self._sign_in = SignIn(SITES[self._data[CONF_SITE]])
            return await self.async_step_amazon_link()
        schema = vol.Schema({
            vol.Required(CONF_SITE): SelectSelector(
                SelectSelectorConfig(options=list(SITES), mode=SelectSelectorMode.DROPDOWN)
            ),
            vol.Required(CONF_EMAIL): _EMAIL,
        })
        return self.async_show_form(
            step_id="amazon",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_SITE: site_for(self.hass.config.country), **self._data}
            ),
        )

    async def async_step_amazon_link(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The user signs in at Amazon, then gives the address of the page where that ends."""
        errors: dict[str, str] = {}
        said = ""
        if user_input is not None:
            if not (code := code_in(user_input["link"])):
                errors["link"] = "amazon_link"
            else:
                try:
                    async with shop_session(self.hass) as session:
                        return self._done(await AmazonAuth(session).async_register(self._sign_in, code))
                except ShopAuthError as err:
                    errors["base"], said = "amazon_auth", str(err)
                    self._sign_in = SignIn(SITES[self._data[CONF_SITE]])  # a code is only good once
                except ShopError:
                    errors["base"] = "shop_unreachable"
        return self.async_show_form(
            step_id="amazon_link", errors=errors, data_schema=vol.Schema({vol.Required("link"): str}),
            description_placeholders={"said": said, "url": self._sign_in.url},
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


class CarrierFlow(ConfigSubentryFlow):
    """The user's own account at a carrier. They sign in on its site, then give the address of the page where that ends."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._sign_in: BrowserSignIn

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Which carrier?"""
        return self.async_show_menu(step_id="user", menu_options=list(_CARRIERS))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Sign in again."""
        self._data = dict(self._get_reconfigure_subentry().data)
        steps = {DHL: self.async_step_dhl, INPOST: self.async_step_inpost, POSTNL: self.async_step_postnl}
        return await steps[self._data[CONF_SHOP]]()

    def _done(self, token: str, kept: dict[str, str]) -> SubentryFlowResult:
        # `signed_in` changes at every sign-in: that tells the integration to reload.
        data = {**self._data, **kept, CONF_TOKEN: token, "signed_in": time.time()}
        name, account = NAMES[data[CONF_SHOP]], data[CONF_ACCOUNT]
        title, unique_id = f"{name} ({account})" if account else name, f"{data[CONF_SHOP]}:{account}"
        current = self._get_reconfigure_subentry() if self.source == SOURCE_RECONFIGURE else None
        if any(s.unique_id == unique_id and s is not current for s in self._get_entry().subentries.values()):
            return self.async_abort(reason="already_configured")
        if current:
            return self.async_update_and_abort(self._get_entry(), current, data=data, title=title, unique_id=unique_id)
        return self.async_create_entry(title=title, data=data, unique_id=unique_id)

    async def _async_link(self, step: str, start: Callable[[], BrowserSignIn], user_input: dict[str, Any] | None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        said = ""
        if user_input is None:
            self._sign_in = start()
        elif not (code := self._sign_in.code_in(user_input["link"])):
            errors["link"] = f"{step}_link"
        else:
            try:
                async with shop_session(self.hass) as session:
                    return self._done(*await _CARRIERS[step].async_sign_in(session, self._sign_in, code))
            except ShopError as err:
                errors["base"], said = "carrier_auth" if isinstance(err, ShopAuthError) else "carrier_unreachable", str(err)
                self._sign_in = start()  # a code is only good once, and may have been used
        return self.async_show_form(
            step_id=f"{step}_link", errors=errors, data_schema=vol.Schema({vol.Required("link"): str}),
            description_placeholders={"said": said, "url": self._sign_in.url, "end": self._sign_in.service.ends_at},
        )

    async def async_step_dhl(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """What to know before: there is nothing to enter."""
        if user_input is None:
            return self.async_show_form(step_id=DHL, data_schema=vol.Schema({}))
        self._data = {CONF_SHOP: DHL}
        return await self.async_step_dhl_link()

    async def async_step_dhl_link(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_link(DHL, DhlAccount.sign_in, user_input)

    async def async_step_inpost(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """In which country is the account?"""
        if user_input is not None:
            self._data = {CONF_SHOP: INPOST, CONF_MARKET: user_input[CONF_MARKET].upper()}
            return await self.async_step_inpost_link()
        country = self._data.get(CONF_MARKET) or self.hass.config.country
        schema = vol.Schema({
            vol.Required(CONF_MARKET): SelectSelector(
                SelectSelectorConfig(options=[m.lower() for m in MARKETS], translation_key=CONF_MARKET)
            ),
        })
        return self.async_show_form(
            step_id=INPOST,
            data_schema=self.add_suggested_values_to_schema(schema, {CONF_MARKET: country.lower()} if country in MARKETS else {}),
        )

    async def async_step_inpost_link(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        market, language = self._data[CONF_MARKET], self.hass.config.language
        return await self._async_link(INPOST, lambda: InPost.sign_in(market, language), user_input)

    async def async_step_postnl(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """What to know before: there is nothing to enter."""
        if user_input is None:
            return self.async_show_form(step_id=POSTNL, data_schema=vol.Schema({}))
        self._data = {CONF_SHOP: POSTNL}
        return await self.async_step_postnl_link()

    async def async_step_postnl_link(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._async_link(POSTNL, PostNL.sign_in, user_input)
