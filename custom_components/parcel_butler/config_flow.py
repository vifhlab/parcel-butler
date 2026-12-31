"""The setup: the engine, then as many mailboxes as wanted."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
import logging
import time
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.hassio import is_hassio
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    APP_PAGES,
    CONF_ACCOUNT,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_ENGINE_APP,
    CONF_ENGINE_TOKEN,
    CONF_ENGINE_URL,
    CONF_FOLDERS,
    CONF_GIFT_HIDE_SHOP,
    CONF_GIFT_MODE,
    CONF_KEEP_DAYS,
    CONF_KEEP_UNCONFIRMED,
    CONF_LOG_IGNORED,
    CONF_LOOKBACK_DAYS,
    CONF_POSTAL_UNION,
    CONF_POSTCODE,
    CONF_PROVIDER,
    CONF_SCAN_MINUTES,
    CONF_SHARE_MAILS,
    CONF_SHOP,
    CONF_SHOW_ORDERED,
    CONF_SHOW_UNNUMBERED,
    CONF_SITE,
    CONF_TENANT,
    CONF_TOKEN,
    DEFAULT_GIFT_HIDE_SHOP,
    DEFAULT_GIFT_MODE,
    DEFAULT_KEEP_DAYS,
    DEFAULT_KEEP_UNCONFIRMED,
    DEFAULT_LOG_IGNORED,
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SCAN_MINUTES,
    DEFAULT_SHARE_MAILS,
    DEFAULT_SHOW_ORDERED,
    DEFAULT_SHOW_UNNUMBERED,
    DOMAIN,
    ENGINE_PORT,
    MICROSOFT_CLIENT_ID,
    SUBENTRY_CARRIER,
    SUBENTRY_MAILBOX,
    SUBENTRY_NOTIFICATION,
    SUBENTRY_SHOP,
    UNSET_LOG_IGNORED,
)
from .engine import Engine, EngineAuthError, EngineError
from .ignored import async_download_link, ignored_mails
from .late import async_engine_app
from .mail.imap import MailAuthError, MailError, MailFolderError, check
from .mail.providers import PROVIDERS, listed_for
from .microsoft import LINK_SCOPE, SCOPE, Code, Microsoft
from .notice_flow import NotificationFlow
from .shop_flow import BY_CODE, CarrierFlow, CarrierSteps, ShopFlow, ShopSteps
from .shops import AMAZON, CONF_MARKET, VINTED_GO, ShopError
from .shops.amazon import SITES
from .shops.amazon_auth import SignIn
from .shops.vinted_go import VintedGo
from .signin import SignInError
from .sources import Mailbox, ShopAccount, account_from, async_sign_out, shop_session

_LOGGER = logging.getLogger(__name__)
ENGINE_SECONDS = 20  # that an app may take to answer once started, while the user waits

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="email"))
_FOLDERS = TextSelector(TextSelectorConfig(multiple=True))
# What a sign-in saves, and a password does not need.
_SIGN_IN = (CONF_TOKEN, CONF_CLIENT_ID, CONF_CLIENT_SECRET, "signed_in")

GUIDE = "https://github.com/vifhlab/parcel-butler/blob/main/"
# The part of the guide on folder names, per provider: README.md, then README.fr.md.
FOLDER_GUIDES = {
    "gmail": ("folders-with-gmail", "dossiers-avec-gmail"),
    "outlook": ("folders-with-outlook", "dossiers-avec-outlook"),
    "icloud": ("folders-with-icloud", "dossiers-avec-icloud"),
    "yahoo": ("folders-with-yahoo-and-aol", "dossiers-avec-yahoo-et-aol"),
    "aol": ("folders-with-yahoo-and-aol", "dossiers-avec-yahoo-et-aol"),
    "fastmail": ("folders-with-fastmail", "dossiers-avec-fastmail"),
    "ovh": ("folders-with-ovhcloud", "dossiers-avec-ovhcloud"),
}
OTHER_FOLDERS = ("folders-with-another-provider", "dossiers-avec-une-autre-messagerie")


def _count(least: int, most: int, unit: str) -> NumberSelector:
    """`unit` is translated."""
    return NumberSelector(NumberSelectorConfig(
        min=least, max=most, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement=unit, translation_key="duration",
    ))


def _guide(hass: HomeAssistant, sections: tuple[str, str]) -> str:
    """The guide in French for a Home Assistant in French, in English for the others."""
    french = hass.config.language.split("-")[0] == "fr"
    return f"{GUIDE}{'README.fr.md' if french else 'README.md'}#{sections[french]}"


async def _engine_errors(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    if not str(data[CONF_ENGINE_URL]).startswith(("http://", "https://")):
        return {CONF_ENGINE_URL: "invalid_url"}
    engine = Engine(async_get_clientsession(hass), data[CONF_ENGINE_URL], data.get(CONF_ENGINE_TOKEN, ""))
    try:
        await engine.check()
    except EngineAuthError:
        return {CONF_ENGINE_TOKEN: "engine_auth"}
    except EngineError:
        return {"base": "engine_unreachable"}
    return {}


_ENGINE_SCHEMA = {vol.Required(CONF_ENGINE_URL): str, vol.Optional(CONF_ENGINE_TOKEN): _PASSWORD}


def _settings_schema(app: bool = False, log_ignored: bool = DEFAULT_LOG_IGNORED) -> dict[vol.Marker, Any]:
    """The settings, the same when adding the integration and later.

    `app` adds that of the engine app, which has to restart: only later, and confirmed. One run with Docker has its own
    environment for it. `log_ignored`: whether this setting is on unless told otherwise.
    """
    return {
        vol.Optional(CONF_POSTCODE): str,
        **({vol.Required(CONF_POSTAL_UNION, default=True): bool} if app else {}),
        vol.Required(CONF_SHOW_ORDERED, default=DEFAULT_SHOW_ORDERED): bool,
        vol.Required(CONF_SHOW_UNNUMBERED, default=DEFAULT_SHOW_UNNUMBERED): bool,
        vol.Required(CONF_KEEP_UNCONFIRMED, default=DEFAULT_KEEP_UNCONFIRMED): bool,
        vol.Required(CONF_GIFT_MODE, default=DEFAULT_GIFT_MODE): bool,
        vol.Required(CONF_GIFT_HIDE_SHOP, default=DEFAULT_GIFT_HIDE_SHOP): bool,
        vol.Required(CONF_SHARE_MAILS, default=DEFAULT_SHARE_MAILS): bool,
        vol.Required(CONF_SCAN_MINUTES, default=DEFAULT_SCAN_MINUTES): _count(5, 240, "minutes"),
        vol.Required(CONF_KEEP_DAYS, default=DEFAULT_KEEP_DAYS): _count(1, 60, "days"),
        vol.Required(CONF_LOOKBACK_DAYS, default=DEFAULT_LOOKBACK_DAYS): _count(1, 60, "days"),
        vol.Required(CONF_LOG_IGNORED, default=log_ignored): bool,
    }


def _settings(answer: Mapping[str, Any]) -> dict[str, Any]:
    """What the form of the settings gives, ready to save."""
    counts = {key: int(answer[key]) for key in (CONF_KEEP_DAYS, CONF_SCAN_MINUTES, CONF_LOOKBACK_DAYS)}
    return {**answer, **counts, CONF_POSTCODE: answer.get(CONF_POSTCODE, "").strip()}


class MailboxSteps:
    """The sign-in at Microsoft and the check of a mailbox, the first time and the next ones."""

    _data: dict[str, Any]
    _code: Code | None = None
    _folders: list[str] = []  # noqa: RUF012
    _missing = ""
    _waiting: asyncio.Task[dict[str, Any]] | None = None
    _async_done: Callable[[], Any]

    def _folder_guide(self) -> dict[str, str]:
        return {"folders_url": _guide(self.hass, FOLDER_GUIDES.get(self._data[CONF_PROVIDER], OTHER_FOLDERS))}

    def _folder_list(self) -> SelectSelector:
        """The folders of the mailbox, to pick a real one instead of guessing its name."""
        return SelectSelector(
            SelectSelectorConfig(options=self._folders, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
        )

    async def _async_check(self, access_token: str = "") -> dict[str, str]:
        try:
            await self.hass.async_add_executor_job(check, account_from(self._data, access_token))
        except MailAuthError:
            return {"base": "mail_auth"}
        except MailFolderError as err:
            self._folders, self._missing = err.available, err.folder
            return {CONF_FOLDERS: "mail_folder"}
        except MailError:
            return {"base": "mail_unreachable"}
        return {}

    async def _async_signed_in(self, token: dict[str, Any]) -> SubentryFlowResult:
        """Signed in at Microsoft: can the mailbox be read?"""
        # `signed_in` changes at every sign-in: that tells the integration to reload.
        self._data.update({CONF_TOKEN: token, "signed_in": token["expires_at"]})
        errors = await self._async_check(token["access_token"])
        if CONF_FOLDERS in errors:
            return self._async_ask_folders(errors)
        if errors:
            return self.async_abort(reason=next(iter(errors.values())))
        return await self.async_step_microsoft_links()

    @callback
    def _async_ask_folders(self, errors: dict[str, str]) -> SubentryFlowResult:
        return self.async_show_form(
            step_id="folders", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_FOLDERS): self._folder_list()}),
                {CONF_FOLDERS: [f for f in self._data.get(CONF_FOLDERS, []) if f in self._folders]},
            ),
            description_placeholders={"folder": self._missing, **self._folder_guide()},
        )

    async def async_step_folders(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """A folder does not exist: pick another one, without signing in again."""
        self._data[CONF_FOLDERS] = (user_input or {}).get(CONF_FOLDERS) or ["INBOX"]
        return await self._async_signed_in(self._data[CONF_TOKEN])

    async def _async_microsoft(self, scope: str = SCOPE) -> dict[str, str]:
        """Ask Microsoft for a code, and wait until it is entered."""
        microsoft = Microsoft(async_get_clientsession(self.hass), self._data[CONF_CLIENT_ID], self._data[CONF_TENANT])
        try:
            self._code = await microsoft.code(scope)
        except SignInError as err:
            return {"base": str(err)}
        self._waiting = self.hass.async_create_task(microsoft.wait(self._code))
        return {}

    async def async_step_microsoft_code(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._code and self._waiting
        if self._waiting.done():
            return self.async_show_progress_done(next_step_id="microsoft_signed_in")
        return self.async_show_progress(
            step_id="microsoft_code", progress_action="microsoft_code", progress_task=self._waiting,
            description_placeholders={"url": self._code.url, "code": self._code.user_code},
        )

    async def async_step_microsoft_signed_in(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._waiting
        try:
            token = await self._waiting
        except SignInError as err:
            return self.async_abort(reason=str(err))
        return await self._async_signed_in(token)

    async def async_step_microsoft_links(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The mailbox can be read: does the user want the links too?"""
        return self.async_show_menu(step_id="microsoft_links", menu_options=["microsoft_allow_links", "microsoft_no_links"])

    async def async_step_microsoft_no_links(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._async_done()

    async def async_step_microsoft_allow_links(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """A second code, for the addresses of the mails."""
        if await self._async_microsoft(LINK_SCOPE):
            return await self.async_step_microsoft_links_failed()
        return await self.async_step_microsoft_links_code()

    async def async_step_microsoft_links_code(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._code and self._waiting
        if self._waiting.done():
            return self.async_show_progress_done(next_step_id="microsoft_links_allowed")
        return self.async_show_progress(
            step_id="microsoft_links_code", progress_action="microsoft_links_code", progress_task=self._waiting,
            description_placeholders={"url": self._code.url, "code": self._code.user_code},
        )

    async def async_step_microsoft_links_allowed(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._waiting
        microsoft = Microsoft(async_get_clientsession(self.hass), self._data[CONF_CLIENT_ID], self._data[CONF_TENANT])
        try:
            token = await microsoft.with_links(await self._waiting)
        except SignInError:
            return await self.async_step_microsoft_links_failed()
        # Another account may have entered this code.
        if await self._async_check(token["access_token"]):
            return await self.async_step_microsoft_links_failed()
        self._data[CONF_TOKEN] = token
        return self._async_done()

    async def async_step_microsoft_links_failed(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The mailbox can still be read, with the first code."""
        return self.async_show_menu(
            step_id="microsoft_links_failed", menu_options=["microsoft_allow_links", "microsoft_no_links"]
        )

    @callback
    def async_remove(self) -> None:
        if self._waiting and not self._waiting.done():
            self._waiting.cancel()


class SignInAgain(MailboxSteps, ShopSteps, CarrierSteps):
    """What Home Assistant asks for when a mailbox or an account refuses the sign-in.

    It only knows the integration as a whole: the first one that refuses is asked for, then the next one.
    """

    def __init__(self) -> None:
        self._data = {}
        self._refused: Mailbox | ShopAccount

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        # The first reading starts before the integration is all set up.
        running = entry.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_IN_PROGRESS)
        refused = entry.runtime_data.refused if running else []
        if not refused:
            return self.async_abort(reason="nothing_refused")
        named = self.context.get("title_placeholders", {}).get("name")
        self._refused = next((source for source in refused if source.label == named), refused[0])
        self._data = dict(self._refused.subentry.data)
        if CONF_SHOP in self._data or (CONF_TOKEN in self._data and CONF_CLIENT_SECRET not in self._data):
            return await self.async_step_reauth_confirm()
        return await self._async_ask_password(None)

    @property
    def _placeholders(self) -> dict[str, str]:
        return {"name": self._refused.label, "account": self._data.get(CONF_ACCOUNT) or self._data.get(CONF_EMAIL, "")}

    async def _async_ask_password(self, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        provider = PROVIDERS[self._data[CONF_PROVIDER]]
        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            # A mailbox signed in with Google, up to 0.1.0-beta.17, has more than that to forget.
            self._data = {k: v for k, v in self._data.items() if k not in _SIGN_IN}
            self._data[CONF_PASSWORD] = password.replace(" ", "") if self._data[CONF_PROVIDER] == "gmail" else password
            errors = await self._async_check()
            if not errors or CONF_FOLDERS in errors:  # signed in: a folder that is gone has its own repair
                return self._async_done()
        return self.async_show_form(
            step_id="reauth_app_password" if provider.help_url else "reauth_password", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            description_placeholders={**self._placeholders, "help_url": provider.help_url},
        )

    async def async_step_reauth_password(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_ask_password(user_input)

    async def async_step_reauth_app_password(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_ask_password(user_input)

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nothing is sent before the user is there: a code or a link does not live long."""
        errors: dict[str, str] = {}
        if user_input is not None:
            shop = self._data.get(CONF_SHOP)
            try:
                if not shop:
                    if not (errors := await self._async_microsoft()):
                        return await self.async_step_microsoft_code()
                else:
                    return await self._async_start(shop)
            except ShopError:
                errors["base"] = "shop_unreachable"
        return self.async_show_form(
            step_id="reauth_confirm", errors=errors, data_schema=vol.Schema({}), description_placeholders=self._placeholders,
        )

    async def _async_start(self, shop: str) -> ConfigFlowResult:
        if shop == AMAZON:
            self._sign_in = SignIn(SITES[self._data[CONF_SITE]])
        elif shop == VINTED_GO:
            async with shop_session(self.hass) as session:
                await VintedGo({}).async_send_link(session, self._data[CONF_EMAIL])
        elif shop in BY_CODE:
            async with shop_session(self.hass) as session:
                self._sent = await BY_CODE[shop].async_send_code(session, self._data[CONF_MARKET], self._data[CONF_ACCOUNT])
            return await self._async_code(shop, None)
        return await getattr(self, f"async_step_{shop}_link")()

    def _save(self) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        subentry = entry.subentries[self._refused.subentry.subentry_id]  # a removed one ends this window
        if not self.hass.config_entries.async_update_subentry(entry, subentry, data=self._data):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)  # the same password, that is taken again
        return self.async_abort(reason="reauth_successful")

    @callback
    def _async_done(self) -> ConfigFlowResult:
        return self._save()

    def _done(self, token: str, kept: Mapping[str, str] | None = None) -> ConfigFlowResult:
        before, kept = self._data.get(CONF_ACCOUNT), kept or {}
        data = {**self._data, **kept, CONF_TOKEN: token, "signed_in": time.time()}
        if before and kept.get(CONF_ACCOUNT, before) != before:
            # Its parcels would be mixed with those of the other one.
            self.hass.async_create_background_task(async_sign_out(self.hass, data), f"{DOMAIN}_sign_out")
            return self.async_abort(reason="other_account", description_placeholders=self._placeholders)
        self._data = data
        return self._save()


class ParcelButlerConfigFlow(SignInAgain, ConfigFlow, domain=DOMAIN):
    """The tracking engine."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ParcelButlerOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_MAILBOX: MailboxFlow, SUBENTRY_SHOP: ShopFlow, SUBENTRY_CARRIER: CarrierFlow, SUBENTRY_NOTIFICATION: NotificationFlow}

    def __init__(self) -> None:
        super().__init__()
        self._url = ""
        """The address of the engine app, once it answered."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """With the Supervisor, the engine is an app that the user installs. Without it, they run it with Docker."""
        if not is_hassio(self.hass):
            return await self.async_step_manual()
        if not self._url and await self._async_engine_problem():
            return await self.async_step_engine()
        if user_input is not None:
            return self.async_create_entry(
                title="Parcel Butler", data={CONF_ENGINE_URL: self._url, CONF_ENGINE_APP: True}, options=_settings(user_input)
            )
        return self.async_show_form(step_id="user", data_schema=vol.Schema(_settings_schema()))

    async def async_step_engine(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """How to install the engine. Goes on once it answers."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not (problem := await self._async_engine_problem(ENGINE_SECONDS)):
                return await (self.async_step_reconfigure() if self.source == SOURCE_RECONFIGURE else self.async_step_user())
            errors["base"] = problem
        return self.async_show_form(
            step_id="engine", data_schema=vol.Schema({}), errors=errors, last_step=False,
            description_placeholders={"engine_url": APP_PAGES["engine"], "browser_url": APP_PAGES["browser"]},
        )

    async def _async_engine_problem(self, seconds: float = 0) -> str:
        """Find the engine app. Empty once it answers, which it may take these seconds to do after it starts."""
        engine_app = await async_engine_app(self.hass)
        until = self.hass.loop.time() + seconds
        while True:
            try:
                app = (await engine_app.async_look(self.hass)).get("engine")
            except engine_app.AddonError:
                return "supervisor"
            if not app:
                return "engine_missing"
            if not app.running:
                return "engine_stopped"
            try:
                await Engine(async_get_clientsession(self.hass), app.url).check()
            except EngineError:
                if self.hass.loop.time() >= until:
                    return "engine_starting"
                await asyncio.sleep(1)
                continue
            self._url = app.url
            return ""

    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Go on with the first mailbox: without one, nothing arrives by itself. It can be closed.

        Home Assistant only calls this since a version later than the oldest one we support. Before, the page of the
        parcels tells what to do.
        """
        from homeassistant.config_entries import FlowType  # noqa: PLC0415

        flow = await self.hass.config_entries.subentries.async_init(
            (result["result"].entry_id, SUBENTRY_MAILBOX), context={"source": SOURCE_USER}
        )
        result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, flow["flow_id"])
        return result

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """An engine that the user runs with Docker."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await _engine_errors(self.hass, user_input)):
            engine = {key: user_input.pop(key) for key in (CONF_ENGINE_URL, CONF_ENGINE_TOKEN) if key in user_input}
            return self.async_create_entry(title="Parcel Butler", data=engine, options=_settings(user_input))
        schema = vol.Schema({**_ENGINE_SCHEMA, **_settings_schema()})
        return self.async_show_form(
            step_id="manual", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or {CONF_ENGINE_URL: f"http://localhost:{ENGINE_PORT}"}
            ),
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        if entry.data.get(CONF_ENGINE_APP):
            if not self._url and await self._async_engine_problem():
                return await self.async_step_engine()
            return self.async_update_and_abort(entry, data={CONF_ENGINE_URL: self._url, CONF_ENGINE_APP: True})
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await _engine_errors(self.hass, user_input)):
            return self.async_update_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure", errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(_ENGINE_SCHEMA), user_input or entry.data),
        )


class ParcelButlerOptionsFlow(OptionsFlow):
    """The settings."""

    def __init__(self) -> None:
        self._settings: dict[str, Any] = {}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        app = bool(self.config_entry.data.get(CONF_ENGINE_APP))
        if user_input is not None:
            self._settings = _settings(user_input)
            before = self.config_entry.options.get(CONF_POSTAL_UNION, True)
            if app and self._settings[CONF_POSTAL_UNION] != before:
                return await self.async_step_engine()
            return self.async_create_entry(data=self._settings)
        options = self.config_entry.options
        schema = vol.Schema(_settings_schema(app, options.get(CONF_LOG_IGNORED, UNSET_LOG_IGNORED)))
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, options),
            description_placeholders={
                "count": str(len(await ignored_mails(self.hass).async_list())),
                # In HTML: without a target, Home Assistant takes the link for one of its own pages.
                "link": f'<a href="{async_download_link(self.hass)}" target="_blank">', "end_link": "</a>",
            },
        )

    async def async_step_engine(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The engine only reads this setting when it starts: confirm that it restarts."""
        if user_input is None:
            return self.async_show_form(step_id="engine", data_schema=vol.Schema({}))
        engine_app = await async_engine_app(self.hass)
        try:
            await engine_app.async_fix(self.hass, engine_app.SETTINGS, self._settings[CONF_POSTAL_UNION])
        except engine_app.AddonError as err:
            _LOGGER.error("%s", err)  # the settings are saved: a repair then offers to give them to the engine
        return self.async_create_entry(data=self._settings)


class MailboxFlow(MailboxSteps, ConfigSubentryFlow):
    """A mailbox."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Which provider?"""
        if user_input is not None:
            self._data = {CONF_PROVIDER: user_input[CONF_PROVIDER]}
            return await self._async_ask()
        options = [
            SelectOptionDict(value=key, label=PROVIDERS[key].name) for key in listed_for(self.hass.config.country)
        ]
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_PROVIDER): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN, translation_key="provider")
                )
            }),
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """New password, new sign-in or other folders."""
        self._data = dict(self._get_reconfigure_subentry().data)
        return await self._async_ask()

    async def _async_ask(self) -> SubentryFlowResult:
        provider = self._data[CONF_PROVIDER]
        if provider == "custom":
            return await self.async_step_custom()
        self._data["server"] = PROVIDERS[provider].server
        if not PROVIDERS[provider].oauth:
            return await self.async_step_password()
        if MICROSOFT_CLIENT_ID and self._data.get(CONF_CLIENT_ID, MICROSOFT_CLIENT_ID) == MICROSOFT_CLIENT_ID:
            return await self.async_step_microsoft_shared()
        return await self.async_step_microsoft()

    def _known(self, address: str) -> bool:
        """Is this address already read?"""
        if self.source == SOURCE_RECONFIGURE:
            return False
        return any(s.unique_id == address for s in self._get_entry().subentries.values())

    @callback
    def _async_done(self) -> SubentryFlowResult:
        address = self._data[CONF_EMAIL]
        if self.source == SOURCE_RECONFIGURE:
            entry, current = self._get_entry(), self._get_reconfigure_subentry()
            if current.data == self._data:
                # The same password, that the server takes again: nothing else would have the mailbox read.
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_update_and_abort(entry, current, data=self._data, title=address, unique_id=address)
        return self.async_create_entry(title=address, data=self._data, unique_id=address)

    async def _async_form(
        self, step: str, schema: dict[Any, Any], user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        """Providers with a password: check before saving."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_EMAIL] = user_input[CONF_EMAIL].strip().lower()
            if CONF_PORT in user_input:
                user_input[CONF_PORT] = int(user_input[CONF_PORT])
            if self._data[CONF_PROVIDER] == "gmail":
                # Google shows it in four groups; it is used without spaces.
                user_input[CONF_PASSWORD] = user_input[CONF_PASSWORD].replace(" ", "")
            self._data.pop("username", None)
            self._data.update(user_input)
            if self._known(self._data[CONF_EMAIL]):
                return self.async_abort(reason="already_configured")
            if "@" not in self._data[CONF_EMAIL]:
                errors[CONF_EMAIL] = "invalid_email"
            elif not (errors := await self._async_check()):
                for key in _SIGN_IN:  # a Gmail mailbox signed in with Google, up to 0.1.0-beta.17
                    self._data.pop(key, None)
                return self._async_done()
        shown = {k: v for k, v in self._data.items() if k != CONF_PASSWORD}
        if self._folders:
            schema = {**schema, vol.Optional(CONF_FOLDERS): self._folder_list()}
            shown[CONF_FOLDERS] = [f for f in shown.get(CONF_FOLDERS, []) if f in self._folders]
        return self.async_show_form(
            step_id=step, errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(schema), {CONF_FOLDERS: ["INBOX"], **shown}),
            description_placeholders={
                "provider": PROVIDERS[self._data[CONF_PROVIDER]].name,
                "help_url": PROVIDERS[self._data[CONF_PROVIDER]].help_url,
                "folder": self._missing,
                **self._folder_guide(),
            },
        )

    async def async_step_password(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Address and password, an app password when the provider requires one."""
        schema = {
            vol.Required(CONF_EMAIL): _EMAIL, vol.Required(CONF_PASSWORD): _PASSWORD, vol.Optional(CONF_FOLDERS): _FOLDERS,
        }
        step = "app_password" if PROVIDERS[self._data[CONF_PROVIDER]].help_url else "password"
        return await self._async_form(step, schema, user_input)

    async_step_app_password = async_step_password

    async def async_step_custom(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        schema = {
            vol.Required(CONF_EMAIL): _EMAIL,
            vol.Required("server"): str,
            vol.Required(CONF_PORT, default=993): NumberSelector(
                NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
            ),
            vol.Optional("username"): str,
            vol.Required(CONF_PASSWORD): _PASSWORD,
            vol.Optional(CONF_FOLDERS): _FOLDERS,
        }
        return await self._async_form("custom", schema, user_input)

    async def async_step_microsoft_shared(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """With Parcel Butler's own app registration: nothing to create."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_EMAIL] = user_input[CONF_EMAIL].strip().lower()
            self._data.update({**user_input, CONF_CLIENT_ID: MICROSOFT_CLIENT_ID, CONF_TENANT: "common"})
            if self._known(self._data[CONF_EMAIL]):
                return self.async_abort(reason="already_configured")
            if not (errors := await self._async_microsoft()):
                return await self.async_step_microsoft_code()
        return self.async_show_form(
            step_id="microsoft_shared", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_EMAIL): _EMAIL, vol.Optional(CONF_FOLDERS): _FOLDERS}),
                {CONF_FOLDERS: ["INBOX"], **self._data},
            ),
            description_placeholders=self._folder_guide(),
        )

    async def async_step_microsoft(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The app registration, then the code to enter at Microsoft."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_EMAIL] = user_input[CONF_EMAIL].strip().lower()
            user_input[CONF_CLIENT_ID] = user_input[CONF_CLIENT_ID].strip()
            user_input[CONF_TENANT] = user_input.get(CONF_TENANT, "").strip() or "common"
            self._data.update(user_input)
            if self._known(self._data[CONF_EMAIL]):
                return self.async_abort(reason="already_configured")
            if not all(c.isalnum() or c in ".-" for c in self._data[CONF_TENANT]):
                errors[CONF_TENANT] = "invalid_tenant"
            elif not (errors := await self._async_microsoft()):
                return await self.async_step_microsoft_code()
        shown = {k: v for k, v in self._data.items() if k != CONF_TOKEN}
        return self.async_show_form(
            step_id="microsoft", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({
                    vol.Required(CONF_EMAIL): _EMAIL, vol.Required(CONF_CLIENT_ID): str, vol.Optional(CONF_TENANT): str,
                    vol.Optional(CONF_FOLDERS): _FOLDERS,
                }),
                {CONF_FOLDERS: ["INBOX"], CONF_TENANT: "common", **shown},
            ),
            description_placeholders={
                "portal": "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade",
                **self._folder_guide(),
            },
        )
