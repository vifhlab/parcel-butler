"""The setup: the engine, then as many mailboxes as wanted."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import UnknownFlow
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
    CONF_BROWSER,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_ENGINE_APP,
    CONF_ENGINE_WATCHDOG,
    CONF_ENGINE_TOKEN,
    CONF_ENGINE_URL,
    CONF_FOLDERS,
    CONF_KEEP_DAYS,
    CONF_KEEP_UNCONFIRMED,
    CONF_LOOKBACK_DAYS,
    CONF_SHOW_UNNUMBERED,
    CONF_POSTAL_UNION,
    CONF_POSTCODE,
    CONF_PROVIDER,
    CONF_SCAN_MINUTES,
    CONF_TENANT,
    CONF_TOKEN,
    DEFAULT_KEEP_DAYS,
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SCAN_MINUTES,
    DOMAIN,
    ENGINE_PORT,
    MICROSOFT_CLIENT_ID,
    SUBENTRY_MAILBOX,
)
from .engine import Engine, EngineAuthError, EngineError
from .google import Google, authorize_url, redirect_uri
from .mail.imap import MailAuthError, MailError, MailFolderError, check
from .mail.providers import PROVIDERS
from .manager import account_from
from .microsoft import LINK_SCOPE, SCOPE, Code, Microsoft
from .signin import SignInError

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
GOOGLE_GUIDE = ("gmail-signing-in-with-google", "gmail--se-connecter-avec-google")
GOOGLE_RELAY = "google_relay"


def _count(least: int, most: int, unit: str) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=least, max=most, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement=unit)
    )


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


class ParcelButlerConfigFlow(ConfigFlow, domain=DOMAIN):
    """The tracking engine."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ParcelButlerOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_MAILBOX: MailboxFlow}

    def __init__(self) -> None:
        self._options: dict[str, Any] = {}
        self._installing: asyncio.Task[str] | None = None
        self._failure = ""
        self._mailbox_flow = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """With the Supervisor, the engine is installed for the user. Without it, they run it themselves."""
        if not is_hassio(self.hass):
            return await self.async_step_manual()
        if user_input is not None:
            self._options = {CONF_POSTCODE: user_input.get(CONF_POSTCODE, "").strip()}
            return await self.async_step_engine()
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Optional(CONF_POSTCODE): str}))

    async def async_step_engine(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Install and start the engine: a few minutes the first time."""
        from .engine_app import async_ensure  # noqa: PLC0415

        if self._installing is None:
            postal_union = watchdog = True
            browser = False
            if self.source == SOURCE_RECONFIGURE:
                entry = self._get_reconfigure_entry()
                postal_union = entry.options.get(CONF_POSTAL_UNION, True)
                browser = entry.options.get(CONF_BROWSER, False)
                watchdog = not entry.data.get(CONF_ENGINE_WATCHDOG)
            self._installing = self.hass.async_create_task(
                async_ensure(self.hass, postal_union, watchdog=watchdog, browser=browser), eager_start=False
            )
        if not self._installing.done():
            return self.async_show_progress(
                step_id="engine", progress_action="engine", progress_task=self._installing
            )
        if err := self._installing.exception():
            self._failure = str(err)
            self._installing = None
            return self.async_show_progress_done(next_step_id="engine_failed")
        return self.async_show_progress_done(next_step_id="engine_ready")

    async def async_step_engine_failed(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Say why, and offer to try again."""
        if user_input is not None:
            return await self.async_step_engine()
        return self.async_show_form(
            step_id="engine_failed", data_schema=vol.Schema({}), description_placeholders={"error": self._failure}
        )

    async def async_step_engine_ready(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._installing
        data = {CONF_ENGINE_URL: self._installing.result(), CONF_ENGINE_APP: True, CONF_ENGINE_WATCHDOG: True}
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(self._get_reconfigure_entry(), data=data)
        return self.async_create_entry(title="Parcel Butler", data=data, options=self._options)

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """An engine that the user runs with Docker."""
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await _engine_errors(self.hass, user_input)):
            options = {CONF_POSTCODE: user_input.pop(CONF_POSTCODE, "").strip()}
            return self.async_create_entry(title="Parcel Butler", data=user_input, options=options)
        schema = vol.Schema({**_ENGINE_SCHEMA, vol.Optional(CONF_POSTCODE): str})
        return self.async_show_form(
            step_id="manual", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or {CONF_ENGINE_URL: f"http://localhost:{ENGINE_PORT}"}
            ),
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None and GOOGLE_RELAY in user_input:
            # Not for the user: a mailbox waits for Google's answer, which only a config flow can receive.
            self._mailbox_flow = user_input[GOOGLE_RELAY]
            return self.async_show_form(step_id="google_answer")
        entry = self._get_reconfigure_entry()
        if entry.data.get(CONF_ENGINE_APP):
            return await self.async_step_engine()
        errors: dict[str, str] = {}
        if user_input is not None and not (errors := await _engine_errors(self.hass, user_input)):
            return self.async_update_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure", errors=errors,
            data_schema=self.add_suggested_values_to_schema(vol.Schema(_ENGINE_SCHEMA), user_input or entry.data),
        )

    async def async_step_google_answer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Hand Google's answer to the mailbox being added."""
        if user_input is None:
            return self.async_show_form(step_id="google_answer")
        with suppress(UnknownFlow):  # its window was closed meanwhile
            await self.hass.config_entries.subentries.async_configure(self._mailbox_flow, user_input)
        return self.async_abort(reason="google_answered")


class ParcelButlerOptionsFlow(OptionsFlow):
    """The settings."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_KEEP_DAYS, CONF_SCAN_MINUTES, CONF_LOOKBACK_DAYS):
                user_input[key] = int(user_input[key])
            return self.async_create_entry(data={CONF_POSTCODE: "", **user_input})
        # An engine run with Docker has this setting in its own environment.
        managed = self.config_entry.data.get(CONF_ENGINE_APP)
        schema = vol.Schema({
            vol.Optional(CONF_POSTCODE): str,
            **({
                vol.Required(CONF_BROWSER, default=False): bool, vol.Required(CONF_POSTAL_UNION, default=True): bool,
            } if managed else {}),
            vol.Required(CONF_SHOW_UNNUMBERED, default=False): bool,
            vol.Required(CONF_KEEP_UNCONFIRMED, default=False): bool,
            vol.Required(CONF_SCAN_MINUTES, default=DEFAULT_SCAN_MINUTES): _count(5, 240, "min"),
            vol.Required(CONF_KEEP_DAYS, default=DEFAULT_KEEP_DAYS): _count(1, 60, "j"),
            vol.Required(CONF_LOOKBACK_DAYS, default=DEFAULT_LOOKBACK_DAYS): _count(1, 60, "j"),
        })
        return self.async_show_form(
            step_id="init", data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options)
        )


class MailboxFlow(ConfigSubentryFlow):
    """A mailbox."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._code: Code | None = None
        self._folders: list[str] = []
        self._missing = ""
        self._waiting: asyncio.Task[dict[str, Any]] | None = None
        self._relay = ""
        self._url = ""
        self._answer: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Which provider?"""
        if user_input is not None:
            self._data = {CONF_PROVIDER: user_input[CONF_PROVIDER]}
            return await self._async_ask()
        options = [SelectOptionDict(value=key, label=p.name) for key, p in PROVIDERS.items()]
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_PROVIDER): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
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
        if provider == "gmail":
            return await self.async_step_gmail()
        if not PROVIDERS[provider].oauth:
            return await self.async_step_password()
        if MICROSOFT_CLIENT_ID and self._data.get(CONF_CLIENT_ID, MICROSOFT_CLIENT_ID) == MICROSOFT_CLIENT_ID:
            return await self.async_step_microsoft_shared()
        return await self.async_step_microsoft()

    def _folder_guide(self) -> dict[str, str]:
        return {"folders_url": _guide(self.hass, FOLDER_GUIDES.get(self._data[CONF_PROVIDER], OTHER_FOLDERS))}

    def _folder_list(self) -> SelectSelector:
        """The folders of the mailbox, to pick a real one instead of guessing its name."""
        return SelectSelector(
            SelectSelectorConfig(options=self._folders, multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
        )

    def _known(self, address: str) -> bool:
        """Is this address already read?"""
        if self.source == SOURCE_RECONFIGURE:
            return False
        return any(s.unique_id == address for s in self._get_entry().subentries.values())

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

    @callback
    def _async_done(self) -> SubentryFlowResult:
        address = self._data[CONF_EMAIL]
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(), self._get_reconfigure_subentry(), data=self._data, title=address, unique_id=address
            )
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
                for key in _SIGN_IN:  # it was signed in with Google before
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

    async def _async_signed_in(self, token: dict[str, Any]) -> SubentryFlowResult:
        """Signed in at Google or Microsoft: can the mailbox be read?"""
        # `signed_in` changes at every sign-in: that tells the integration to reload.
        self._data.update({CONF_TOKEN: token, "signed_in": token["expires_at"]})
        google = self._data[CONF_PROVIDER] == "gmail"
        errors = await self._async_check(token["access_token"])
        if CONF_FOLDERS in errors:
            return self._async_ask_folders(errors)
        if errors:
            reason = next(iter(errors.values()))
            return self.async_abort(reason="google_mail_auth" if google and reason == "mail_auth" else reason)
        if google:
            self._data.pop(CONF_PASSWORD, None)
            return self._async_done()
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

    async def async_step_gmail(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """An app password, or a sign-in at Google."""
        return self.async_show_menu(step_id="gmail", menu_options=["app_password", "google"])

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

    async def _async_microsoft(self, scope: str = SCOPE) -> dict[str, str]:
        """Ask Microsoft for a code, and wait until it is entered."""
        microsoft = Microsoft(async_get_clientsession(self.hass), self._data[CONF_CLIENT_ID], self._data[CONF_TENANT])
        try:
            self._code = await microsoft.code(scope)
        except SignInError as err:
            return {"base": str(err)}
        self._waiting = self.hass.async_create_task(microsoft.wait(self._code))
        return {}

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

    # --- Google ---

    def _google_secrets(self) -> dict[str, str]:
        """The keys already entered, here or for another mailbox."""
        boxes = [dict(s.data) for s in self._get_entry().subentries.values()] + [self._data]
        return {b[CONF_CLIENT_ID]: b[CONF_CLIENT_SECRET] for b in boxes if b.get(CONF_CLIENT_SECRET)}

    async def async_step_google(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The user's own Google key, then Google's sign-in page."""
        errors: dict[str, str] = {}
        secrets = self._google_secrets()
        if user_input is not None:
            email, client_id = user_input[CONF_EMAIL].strip().lower(), user_input[CONF_CLIENT_ID].strip()
            secret = user_input.get(CONF_CLIENT_SECRET, "").strip() or secrets.get(client_id, "")
            if self._known(email):
                return self.async_abort(reason="already_configured")
            self._data.update({CONF_EMAIL: email, CONF_CLIENT_ID: client_id})
            self._data[CONF_FOLDERS] = user_input.get(CONF_FOLDERS) or ["INBOX"]
            if not client_id.endswith(".apps.googleusercontent.com"):
                errors[CONF_CLIENT_ID] = "invalid_google_id"
            if not secret:
                errors[CONF_CLIENT_SECRET] = "google_secret_missing"
            if not errors:
                self._data[CONF_CLIENT_SECRET] = secret
                return await self._async_open_google()
        suggested = {CONF_CLIENT_ID: next(iter(secrets), ""), CONF_FOLDERS: ["INBOX"], **self._data}
        suggested.pop(CONF_CLIENT_SECRET, None)
        return self.async_show_form(
            step_id="google", errors=errors,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({
                    vol.Required(CONF_EMAIL): _EMAIL, vol.Required(CONF_CLIENT_ID): str,
                    vol.Optional(CONF_CLIENT_SECRET): _PASSWORD, vol.Optional(CONF_FOLDERS): _FOLDERS,
                }),
                suggested,
            ),
            description_placeholders={
                "guide": _guide(self.hass, GOOGLE_GUIDE), "redirect": redirect_uri(self.hass), **self._folder_guide(),
            },
        )

    async def _async_open_google(self) -> SubentryFlowResult:
        self._close_relay()
        relay = await self.hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": self._get_entry().entry_id},
            data={GOOGLE_RELAY: self.flow_id},
        )
        self._relay = relay["flow_id"]
        self._url = await authorize_url(self.hass, self._data[CONF_CLIENT_ID], self._data[CONF_EMAIL], self._relay)
        return await self.async_step_google_sign_in()

    async def async_step_google_sign_in(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Google's page is open. Its answer comes through the relay."""
        if user_input is None:
            return self.async_external_step(step_id="google_sign_in", url=self._url)
        self._answer = user_input
        return self.async_external_step_done(next_step_id="google_signed_in")

    async def async_step_google_signed_in(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if "code" not in self._answer:
            return self.async_abort(reason="google_declined")
        google = Google(
            async_get_clientsession(self.hass), self._data[CONF_CLIENT_ID], self._data[CONF_CLIENT_SECRET]
        )
        try:
            token = await google.exchange(self._answer["code"], self._answer["state"]["redirect_uri"])
        except SignInError as err:
            return self.async_abort(reason=str(err))
        return await self._async_signed_in(token)

    @callback
    def _close_relay(self) -> None:
        relay, self._relay = self._relay, ""
        if relay:
            with suppress(UnknownFlow):
                self.hass.config_entries.flow.async_abort(relay)

    @callback
    def async_remove(self) -> None:
        self._close_relay()
        if self._waiting and not self._waiting.done():
            self._waiting.cancel()
