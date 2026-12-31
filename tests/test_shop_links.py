"""The tracking pages of shops, which give the number that their mails lack."""

from dataclasses import replace
import json
import pathlib
from time import monotonic
from unittest.mock import patch

import pytest

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.parcel_butler.const import SHOP_LINKS_PORT
from custom_components.parcel_butler.diagnostics import async_get_config_entry_diagnostics
from custom_components.parcel_butler.engine import Detection, Engine, ShopLinks
from custom_components.parcel_butler.mail.parse import open_mail, read_mail

from .conftest import MAILBOX
from .samples import UPS, raw
from .test_all_sources import mails, track
from .test_integration import act, parcels

REDIRECT = "https://u1.ct.sendgrid.net/ls/click?upn=abc"
PAGE = f"https://track.aftership.com/ups/{UPS}"
FOUND = ShopLinks((Detection(UPS, "ups", True, (), True, ""),))


def shipped(link: str = REDIRECT, words: str = "Track your parcel", order: str = "no. 10012345", **more) -> bytes:
    return raw(
        "Example Shop <orders@shop.example>", "Your order has shipped",
        html=f'<p>Your order {order} is on its way.</p><a href="{link}">{words}</a><a href="https://shop.example/help">Help</a>', **more,
    )


def test_links_kept() -> None:
    reading = read_mail(open_mail(shipped()))
    assert reading.shop_links == [(REDIRECT, "Track your parcel"), ("https://shop.example/help", "Help")]
    carrier = read_mail(open_mail(shipped("https://www.ups.com/track?tracknum=" + UPS)))
    assert [url for url, _ in carrier.shop_links] == ["https://shop.example/help"]


def test_nothing_to_follow_before_it_leaves_or_once_delivered() -> None:
    for subject, text in (("Order confirmation", "Thank you for your order"), ("Your order was delivered", "Delivered")):
        mail = raw("Example Shop <orders@shop.example>", subject, html=f'<p>{text} ORDER-12345. We ship it to you.</p><a href="{REDIRECT}">Track</a>')
        reading = read_mail(open_mail(mail))
        assert reading is None or reading.shop_links == []


async def test_number_behind_the_link(hass, engine, new_entry, inbox) -> None:
    engine.linked = FOUND
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], parcel["needs"], parcel["shop"]) == (UPS, "ups", "", "Example Shop")
    assert len(engine.links_asked) == 1


async def test_a_number_in_the_mail_is_enough(hass, engine, new_entry, inbox) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped(order=f"no. 10012345. Tracking number: {UPS}"))
    assert (await parcels(hass))[0]["number"] == UPS and not engine.links_asked
    # Nor is it asked again for the next mails of this order.
    await mails(hass, entry, inbox, raw(
        "Example Shop <orders@shop.example>", "Your order is out for delivery", html=f'<p>Your order no. 10012345 arrives today.</p><a href="{REDIRECT}">Track</a>',
    ))
    assert len(await parcels(hass)) == 1 and not engine.links_asked


async def test_shared_page_with_the_published_engine_only(hass, engine, new_entry, inbox) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped(PAGE))
    assert (await parcels(hass))[0]["number"] == UPS


async def test_carrier_that_the_page_does_not_tell(hass, engine, new_entry, inbox) -> None:
    engine.linked = ShopLinks((Detection("AMBIGUOUS1", None, False, (), True, ""),))
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    (parcel,) = await parcels(hass)
    assert (parcel["number"], parcel["carrier"], [c["id"] for c in parcel["choices"]]) == ("AMBIGUOUS1", None, ["ups", "la-poste"])


async def test_asked_again_until_the_shop_has_a_number(hass, engine, new_entry, inbox) -> None:
    engine.linked = ShopLinks(again="https://shop.example/1/orders/2", session="cookie")
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    (parcel,) = entry.runtime_data.parcels.values()
    assert (parcel.needs, parcel.shop_link, parcel.shop_session) == ("number", "https://shop.example/1/orders/2", "cookie")
    await entry.runtime_data.async_track_due()
    await act(hass, "refresh")
    assert len(engine.links_asked) == 1  # not before its time, even when asked to refresh
    engine.linked = ShopLinks()
    await track(hass, entry)
    assert engine.links_asked[-1] == ([("https://shop.example/1/orders/2", "tracking")], "cookie") and parcel.shop_tries == 1
    second = "1Z999AA10123456785"
    engine.linked = ShopLinks((*FOUND.parcels, Detection(second, "ups", True, (), True, "")))
    await track(hass, entry)
    assert {(p["number"], p["shop"], p["needs"]) for p in await parcels(hass)} == {(UPS, "Example Shop", ""), (second, "Example Shop", "")}
    assert not parcel.shop_link


async def test_given_up_in_the_end(hass, engine, new_entry, inbox) -> None:
    engine.linked = ShopLinks(again=REDIRECT)
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    for _ in range(12):
        await track(hass, entry)
    assert len(engine.links_asked) == 9 and (await parcels(hass))[0]["needs"] == "number"


async def test_read_again_completes_the_same_parcel(hass, engine, new_entry, inbox) -> None:
    """Listed without a number by an earlier version, and without an order to recognize it."""
    entry = await new_entry(MAILBOX)
    mail = shipped(order="")
    await mails(hass, entry, inbox, mail)
    (before,) = await parcels(hass)
    engine.linked = FOUND
    (box,) = entry.runtime_data.mailboxes.values()
    await entry.runtime_data.async_reread(box)
    (after,) = await parcels(hass)
    assert (after["id"], after["number"]) == (before["id"], UPS)


async def test_removed_parcel_does_not_come_back(hass, engine, new_entry, inbox) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    await act(hass, "remove_parcel", parcel=(await parcels(hass))[0]["id"])
    asked, engine.linked = len(engine.links_asked), FOUND
    (box,) = entry.runtime_data.mailboxes.values()
    await entry.runtime_data.async_reread(box)
    assert await parcels(hass) == [] and len(engine.links_asked) == asked


async def test_request(hass, aioclient_mock) -> None:
    url = f"http://engine:{SHOP_LINKS_PORT}/shop-links"
    client = Engine(async_get_clientsession(hass), "http://engine:8080", "", SHOP_LINKS_PORT)
    aioclient_mock.post(url, json={"parcels": [{"number": UPS, "carrier": "unknown", "sure": False}]})
    assert (await client.shop_links([(REDIRECT, "Track")])).parcels == (Detection(UPS, None, False, (), True, ""),)
    assert aioclient_mock.mock_calls[0][2] == {"links": [{"url": REDIRECT, "words": "Track"}], "session": ""}
    aioclient_mock.clear_requests()
    aioclient_mock.post(url, json={"parcels": [], "again": {"url": PAGE}})
    assert await client.shop_links([(REDIRECT, "Track")]) == ShopLinks(again=PAGE, answered=True)
    assert await client.reads_links()


@pytest.mark.parametrize("answer", [{"status": 404, "text": "no"}, {"exc": TimeoutError()}, {"text": "<html>"}])
async def test_an_engine_without_it(hass, aioclient_mock, answer) -> None:
    """The published engine alone, or an app that could not be updated: the mails are still read."""
    aioclient_mock.post(f"http://engine:{SHOP_LINKS_PORT}/shop-links", **answer)
    session = async_get_clientsession(hass)
    assert await Engine(session, "http://engine:8080", "", SHOP_LINKS_PORT).shop_links([(REDIRECT, "Track")]) == ShopLinks()
    calls = len(aioclient_mock.mock_calls)
    assert not await Engine(session, "http://engine:8080").reads_links()
    assert await Engine(session, "http://engine:8080").shop_links([(REDIRECT, "Track")]) == ShopLinks()
    assert len(aioclient_mock.mock_calls) == calls


async def test_an_engine_that_the_user_runs(hass, aioclient_mock) -> None:
    """Is it our image? The published one is not asked for each mail."""
    url = f"http://engine:{SHOP_LINKS_PORT}/shop-links"
    client = Engine(async_get_clientsession(hass), "http://engine:8080", "secret", SHOP_LINKS_PORT, sure=False)
    aioclient_mock.post(url, exc=TimeoutError())
    for _ in range(3):
        assert await client.shop_links([(REDIRECT, "Track")]) == ShopLinks()
    assert len(aioclient_mock.mock_calls) == 1

    # Replaced by ours, it is found later, then no longer asked first.
    aioclient_mock.clear_requests()
    aioclient_mock.post(url, json={"parcels": [{"number": UPS, "carrier": "ups", "sure": True}]})
    with patch("custom_components.parcel_butler.engine.monotonic", return_value=monotonic() + 3601):
        for _ in range(2):
            assert (await client.shop_links([(REDIRECT, "Track")])).parcels[0].number == UPS
    assert [call[2]["links"] for call in aioclient_mock.mock_calls] == [[], *[[{"url": REDIRECT, "words": "Track"}]] * 2]
    assert all(call[3] == {"Authorization": "Bearer secret"} for call in aioclient_mock.mock_calls)


def test_same_port_in_the_app() -> None:
    script = (pathlib.Path(__file__).parent.parent / "parcel_engine/shop-links.mjs").read_text()
    assert f"const PORT = {json.dumps(SHOP_LINKS_PORT)};" in script


async def test_diagnostics_tell_what_the_links_gave(hass, engine, new_entry, inbox) -> None:
    """Without the address of any link: it opens an order."""
    engine.linked = replace(FOUND, answered=True, opened=("redirect resolved",))
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    data = await async_get_config_entry_diagnostics(hass, entry)
    assert data["shop_links"] == {"read_by_app": True, "mails": 1, "mails_with_number": 1, "page: redirect resolved": 1}
    assert REDIRECT not in json.dumps(data) and not data["parcels"][0]["link_to_ask_again"]
    assert entry.runtime_data._data()["links"]["mails"] == 1, "kept after a restart"


async def test_diagnostics_tell_that_the_app_does_not_answer(hass, engine, new_entry, inbox) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, shipped())
    links = (await async_get_config_entry_diagnostics(hass, entry))["shop_links"]
    assert (links["mails"], links["mails_with_number"], links["not_answered"]) == (1, 0, 1)
