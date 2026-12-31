"""What the tests share: a stand-in for the engine, for the mailboxes and for the frontend."""

from __future__ import annotations

import importlib
import sys
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest

try:
    import pytest_homeassistant  # noqa: F401
except ModuleNotFoundError:
    # Before Home Assistant 2026.11, the test plugin had another name.
    OLD_PLUGIN = "pytest_homeassistant_custom_component"
    for part in ("", ".common", ".test_util", ".test_util.aiohttp"):
        sys.modules["pytest_homeassistant" + part] = importlib.import_module(OLD_PLUGIN + part)

    @pytest.fixture(autouse=True)
    def _find_integration(enable_custom_integrations):
        """The old plugin only looks for the integration in custom_components when asked to."""


from pytest_homeassistant.common import MockConfigEntry

from custom_components.parcel_butler.const import DOMAIN
from custom_components.parcel_butler.engine import Detection, ShopLinks

URL = "http://engine:8080"
MAILBOX = {"provider": "gmail", "server": "imap.gmail.com", "email": "test@example.org", "password": "secret"}


class FakeEngine:
    """Knows the UPS number of the samples, and answers what each test asks it to."""

    def __init__(self) -> None:
        self.answer: dict[str, Any] | Exception = {"carrier": "ups", "result": {"current_stage": "in_transit"}}
        self.asked: list[tuple[str, str | None, dict[str, str]]] = []
        self.down: Exception | None = None
        self.linked = ShopLinks()
        self.links_asked: list[tuple[list[tuple[str, str]], str]] = []

    async def check(self) -> None:
        if self.down:
            raise self.down

    async def carriers(self) -> dict[str, dict[str, Any]]:
        await self.check()
        return {
            "ups": {"name": "UPS", "color": "", "url": "https://ups.example/{trackingNumber}"},
            "la-poste": {"name": "La Poste", "color": "", "url": ""},
        }

    async def detect(self, text: str) -> Detection:
        await self.check()
        link = "://" in text
        if "1Z999AA10123456784" in text:
            return Detection("1Z999AA10123456784", "ups", True, ("ups",), link, "")
        if text == "AMBIGUOUS1":
            return Detection(text, None, False, ("ups", "la-poste"), False, "")
        return Detection("" if link else text, None, False, (), link, "")

    async def shop_links(self, links: list[tuple[str, str]], session: str = "") -> ShopLinks:
        self.links_asked.append((links, session))
        return self.linked

    async def reads_links(self) -> bool:
        return True

    async def recognize(self, number: str) -> tuple[str | None, list[str]]:
        return None, ["ups", "la-poste"]

    async def track(self, number: str, carrier: str | None, language: str, extra: dict[str, str]) -> dict[str, Any]:
        self.asked.append((number, carrier, {k: v for k, v in extra.items() if v}))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture(autouse=True)
def frontend(hass):
    """The card is served by the frontend, which these tests do not start."""
    hass.config.components.update({"frontend", "http", "panel_custom"})
    hass.http = Mock(async_register_static_paths=AsyncMock())
    with (
        patch("custom_components.parcel_butler.add_extra_js_url") as add,
        patch("custom_components.parcel_butler.config_flow.async_download_link", return_value="/signed"),
    ):
        yield add


@pytest.fixture
def engine():
    fake = FakeEngine()
    with (
        patch("custom_components.parcel_butler.manager.Engine", return_value=fake),
        patch("custom_components.parcel_butler.config_flow.Engine", return_value=fake),
    ):
        yield fake


@pytest.fixture
def inbox():
    """What reading the mailbox returns."""
    with (
        patch("custom_components.parcel_butler.mail_reading.scan", return_value={}) as scan,
        patch("custom_components.parcel_butler.mail_reading.trashed", return_value=None),
    ):
        yield scan


def asked_again(entry) -> list[str]:
    """The mailboxes and accounts that Home Assistant asks to sign in again."""
    flows = entry.async_get_active_flows(entry.runtime_data.hass, {"reauth"})
    return [flow["context"]["title_placeholders"]["name"] for flow in flows]


@pytest.fixture
def new_entry(hass):
    """Adds the integration, with the given mailboxes and options."""

    async def add(*mailboxes: dict[str, Any], data: dict[str, Any] | None = None, **options: Any) -> MockConfigEntry:
        entry = MockConfigEntry(
            domain=DOMAIN, title="Parcel Butler", data={"engine_url": URL, **(data or {})},
            options=options,
            subentries_data=[
                {"data": box, "subentry_type": "mailbox", "title": box["email"], "unique_id": box["email"]}
                for box in mailboxes
            ],
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        return entry

    return add
