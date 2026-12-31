"""The buttons: refresh everything now, read the new or the old mails of a mailbox, read one account now, and try a notification."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MailboxEntity, NotificationEntity, ParcelEntity, ShopEntity
from .manager import Manager, ParcelButlerEntry
from .sources import Mailbox, ShopAccount


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([RefreshButton(manager, "refresh")])
    for key, box in manager.mailboxes.items():
        async_add_entities([NewMailsButton(manager, box), RereadButton(manager, box)], config_subentry_id=key)
    for key, account in manager.accounts.items():
        async_add_entities([ReadAccountButton(manager, account)], config_subentry_id=key)
    for key, subentry in manager.notices.subentries.items():
        async_add_entities([TestButton(manager, subentry)], config_subentry_id=key)


class RefreshButton(ParcelEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self.manager.async_refresh()


class NewMailsButton(MailboxEntity, ButtonEntity):
    """Reads what has arrived since the last reading, without waiting for the next one."""

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, box, "read_new_mails")

    async def async_press(self) -> None:
        await self.manager.async_read_new_mails(self._box)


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


class TestButton(NotificationEntity, ButtonEntity):
    """Sends a test: the first real notification may only come days later."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, manager: Manager, subentry: ConfigSubentry) -> None:
        super().__init__(manager, subentry, "test_notification")

    async def async_press(self) -> None:
        await self.manager.notices.async_test(self._subentry)
