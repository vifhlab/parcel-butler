"""What the mails give of a parcel is in no state and no event: only whoever asks gets it. And the logs name nobody."""

from __future__ import annotations

import logging
import re
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.helpers.json import json_dumps

from custom_components.parcel_butler.mail.codes import without_code
from custom_components.parcel_butler.mail.imap import MailAuthError, MailError

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails
from .test_gift_mode import everything
from .test_integration import act, links, parcels

ORDER_PAGE = "https://shop.example/orders/A-12345?key=opens-without-signing-in"
SHOP_PAGE = "https://shop.example/track/opens-too"
SUBJECT = "Your order A-12345 has shipped, pickup code 48210739"  # long enough not to be in the time of a state


async def test_only_on_request(hass, engine, inbox, new_entry) -> None:
    events = async_capture_events(hass, "parcel_butler_event")
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, raw("Example Shop <orders@shop.example>", SUBJECT, "Your order A-12345 has shipped.", ident="<1@test>"))
    (known,) = entry.runtime_data.parcels.values()
    known.order_url, known.url, known.mail_thread = ORDER_PAGE, SHOP_PAGE, "101"
    entry.runtime_data._stage_event(known)
    entry.runtime_data._changed()
    await hass.async_block_till_done()
    told = everything(hass) + json_dumps([e.data for e in events])
    assert events and "Example Shop" in told
    for secret in (ORDER_PAGE, SHOP_PAGE, "has shipped", "48210739", "mail.google.com", "order_url", "mail_trashed"):
        assert secret not in told
    (asked,) = (await links(hass)).values()
    (listed,) = await parcels(hass)
    for answer in (asked, listed):
        assert (answer["order_url"], answer["url"]) == (ORDER_PAGE, SHOP_PAGE)
        assert answer["mail_url"].endswith("thread-f:101")
        assert answer["subject"] == "Your order A-12345 has shipped, pickup code …"
    # The page of the carrier only needs the number: it is told, and it takes the place of the other one.
    await act(hass, "update_parcel", parcel=known.id, number=UPS)
    assert f"https://ups.example/{UPS}" in everything(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await links(hass) == {}


async def test_a_subject_is_never_the_name(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, raw("Example Shop <orders@shop.example>", SUBJECT, "Your order A-12345 has shipped.", ident="<1@test>"))
    (known,) = entry.runtime_data.parcels.values()
    known.shop = known.sender = ""
    assert known.title == SUBJECT
    shown = entry.runtime_data.summary(known)
    assert shown["title"] == shown["display_name"] == "Parcel Butler"


@pytest.mark.parametrize(("subject", "shown"), [
    ("Your pickup code: 4821", "Your pickup code: …"),
    ("Votre code de retrait est le 48 21 07", "Votre code de retrait est le …"),
    ("Dein Abholcode lautet AB12CD", "Dein Abholcode lautet …"),
    ("Tu código de recogida es 123-456.", "Tu código de recogida es …."),
    ("Il tuo codice di ritiro: 991122", "Il tuo codice di ritiro: …"),
    ("Kod odbioru 123456 do paczkomatu", "Kod odbioru … do paczkomatu"),
    ("PIN 0042 for your locker", "PIN … for your locker"),
    ("482107 is your delivery code", "… is your delivery code"),
    ("482107 est ton code de retrait", "… est ton code de retrait"),
    # Nothing to hide.
    ("Your order 123-1234567-1234567 has shipped", None),
    ("Votre colis 6A12345678901 arrive demain", None),
    ("Your code is on its way. Order 12345", None),
    ("Livraison le 12 janvier entre 08:00 et 13:00", None),
    ("2 articles expédiés", None),
])
def test_codes(subject: str, shown: str | None) -> None:
    assert without_code(subject) == (shown or subject)


@pytest.mark.parametrize("error", [MailError, MailAuthError])
async def test_the_logs_name_nobody(hass, engine, inbox, new_entry, caplog, error) -> None:
    caplog.set_level(logging.DEBUG, "custom_components.parcel_butler")
    entry = await new_entry({**MAILBOX, "username": "Jane.Roe"})
    inbox.side_effect = error("LOGIN failed for Test@Example.org, jane.roe")
    await entry.runtime_data.async_scan()
    said = [r.getMessage() for r in caplog.records if r.name.startswith("custom_components.parcel_butler")]
    assert any(line.startswith("Gmail ") and line.endswith("LOGIN failed for …, …") for line in said)
    assert not any(re.search(r"example\.org|jane", line, re.I) for line in said)


async def test_nor_when_it_crashes(hass, engine, inbox, new_entry, caplog) -> None:
    entry = await new_entry(MAILBOX)
    with patch.object(entry.runtime_data, "_async_scan_folders", side_effect=ValueError("odd")):
        await entry.runtime_data.async_scan()
    assert "Could not read Gmail" in caplog.text and "test@example.org" not in caplog.text
