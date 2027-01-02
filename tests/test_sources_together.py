"""When each source is read, and how what one says makes the others be asked."""

import asyncio
from datetime import timedelta
import time
from unittest.mock import AsyncMock, patch

import pytest

from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.engine import EngineUnreachable, NotFound
from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.parse import open_mail
from custom_components.parcel_butler.parcels import Parcel
from custom_components.parcel_butler.shops import ShopCaptchaError, ShopError, ShopParcel
from custom_components.parcel_butler.shops.amazon import Amazon

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails
from .test_shops import (  # noqa: F401
    AMAZON,
    VINTED,
    again,
    amazon_parcel,
    new_shop,
    no_pause,
    shipped_mail,
    told,
)


def ago(**since) -> str:
    return (dt_util.utcnow() - timedelta(**since)).isoformat()


def ahead(**wait) -> str:
    return (dt_util.utcnow() + timedelta(**wait)).isoformat()


async def minute(hass, entry) -> None:
    """What happens every minute."""
    await entry.runtime_data._async_track_tick(dt_util.utcnow())
    await hass.async_block_till_done(wait_background_tasks=True)


def only(sources):
    (source,) = sources.values()
    return source


def read_long_ago(account, minutes: int = 10) -> None:
    account.last_try = time.monotonic() - minutes * 60


# --- Carriers: asked as often as the parcel deserves now ---


async def followed(new_entry, **changes):
    entry = await new_entry()
    parcel = await entry.runtime_data.async_add(UPS)
    await entry.runtime_data.async_track_due()
    for key, value in {"stage": "registered", "checked": ago(hours=1), "next_check": ahead(hours=5), **changes}.items():
        setattr(parcel, key, value)
    return entry, parcel


@pytest.mark.parametrize(("changes", "asked"), [
    ({}, False),
    ({"stage": "out_for_delivery"}, True),  # a mail said so
    ({"expected": "today"}, True),  # or the day has come
    ({"stage": "out_for_delivery", "checked": "just now"}, False),
    ({"stage": "out_for_delivery", "not_before": "later"}, False),  # its carrier asked to wait
    ({"stage": "ready_for_pickup"}, False),
])
async def test_a_closer_parcel_is_asked_about_sooner(hass, engine, new_entry, changes, asked) -> None:
    values = {"today": dt_util.now().date().isoformat(), "just now": ago(minutes=2), "later": ahead(hours=1)}
    entry, _ = await followed(new_entry, **{k: values.get(v, v) for k, v in changes.items()})
    engine.asked.clear()
    await minute(hass, entry)
    assert bool(engine.asked) is asked
    await minute(hass, entry)
    assert len(engine.asked) == asked  # once


async def test_dates_that_cannot_be_read_stop_nothing(hass, engine, new_entry) -> None:
    entry, _ = await followed(new_entry, stage="out_for_delivery")
    odd = Parcel(number="ODD123456", added="", checked=ago(hours=1), next_check=ahead(hours=5))
    entry.runtime_data.parcels = {odd.id: odd, **entry.runtime_data.parcels}
    engine.asked.clear()
    await minute(hass, entry)
    assert [number for number, *_ in engine.asked] == [UPS]


async def test_a_mail_makes_the_carrier_be_asked(hass, engine, inbox, new_entry) -> None:
    engine.answer = {"carrier": "ups", "result": {"current_stage": "registered"}}
    inbox.return_value = {"INBOX": Scan([], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    parcel = await entry.runtime_data.async_add(UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    parcel.checked, parcel.next_check = ago(hours=1), ahead(hours=5)
    engine.asked.clear()
    await mails(hass, entry, inbox, raw(
        "UPS <mcinfo@ups.com>", "Your parcel is out for delivery today", f"Tracking number: {UPS}", ident="<out@test>",
    ))
    assert parcel.stage == "out_for_delivery"
    await minute(hass, entry)
    assert len(engine.asked) == 1


@pytest.mark.parametrize("error", [EngineUnreachable("down"), NotFound("not_found", 3600), ValueError("odd")])
async def test_who_cannot_answer_is_left_alone(hass, engine, new_entry, error) -> None:
    engine.answer = error
    entry, parcel = await followed(new_entry, stage="out_for_delivery", checked=ago(hours=2), next_check=None)
    engine.asked.clear()
    await minute(hass, entry)
    await minute(hass, entry)
    assert len(engine.asked) == 1 and parcel.next_check > ahead(minutes=4)


# --- Accounts: read on their own turn, or when a mail calls for it ---


async def test_accounts_do_not_wait_for_the_mailboxes(hass, new_shop, inbox, told) -> None:  # noqa: F811
    entry = await new_shop(scan_minutes=240)
    account, calls, scans = only(entry.runtime_data.accounts), told.call_count, inbox.call_count
    await minute(hass, entry)
    assert told.call_count == calls
    account.next_read = time.monotonic() - 1
    await minute(hass, entry)
    await minute(hass, entry)
    assert (told.call_count, inbox.call_count) == (calls + 1, scans)


async def test_a_mail_calls_the_account_of_a_carrier(hass, new_shop, inbox, told) -> None:  # noqa: F811
    """The carrier's site is not asked about a parcel that its account follows: nothing else would tell the news."""
    told.return_value = [ShopParcel(
        key=UPS, number=UPS, shop="A sender", carrier="ups", by_carrier=True, tells_all=True, stage="in_transit",
        events=[{"time": ago(hours=3), "text": "Sorted", "place": "", "stage": None}],
    )]
    entry = await new_shop()
    account, calls = only(entry.runtime_data.accounts), told.call_count
    read_long_ago(account)
    await mails(hass, entry, inbox, raw(
        "UPS <mcinfo@ups.com>", "Your parcel is out for delivery today", f"Tracking number: {UPS}", ident="<out@test>",
    ))
    assert only(entry.runtime_data.parcels).stage == "out_for_delivery"
    assert told.call_count == calls + 1


async def test_a_mail_without_a_number_calls_the_account(hass, new_shop, inbox, told) -> None:  # noqa: F811
    entry = await new_shop()
    manager = entry.runtime_data
    account, calls = only(manager.accounts), told.call_count
    read_long_ago(account)
    told.return_value = [amazon_parcel(number=UPS, carrier="ups")]
    await mails(hass, entry, inbox, shipped_mail())
    assert told.call_count == calls + 1
    parcel = only(manager.parcels)
    assert parcel.number == UPS and not manager.awaits_account(parcel)
    await manager.async_scan()
    assert told.call_count == calls + 1  # the next one on its turn


async def test_called_twice_the_shop_is_not_asked_twice(hass, new_shop, inbox, told) -> None:  # noqa: F811
    entry = await new_shop()
    manager = entry.runtime_data
    account, calls = only(manager.accounts), told.call_count
    await mails(hass, entry, inbox, shipped_mail())
    parcel = only(manager.parcels)
    assert told.call_count == calls and manager.awaits_account(parcel)  # it was just read: in 5 minutes
    assert 200 < account.next_read - time.monotonic() <= 300
    # "Number missing" is not told when the account is about to give it.
    now = dt_util.utcnow()
    entry_of = {"kinds": ["number_missing"], "since": ago(minutes=5), "last": ago(minutes=5)}
    assert not manager.notices._settled(parcel, entry_of, now)
    assert manager.notices._settled(parcel, {**entry_of, "since": ago(minutes=31)}, now)
    account.next_read = time.monotonic() - 1
    await minute(hass, entry)
    assert told.call_count == calls + 1 and manager.notices._settled(parcel, entry_of, now)


async def test_only_the_account_of_this_shop_is_called(hass, new_shop, inbox, told) -> None:  # noqa: F811
    entry = await new_shop(data=VINTED)
    await mails(hass, entry, inbox, shipped_mail())
    assert not only(entry.runtime_data.accounts).awaited


async def test_a_refused_account_is_not_called(hass, new_shop, inbox, told) -> None:  # noqa: F811
    told.side_effect = ShopCaptchaError("x")
    entry = await new_shop()
    account = only(entry.runtime_data.accounts)
    read_long_ago(account)
    calls = told.call_count
    await mails(hass, entry, inbox, shipped_mail())
    await minute(hass, entry)
    assert told.call_count == calls and account.next_read - time.monotonic() > 5 * 3600


# --- The engine was away ---


async def test_mails_are_read_once_the_engine_is_back(hass, engine, new_shop, inbox, told) -> None:  # noqa: F811
    entry = await new_shop(scan_minutes=240)
    manager = entry.runtime_data
    box, account = only(manager.mailboxes), only(manager.accounts)
    engine.down = EngineUnreachable("down")
    read_long_ago(account)
    account.next_read = time.monotonic() - 1
    told.return_value = [amazon_parcel(number=UPS)]
    await mails(hass, entry, inbox, raw("UPS <mcinfo@ups.com>", "Your parcel has shipped", f"Tracking number: {UPS}", ident="<new@test>"))
    assert (box.error, account.error) == ("engine", "engine")
    calls, scans = told.call_count, inbox.call_count
    box.retry = account.next_read = time.monotonic() - 1
    await minute(hass, entry)
    assert (told.call_count, inbox.call_count) == (calls, scans)  # nothing is asked for nothing
    engine.down = None
    await minute(hass, entry)
    assert (told.call_count, inbox.call_count) == (calls + 1, scans + 1)
    assert (box.error, account.error) == ("", "") and only(manager.parcels).number == UPS


# --- An account that cannot be read ---


@pytest.mark.parametrize(("error", "readings"), [(ShopError("x"), 4), (ValueError("x"), 4), (ShopCaptchaError("x"), 1)])
async def test_the_carrier_takes_over_from_its_account(hass, engine, new_shop, told, error, readings) -> None:  # noqa: F811
    parcel_there = ShopParcel(
        key=UPS, number=UPS, shop="A sender", carrier="ups", by_carrier=True, tells_all=True, stage="in_transit",
        events=[{"time": ago(hours=3), "text": "Sorted", "place": "", "stage": None}],
    )
    told.return_value = [parcel_there]
    entry = await new_shop()
    key, parcel = next(iter(entry.runtime_data.accounts)), only(entry.runtime_data.parcels)
    assert parcel.followed == key and not engine.asked
    told.side_effect = error
    for _ in range(readings - 1):
        await again(hass, entry)
    await minute(hass, entry)
    assert parcel.followed == key and not engine.asked
    await again(hass, entry)
    await minute(hass, entry)
    assert parcel.followed == "" and len(engine.asked) == 1
    told.side_effect = None
    only(entry.runtime_data.accounts).error = ""
    await again(hass, entry)
    assert parcel.followed == key and only(entry.runtime_data.accounts).missed == 0


# --- Restarts and changes of settings ---


async def restart(hass, entry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_restart_does_not_insist(hass, new_shop, told) -> None:  # noqa: F811
    entry = await new_shop()
    calls, read_at = told.call_count, only(entry.runtime_data.accounts).last_scan
    await restart(hass, entry)
    account = only(entry.runtime_data.accounts)
    assert told.call_count == calls and account.last_scan == read_at
    assert 0 < account.next_read - time.monotonic() <= 300
    read_long_ago(account)
    await restart(hass, entry)
    assert told.call_count == calls + 1


async def test_the_pause_after_a_captcha_holds_through_a_restart(hass, new_shop, told) -> None:  # noqa: F811
    told.side_effect = ShopCaptchaError("x")
    entry = await new_shop()
    key, calls = next(iter(entry.runtime_data.accounts)), told.call_count
    ir.async_delete_issue(hass, "parcel_butler", f"shop_captcha_{key}")  # as Home Assistant does when it stops
    read_long_ago(only(entry.runtime_data.accounts))
    await restart(hass, entry)
    account = only(entry.runtime_data.accounts)
    assert told.call_count == calls and account.error == "captcha"
    assert 5 * 3600 < account.next_read - time.monotonic() <= 6 * 3600
    assert ir.async_get(hass).async_get_issue("parcel_butler", f"shop_captcha_{key}")
    # A new sign-in ends it.
    told.side_effect = None
    with patch.object(Amazon, "async_sign_out", AsyncMock()):
        hass.config_entries.async_update_subentry(entry, entry.subentries[key], data={**AMAZON, "signed_in": 99})
        await hass.async_block_till_done(wait_background_tasks=True)
    assert told.call_count == calls + 1 and not only(entry.runtime_data.accounts).error


# --- Readings that meet ---


async def test_the_mailboxes_wait_for_the_reading_under_way(hass, engine, inbox, new_entry) -> None:
    inbox.return_value = {"INBOX": Scan([open_mail(shipped_mail())], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    manager, scans = entry.runtime_data, inbox.call_count
    await manager._reading.acquire()
    ticks = [hass.async_create_task(manager._async_scan_tick(dt_util.utcnow())) for _ in range(3)]
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert inbox.call_count == scans
    manager._reading.release()
    await asyncio.gather(*ticks)
    assert inbox.call_count == scans + 1


async def test_refresh_pressed_twice_asks_once(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await entry.runtime_data.async_add(UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.asked.clear()
    scans = inbox.call_count
    answer = engine.track

    async def slow(*args):
        await asyncio.sleep(0.01)
        return await answer(*args)

    with patch.object(engine, "track", slow):
        await asyncio.gather(*(entry.runtime_data.async_refresh() for _ in range(3)))
    assert (len(engine.asked), inbox.call_count) == (1, scans + 1)
