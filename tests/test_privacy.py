"""What any user or app of Home Assistant can read says nothing of who the parcels are for."""

from __future__ import annotations

import subprocess
import sys

import pytest
from pytest_homeassistant.common import async_capture_events, mock_restore_cache_with_extra_data

from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import device_registry as dr, issue_registry as ir

from custom_components.parcel_butler.const import DOMAIN, EVENT_PARCEL
from custom_components.parcel_butler.mail.imap import MailAuthError

from .conftest import MAILBOX
from .samples import UPS
from .test_automations import entity
from .test_integration import act, mails, parcels

ADDRESS = "example.org"
SECOND = {**MAILBOX, "email": "second@example.org"}


async def test_no_address_in_what_is_shown(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = mails("cdiscount ups")
    events = async_capture_events(hass, EVENT_PARCEL)
    entry = await new_entry(MAILBOX, SECOND, {**MAILBOX, "provider": "orange", "email": "third@example.org"})
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert names == {"Parcel Butler", "Gmail", "Gmail 2", "Orange, Wanadoo"}
    assert (await parcels(hass))[0]["mailbox"] == "Gmail"
    assert events and events[0].data["mailbox"] == "Gmail"
    assert ADDRESS not in str([event.data for event in events])
    for state in hass.states.async_all():
        assert ADDRESS not in f"{state.entity_id} {state.attributes}"
    # Still the way to its mail, for who asks.
    assert "test%40example.org" in (await parcels(hass))[0]["mail_url"]


@pytest.mark.parametrize(("kept", "told"), [("test@example.org", "Gmail"), ("gone@example.org", ""), ("Gmail", "Gmail")])
async def test_the_last_event_of_an_earlier_version(hass, engine, new_entry, kept, told) -> None:
    """It was kept with the address."""
    from homeassistant.core import State

    known = {"id": "a", "number": UPS, "carrier": "ups", "title": "Shoes", "mailbox": kept}
    mock_restore_cache_with_extra_data(hass, [(
        State("event.parcel_butler_parcel", "2026-12-30T10:00:00.000+00:00"),
        {"last_event_type": "added", "last_event_attributes": known},
    )])
    await new_entry(MAILBOX)
    assert entity(hass, "parcel").attributes["mailbox"] == told


async def test_a_refused_mailbox_is_left_alone(hass, engine, inbox, new_entry) -> None:
    """Trying a refused password for ever may block the account. The user can still try once more."""
    inbox.side_effect = MailAuthError("no")
    entry = await new_entry(MAILBOX)
    manager, (key,) = entry.runtime_data, entry.subentries
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"mailbox_auth_{key}")
    assert issue.translation_placeholders["mailbox"] == "Gmail"
    assert inbox.call_count == 1
    await manager.async_scan()
    await manager.async_scan()
    assert inbox.call_count == 1
    await act(hass, "refresh")
    assert inbox.call_count == 2
    with pytest.raises(HomeAssistantError) as err:
        await manager.async_reread(manager.mailboxes[key])
    assert err.value.translation_key == "account_auth" and err.value.translation_placeholders == {"account": "Gmail"}
    inbox.side_effect = None
    assert await hass.config_entries.async_reload(entry.entry_id)  # as a new sign-in does
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not ir.async_get(hass).async_get_issue(DOMAIN, f"mailbox_auth_{key}")


async def test_the_code_in_the_words_of_a_carrier(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    (parcel,) = entry.runtime_data.parcels.values()
    parcel.status, parcel.more = "Ready, your pickup code is 482913", {**parcel.more, "note": "PIN: 4829"}
    parcel.events = [{"time": "2026-12-30T10:00:00+00:00", "text": parcel.status, "place": "", "stage": "ready_for_pickup"}]
    entry.runtime_data._changed()
    await hass.async_block_till_done()
    (told,) = await parcels(hass)
    assert (told["status"], told["note"]) == ("Ready, your pickup code is …", "PIN: …")
    assert told["events"][0]["text"] == "Ready, your pickup code is …"
    for state in hass.states.async_all():
        assert "4829" not in str(state.attributes)


async def test_only_an_administrator_gives_an_address_to_open(hass, engine, new_entry, hass_read_only_user, hass_admin_user) -> None:
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    (parcel,) = entry.runtime_data.parcels.values()

    async def give(context: Context | None, **data: str) -> None:
        await hass.services.async_call(DOMAIN, "update_parcel", {"parcel": parcel.id, **data}, blocking=True, context=context)

    reader, link = Context(user_id=hass_read_only_user.id), "https://carrier.example/1"
    with pytest.raises(Unauthorized):
        await give(reader, tracking_url=link)
    with pytest.raises(Unauthorized):
        await give(Context(user_id="deleted"), tracking_url=link)
    assert "trackingUrl" not in parcel.extra
    await give(reader, name="Shoes")
    assert parcel.name == "Shoes"
    for allowed in (Context(user_id=hass_admin_user.id), None):  # None: an automation
        parcel.extra.clear()
        await give(allowed, tracking_url=link)
        assert parcel.extra["trackingUrl"] == link


def test_the_apps_are_not_loaded_with_the_rest() -> None:
    """Only `late` loads them, away from the event loop."""
    code = (
        "import sys; from custom_components.parcel_butler import config_flow, repairs;"
        "sys.exit('custom_components.parcel_butler.engine_app' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
