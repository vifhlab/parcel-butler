"""The buttons: refresh everything now, and read the mails of a mailbox again."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import MailboxEntity, ParcelEntity
from .manager import Mailbox, Manager, ParcelButlerEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: ParcelButlerEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([RefreshButton(manager, "refresh")])
    for key, box in manager.mailboxes.items():
        async_add_entities([RereadButton(manager, box)], config_subentry_id=key)


class RefreshButton(ParcelEntity, ButtonEntity):
    async def async_press(self) -> None:
        await self.manager.async_refresh()


class RereadButton(MailboxEntity, ButtonEntity):
    """Reads the mails again as when the mailbox was added, as far back as the settings say."""

    def __init__(self, manager: Manager, box: Mailbox) -> None:
        super().__init__(manager, box, "reread")

    async def async_press(self) -> None:
        await self.manager.async_reread(self._box)
