"""The buttons: refresh everything now, read the mails of a mailbox again, and read one account now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MailboxEntity, ParcelEntity, ShopEntity
from .manager import Mailbox, Manager, ParcelButlerEntry, ShopAccount


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([RefreshButton(manager, "refresh")])
    for key, box in manager.mailboxes.items():
        async_add_entities([RereadButton(manager, box)], config_subentry_id=key)
    for key, account in manager.accounts.items():
        async_add_entities([ReadAccountButton(manager, account)], config_subentry_id=key)


class RefreshButton(ParcelEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self.manager.async_refresh()


class RereadButton(MailboxEntity, ButtonEntity):
    """Reads the mails again as when the mailbox was added, as far back as the settings say."""

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, box, "reread")

    async def async_press(self) -> None:
        await self.manager.async_reread(self._box)


class ReadAccountButton(ShopEntity, ButtonEntity):
    """Reads an account at a shop or a carrier now, without waiting for its turn."""

    def __init__(self, manager: Manager, account: ShopAccount) -> None:
        super().__init__(manager, account, "read_account")

    async def async_press(self) -> None:
        await self.manager.async_read_account(self._account)
