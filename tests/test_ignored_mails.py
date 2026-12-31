"""The list of the mails that gave no parcel: what goes there, what it hides, and how to get it."""

from __future__ import annotations

from datetime import UTC, date, datetime
from http import HTTPStatus
import imaplib
import json
import re
from unittest.mock import patch

import pytest

from homeassistant.exceptions import Unauthorized
from homeassistant.setup import async_setup_component

from custom_components.parcel_butler import ignored
from custom_components.parcel_butler.const import DOMAIN, MAX_IGNORED_MAILS
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import EngineUnreachable
from custom_components.parcel_butler.ignored import ignored_mails
from custom_components.parcel_butler.mail.imap import Scan, scan
from custom_components.parcel_butler.mail.parse import open_mail, why_ignored

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_imap import ACCOUNT, MAILS, Server
from .test_integration import act, press_reread

NOW = datetime(2026, 12, 30, 9, tzinfo=UTC)
ORDER = "404-1234567-1234567"


def mail(subject: str, text: str = "", sender: str = "Amazon <info@amazon.com>", ident: str = ""):
    return open_mail(raw(sender, subject, text, ident=f"<{ident or subject.replace(' ', '-')}@test>", when=NOW))


async def listed(hass, **data) -> dict:
    return await hass.services.async_call(DOMAIN, "ignored_mails", data, blocking=True, return_response=True)


async def reasons(hass) -> dict[str, str]:
    return {m["subject"]: m["reason"] for m in (await listed(hass))["mails"]}


def found(*mails, skipped=(), uid: int = 1) -> dict[str, Scan]:
    return {"INBOX": Scan(list(mails), {"validity": 1, "uid": uid}, skipped=list(skipped))}


async def receive(hass, inbox, entry, *mails, skipped=()) -> None:
    inbox.return_value = found(*mails, skipped=skipped)
    await entry.runtime_data.async_scan()
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_why_each_mail_was_ignored(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, log_ignored=True)
    shipped = f"Your package has shipped. Order {ORDER}"
    await receive(
        hass, inbox, entry,
        mail("A package of ideas", "Nothing was sent."),
        mail("Your package has shipped", f"{shipped}\nTracking number: {UPS}", ident="one"),
        mail("Your package was delivered", "Delivered. Order 404-7654321-7654321", ident="two"),
        skipped=[mail("Our best offers")],
    )
    assert await reasons(hass) == {
        "A package of ideas": "no_shipment", "Your package was delivered": "already_delivered",
        "Our best offers": why_ignored(mail("Our best offers")),
    }
    await act(hass, "remove_parcel", parcel=UPS)
    await receive(hass, inbox, entry, mail("Your package is on its way", f"{shipped}\nTracking number: {UPS}", ident="three"))
    assert (await reasons(hass))["Your package is on its way"] == "removed_or_finished"


async def test_it_names_nobody(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, log_ignored=True)
    await receive(
        hass, inbox, entry,
        mail(f"The parcel {UPS} of jane@home.example, call 06 12 34 56 78", sender="Jane Doe <jane.doe@friends.example>"),
        mail("Package: your pickup code is 4821"),
    )
    told = await listed(hass)
    first, second = told["mails"]
    assert first == {
        "date": NOW.isoformat(), "mailbox": "Gmail", "sender": "…@friends.example", "reason": "no_shipment",
        "subject": "The parcel 0Z000AA00000000000 of …, call 00 00 00 00 00",
    }
    assert second["sender"] == "info@amazon.com" and "4821" not in second["subject"]
    text = json.dumps(told)
    assert not any(private in text for private in (MAILBOX["email"], "jane", "Jane", UPS))
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert (diagnostics["log_ignored"], diagnostics["ignored_mails_count"]) == (True, 2)
    assert "friends.example" not in json.dumps(diagnostics)


async def test_off_unless_asked_then_filled_by_reading_again(hass, engine, inbox, new_entry) -> None:
    """An installation from before this setting keeps nothing until it is turned on, at any time."""
    entry = await new_entry(MAILBOX)
    odd = mail("A package of ideas", "Nothing was sent.")
    await receive(hass, inbox, entry, odd)
    assert await listed(hass) == {"enabled": False, "count": 0, "mails": []}
    hass.config_entries.async_update_entry(entry, options={"log_ignored": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    for _ in range(2):  # each mail once
        await press_reread(hass)
        assert (await listed(hass))["count"] == 1
    # Understood since, by a newer version: it leaves the list.
    await receive(hass, inbox, entry)
    inbox.return_value = found(mail("Your package has shipped", f"Order {ORDER}", ident="A-package-of-ideas"))
    await press_reread(hass)
    assert not (await listed(hass))["count"]


async def test_the_mails_before_an_outage_are_kept(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX, log_ignored=True)
    with patch.object(engine, "detect", side_effect=EngineUnreachable("down")):
        await receive(
            hass, inbox, entry, mail("A package of ideas"),
            mail("Your package has shipped", f"Order {ORDER}\nTracking number: {UPS}", ident="zz"),
        )
    assert "A package of ideas" in await reasons(hass)


async def test_only_the_last_ones_are_kept_until_cleared_or_removed(hass, engine, inbox, new_entry, hass_storage) -> None:
    entry = await new_entry(MAILBOX, log_ignored=True)
    await ignored_mails(hass).async_note(
        [(mail(f"Offer {'x' * n}"), "subject_unknown") for n in range(MAX_IGNORED_MAILS + 5)], [], "Gmail",
    )
    told = await listed(hass, clear=True)
    assert told["count"] == MAX_IGNORED_MAILS and told["mails"][0]["subject"] == "Offer xxxxx"
    assert not (await listed(hass))["count"]
    await ignored_mails(hass).async_note([(mail("Offer"), "subject_unknown")], [], "Gmail")
    assert f"{DOMAIN}.ignored_mails" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    assert f"{DOMAIN}.ignored_mails" not in hass_storage


async def test_the_action_is_for_administrators(hass, engine, new_entry, hass_read_only_user) -> None:
    from homeassistant.core import Context

    await new_entry()
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN, "ignored_mails", {}, blocking=True, return_response=True, context=Context(user_id=hass_read_only_user.id),
        )


async def test_the_settings_give_the_link(hass, engine, new_entry) -> None:
    entry = await new_entry()
    await ignored_mails(hass).async_note([(mail("Offer"), "subject_unknown")], [], "Gmail")
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["description_placeholders"] == {"count": "1", "link": '<a href="/signed" target="_blank">', "end_link": "</a>"}
    assert form["data_schema"]({})["log_ignored"] is False
    hass.config_entries.async_update_entry(entry, options={"log_ignored": True})
    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["data_schema"]({})["log_ignored"] is True


async def test_the_link_gives_the_file(
    hass, engine, new_entry, hass_client_no_auth, hass_client, hass_read_only_access_token,
) -> None:
    """With the real server of Home Assistant."""
    set.discard(hass.config.components, "http")  # the one of `frontend` does nothing
    assert await async_setup_component(hass, "http", {})
    # Before the first client: its server accepts no other address once it runs, when it comes before the one of Home Assistant.
    entry = await new_entry()
    assert await async_setup_component(hass, "config", {})
    await ignored_mails(hass).async_note([(mail("Énorme offre", ident="offer"), "subject_unknown")], [], "Gmail")
    anyone = await hass_client_no_auth()
    assert (await anyone.get(ignored.URL)).status == HTTPStatus.UNAUTHORIZED
    reader = await hass_client(hass_read_only_access_token)
    assert (await reader.get(ignored.URL)).status == HTTPStatus.FORBIDDEN
    admin = await hass_client()
    answer = await admin.get(ignored.URL)
    assert answer.status == HTTPStatus.OK and answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["Content-Disposition"].startswith('attachment; filename="ignored_mails_20')
    told = await answer.json()
    assert (told["count"], told["mails"][0]["subject"]) == (1, "Énorme offre")

    # From the settings: the link alone is enough, without signing in again.
    with patch("custom_components.parcel_butler.config_flow.async_download_link", ignored.async_download_link):
        form = await (await admin.post("/api/config/config_entries/options/flow", json={"handler": entry.entry_id})).json()
    link = re.fullmatch(r'<a href="([^"]+)" target="_blank">', form["description_placeholders"]["link"])[1]
    assert (await anyone.get(link)).status == HTTPStatus.OK
    assert (await anyone.get(link.replace("authSig=", "authSig=x"))).status == HTTPStatus.UNAUTHORIZED


def test_the_headers_of_shops_are_kept_and_of_nobody_else() -> None:
    """Not opened, for their subject: those of a person or an unknown sender leave no trace."""
    mails = {
        1: raw("Amazon <info@amazon.com>", "Our best offers"), 2: raw("Jane <jane@friends.example>", "Dinner tonight?"),
        3: raw("Amazon <info@amazon.com>", "Your package has shipped"),
    }
    with patch.dict(MAILS, mails, clear=True), patch.object(imaplib, "IMAP4_SSL", return_value=Server()):
        told = scan(ACCOUNT, {}, date(2026, 12, 1))["INBOX"]
    assert [m.subject for m in told.mails] == ["Your package has shipped"]
    assert [m.subject for m in told.skipped] == ["Our best offers"]


@pytest.mark.parametrize(("subject", "text", "sender", "reason"), [
    ("Our best offers", "", "Amazon <info@amazon.com>", "subject_unknown"),
    ("[someone/parcel] New release", "", "GitHub <x@github.com>", "subject_excluded"),
    ("A package of ideas", "", "Amazon <info@amazon.com>", "no_shipment"),
])
def test_reasons(subject, text, sender, reason) -> None:
    assert why_ignored(mail(subject, text, sender)) == reason
