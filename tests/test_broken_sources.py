"""A source that worked and no longer does: said once it lasts, and only then."""

from datetime import timedelta
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import aiohttp
import pytest

from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import EngineError, NotFound
from custom_components.parcel_butler.health import Health
from custom_components.parcel_butler.mail.imap import MailError, MailFolderError
from custom_components.parcel_butler.shops import (
    ShopAsideError,
    ShopAuthError,
    ShopCaptchaError,
    ShopError,
    dhl_account,
    inpost,
    instabox,
)
from custom_components.parcel_butler.shops.amazon import Amazon
from custom_components.parcel_butler.sources import shop_client, shop_session

from .conftest import MAILBOX
from .samples import UPS
from .test_failures import ACCOUNTS
from .test_integration import act
from .test_shops import (
    AMAZON,
    BASE,
    NOW,
    ORDER,
    OTHER,
    VINTED,
    again,
    amazon_parcel,
    link,
    new_shop,
    no_pause,
    orders_page,
    told,
    tracking_page,
)

__all__ = ["new_shop", "no_pause", "told"]
MOVING = {"carrier": "ups", "result": {"current_stage": "in_transit", "events": [
    {"instant": dt_util.utcnow().isoformat(), "description": "Left", "stage": "in_transit"},
]}}


def alerts(hass) -> dict[str, ir.IssueEntry]:
    return {issue: entry for (_, issue), entry in ir.async_get(hass).issues.items() if "_broken_" in issue}


def silence(name: str = "Amazon") -> ShopError:
    err = ShopError(f"{name} does not answer: ClientError")
    err.__cause__ = aiohttp.ClientError()
    return err


def age(entry, hours: float = 25) -> None:
    """As if the failures had started that much earlier."""
    for health in entry.runtime_data.health.values():
        if health.since:
            health.since = (dt_util.parse_datetime(health.since) - timedelta(hours=hours)).isoformat()


async def track(hass, entry, times: int = 1) -> None:
    for _ in range(times):
        for parcel in entry.runtime_data.parcels.values():
            parcel.next_check = None
        await entry.runtime_data.async_track_due()
        await hass.async_block_till_done(wait_background_tasks=True)


# --- When to say it ---


def test_broken_only_once_it_lasts() -> None:
    health = Health(worked=True)
    for hour in range(0, 24, 6):
        health.fail(NOW + timedelta(hours=hour), "x")
        assert not health.broken(NOW + timedelta(hours=hour))
    health.fail(NOW + timedelta(hours=24), "x")
    assert health.broken(NOW + timedelta(hours=24))
    assert Health.load({**health.dump(), "from_later": 1}) == health
    health.worked = False
    assert not health.broken(NOW + timedelta(hours=24)), "it never worked: nothing broke"
    health.fail(NOW + timedelta(days=9), "x")
    assert health.failures == 1, "not asked for days: another story"


def test_few_failures_are_not_enough() -> None:
    health = Health(worked=True)
    for hour in (0, 20, 40):
        health.fail(NOW + timedelta(hours=hour), "x")
    assert not health.broken(NOW + timedelta(hours=40))


# --- Accounts ---


async def test_account_that_changed(hass, new_shop, told) -> None:
    entry = await new_shop()
    key = next(iter(entry.runtime_data.accounts))
    told.side_effect = ShopError("the list of orders was not recognized")
    for _ in range(3):
        await again(hass, entry)
    age(entry)
    assert not alerts(hass)
    await again(hass, entry)
    issue = alerts(hass)[f"shop_broken_{key}"]
    assert issue.translation_key == "shop_broken"
    said = issue.translation_placeholders
    assert said["source"] == "Amazon (amazon.fr)" and said["reason"] == "the list of orders was not recognized"
    report = parse_qs(urlsplit(said["report"]).query)
    assert report["title"] == ["Amazon (amazon.fr) can no longer be read"] and report["template"] == ["bug.yml"]
    assert "not recognized" in report["problem"][0] and report["version"] and report["homeassistant"]
    assert "example.org" not in said["report"] + said["known"] and "A+shop" not in said["report"], "the report is public"
    shown = (await async_get_config_entry_diagnostics(hass, entry))["shops"][0]["failing"]
    assert shown["failures"] == 4 and shown["reason"]
    # It holds through a restart, and goes away with the first good answer.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.health[key].failures == 4 and alerts(hass)  # it was just asked: a restart does not insist
    told.side_effect = None
    await again(hass, entry)
    assert not alerts(hass) and entry.runtime_data.health[key].failures == 0


async def test_account_removed(hass, new_shop, told) -> None:
    entry = await new_shop()
    key = next(iter(entry.runtime_data.accounts))
    told.side_effect = ShopError("changed")
    for _ in range(4):
        age(entry)
        await again(hass, entry)
    assert alerts(hass)
    with patch.object(Amazon, "async_sign_out", AsyncMock()):
        hass.config_entries.async_remove_subentry(entry, key)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert not alerts(hass) and key not in entry.runtime_data.health


async def test_account_that_never_worked(hass, new_shop, told) -> None:
    told.side_effect = ShopError("changed")
    entry = await new_shop()
    for _ in range(5):
        age(entry)
        await again(hass, entry)
    assert not alerts(hass)


@pytest.mark.parametrize("hours", [1, 13])
async def test_connection_or_site(hass, new_shop, told, inbox, hours) -> None:
    """A site that does not answer is only to blame if another source does."""
    entry = await new_shop()
    told.side_effect, inbox.side_effect = silence(), MailError("no route for test@example.org")
    for _ in range(4):
        await again(hass, entry)
    age(entry)
    entry.runtime_data._online = dt_util.utcnow() - timedelta(hours=hours)
    await again(hass, entry)
    found = alerts(hass)
    assert {i.translation_key for i in found.values()} == ({"shop_broken", "mailbox_broken"} if hours == 1 else set())
    for issue in found.values():
        assert "example.org" not in issue.translation_placeholders["report"] + issue.translation_placeholders["reason"]
    told.side_effect = inbox.side_effect = None
    await again(hass, entry)
    assert not alerts(hass)


@pytest.mark.parametrize("err", [ShopAuthError("no"), ShopCaptchaError("robot"), ShopAsideError("terms")])
async def test_not_a_change(hass, new_shop, told, err) -> None:
    """What another repair says, or what the user has to do."""
    entry = await new_shop()
    for _ in range(3):
        told.side_effect = ShopError("changed")
        await again(hass, entry)
    age(entry)
    told.side_effect = err
    await again(hass, entry)
    assert not alerts(hass)


async def test_unexpected_answer(hass, new_shop, told, inbox) -> None:
    """A crash in the reading is a source that changed too."""
    entry = await new_shop()
    told.side_effect = inbox.side_effect = KeyError("x")
    for _ in range(4):
        age(entry)
        await again(hass, entry)
    assert {i.translation_placeholders["reason"] for i in alerts(hass).values()} == {"KeyError"} and len(alerts(hass)) == 2


async def test_list_that_became_empty(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel()]
    entry = await new_shop()
    key = next(iter(entry.runtime_data.accounts))
    parcel = next(iter(entry.runtime_data.parcels.values()))
    told.return_value = []
    await again(hass, entry)
    assert entry.runtime_data.health[key].reason == "the list is empty, although a parcel is on its way"
    assert not entry.runtime_data.accounts[key].error
    parcel.mail_date = parcel.updated = (dt_util.utcnow() - timedelta(days=11)).isoformat()
    await again(hass, entry)
    assert not entry.runtime_data.health[key].failures, "shops forget old parcels"


async def test_states_that_changed(hass, new_shop, told) -> None:
    told.return_value = [amazon_parcel(stage=None), amazon_parcel(stage=None, key="SHIP2", order=OTHER)]
    entry = await new_shop()
    key = next(iter(entry.runtime_data.accounts))
    assert entry.runtime_data.health[key].reason == "no parcel has a state that is known"


# --- Mailboxes ---


async def test_missing_folder_has_its_own_repair(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    inbox.side_effect = MailFolderError("Shopping", [])
    for _ in range(5):
        age(entry)
        await entry.runtime_data.async_scan()
    assert not alerts(hass)


# --- Carriers ---


@pytest.mark.parametrize(("reason", "online", "said"), [
    ("schema", False, True), ("challenge", False, True), ("transport", True, True), ("transport", False, False),
    ("rate_limited", True, False), ("indeterminate", True, False),
])
async def test_carrier_that_changed(hass, engine, new_entry, reason, online, said) -> None:
    engine.answer = MOVING
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.health["carrier_ups"].worked
    engine.answer = EngineError(reason)
    await track(hass, entry, 4)
    age(entry)
    entry.runtime_data._online = dt_util.utcnow() if online else None
    await track(hass, entry)
    assert bool(alerts(hass)) is said
    failing = (await async_get_config_entry_diagnostics(hass, entry))["failing_carriers"]
    assert ("ups" in failing) is (reason not in ("rate_limited", "indeterminate"))
    if said:
        issue = alerts(hass)["carrier_broken_carrier_ups"]
        assert issue.translation_placeholders["source"] == "UPS" and UPS not in issue.translation_placeholders["report"]
        engine.answer = MOVING
        await track(hass, entry)
        assert not alerts(hass)


async def test_carrier_without_parcel_any_more(hass, engine, new_entry) -> None:
    engine.answer = MOVING
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.answer = EngineError("schema")
    for _ in range(4):
        await track(hass, entry)
        age(entry)
    await track(hass, entry)
    assert alerts(hass)
    entry.runtime_data.parcels.clear()
    await track(hass, entry)
    assert not alerts(hass) and entry.runtime_data.health["carrier_ups"].worked


@pytest.mark.parametrize("answer", [NotFound("not_found"), {"carrier": "ups", "result": {"current_stage": "pending"}}])
async def test_carrier_that_forgets_a_parcel_on_its_way(hass, engine, new_entry, answer) -> None:
    engine.answer = MOVING
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    engine.answer = answer
    await track(hass, entry)
    assert entry.runtime_data.health["carrier_ups"].reason == "not_found"


async def test_unknown_number_says_nothing(hass, engine, new_entry) -> None:
    """A number that the carrier never knew. But it answers: it is within reach again."""
    engine.answer = EngineError("transport")
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.health["carrier_ups"].failures
    engine.answer = NotFound("not_found")
    await track(hass, entry)
    assert not entry.runtime_data.health["carrier_ups"].failures


async def test_known_before_this_version(hass, engine, new_entry, hass_storage) -> None:
    engine.answer = MOVING
    entry = await new_entry()
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    await hass.config_entries.async_unload(entry.entry_id)
    del hass_storage[f"parcel_butler.{entry.entry_id}"]["data"]["health"]
    engine.answer = EngineError("schema")
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.runtime_data.health["carrier_ups"].worked


# --- What each account answers ---


@pytest.mark.parametrize(("shop", "answer"), [
    ("vinted_go", [{"code": "1"}]),
    ("inpost", {"parcels": [{"number": "1"}]}),
    ("postnl", {"data": {"trackedShipments": {"receiverShipments": [{"code": "3S"}]}}}),
    ("swiss_post", {"inProgress": [{"number": "99"}]}),
    ("airmee", [{"number": "1"}]),
    ("instabox", {"receiving": [{"meta": {"code": "T"}}]}),
])
async def test_renamed_fields(hass, aioclient_mock, shop, answer) -> None:
    renew, access, method, url = ACCOUNTS[shop]
    aioclient_mock.post(renew, json=access)
    aioclient_mock.request(method, url, json=answer)
    if shop == "instabox":
        aioclient_mock.get(f"{instabox.API}/jwt/cards/inactive", json={"receiving": []})
    client = shop_client({"shop": shop, "token": "OLD", "device": "D"}, lambda _: None)
    async with shop_session(hass) as session:
        with pytest.raises(ShopError, match="without") as caught:
            await client.async_read(session, set(), NOW)
    assert not isinstance(caught.value, (ShopAuthError, ShopAsideError))


async def test_renamed_fields_in_italy_and_at_dhl(hass) -> None:
    italian = inpost.InPost({"token": "T", "market": "IT"})
    german = dhl_account.DhlAccount({"token": "T"})
    with (
        patch.object(italian, "_async_get", AsyncMock(return_value={"parcels": [{"number": "1"}]})),
        patch.object(german, "_async_get", AsyncMock(return_value=[{"nummer": "1"}])),
    ):
        for client in (italian, german):
            with pytest.raises(ShopError, match="without"):
                await client.async_read(None, set(), NOW)


async def test_amazon_pages_that_changed(hass) -> None:
    client = Amazon(AMAZON)
    good, page = orders_page((ORDER, ["SHIP1"])), AsyncMock()
    with patch.object(client, "_async_page", page):
        # The box around each parcel has another name: the list looks like the one of someone who bought nothing.
        page.side_effect = [good.replace("delivery-box", "new-box")]
        assert await client.async_read(None, set(), NOW) == [] and client.odd
        page.side_effect = [orders_page()]
        assert await client.async_read(None, set(), NOW) == [] and not client.odd
        # One page is odd: maybe that parcel only. Two of them, or one that was read before: Amazon changed.
        page.side_effect = [good, "<html>"]
        with pytest.raises(ShopAsideError):
            await client.async_read(None, set(), NOW)
        page.side_effect = [orders_page((ORDER, ["SHIP1", "SHIP2"])), "<html>", "<html>"]
        with pytest.raises(ShopError) as caught:
            await client.async_read(None, set(), NOW)
        assert not isinstance(caught.value, ShopAsideError)
        client.known = {"SHIP1": (BASE + link(ORDER, "SHIP1"), ORDER)}
        page.side_effect = [good, "<html>"]
        with pytest.raises(ShopError) as caught:
            await client.async_read(None, set(), NOW)
        assert not isinstance(caught.value, ShopAsideError)
        page.side_effect = [good, tracking_page()]
        assert [p.key for p in await client.async_read(None, set(), NOW)] == ["SHIP1"]


async def test_odd_list_counts_as_a_failure(hass, new_shop, told) -> None:
    entry = await new_shop()
    key, account = next(iter(entry.runtime_data.accounts.items()))
    account.client.odd = "the parcels in the list of orders were not recognized"
    await again(hass, entry)
    assert entry.runtime_data.health[key].failures == 1 and not account.error


async def test_parcels_that_the_account_never_listed(hass, engine, new_shop, told) -> None:
    """Bought on Vinted, sent with another carrier: the account at Vinted Go is empty, and rightly so."""
    engine.answer = MOVING
    entry = await new_shop(data=VINTED)
    await act(hass, "add_parcel", number=UPS)
    await hass.async_block_till_done(wait_background_tasks=True)
    parcel = next(iter(entry.runtime_data.parcels.values()))
    parcel.shop, parcel.mailbox, parcel.mail_date = "Vinted", MAILBOX["email"], dt_util.utcnow().isoformat()
    key = next(iter(entry.runtime_data.accounts))
    for _ in range(5):
        age(entry)
        await again(hass, entry)
    assert parcel.events and not parcel.final and not entry.runtime_data.health[key].failures and not alerts(hass)
