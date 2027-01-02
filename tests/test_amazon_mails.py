"""Amazon parcels that a mail tells about and that the account no longer lists. The mails and the pages are invented."""

from datetime import timedelta
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

import pytest

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.shops import ShopAuthError, ShopCaptchaError, ShopError
from custom_components.parcel_butler.shops.amazon import MAX_TRIES, Amazon, shipment_in
from custom_components.parcel_butler.sources import shop_session

from .samples import raw
from .test_integration import parcels, press_reread
from .test_shops import (  # noqa: F401
    AMAZON,
    BASE,
    NOW,
    ORDER,
    OTHER,
    again,
    amazon_parcel,
    link,
    new_shop,
    no_pause,
    orders_page,
    shipped_mail,
    told,
    tracking_page,
)

ARTICLE = f"{BASE}/gp/r.html?U={quote(f'{BASE}/dp/B000000000?ref_=x', safe='')}"
FOLLOW = f"{BASE}/gp/r.html?U={quote(BASE + link(ORDER, 'SHIP1'), safe='')}"


def tracker_mail(subject: str, links: str, ident: str, days_ago: float) -> bytes:
    """An article whose name speaks of tracking, before any link that does."""
    return raw(
        "Amazon.fr <confirmation-commande@amazon.fr>", subject, ident=ident, when=dt_util.utcnow() - timedelta(days=days_ago),
        html=f'<p>N° de commande {ORDER}</p><a href="{ARTICLE}">GPS Tracker Carte T1000 po...</a>{links}',
    )


SHIPPED = 'Expédié : 2 "GPS Tracker Carte..."'


def test_the_name_of_an_article_is_not_a_link_to_the_tracking() -> None:
    ordered = read_mail(open_mail(tracker_mail("Commandés : 2 « GPS Tracker Carte... »", "", "<1@test>", 3)))
    assert (ordered.stage, ordered.track_url) == ("ordered", "")
    shipped = read_mail(open_mail(tracker_mail(SHIPPED, f'<a href="{FOLLOW}">Suivez le colis</a>', "<2@test>", 2)))
    assert shipment_in(shipped.track_url) == "SHIP1"
    assert shipped.shop_links[0][1] == "Suivez le colis"


def test_an_article_of_any_shop() -> None:
    mail = open_mail(raw(
        "Shop <info@shop.example>", "Your order 7001234567 has shipped",
        html='<p>Your order 7001234567 has shipped.</p><p>GPS Tracker for cats</p><p>Quantity: 1</p>'
        '<a href="https://shop.example/p/1">GPS Tracker for cats</a><a href="https://shop.example/t/1">Track your parcel</a>',
    ))
    assert read_mail(mail).contents == "GPS Tracker for cats"
    assert read_mail(mail).track_url == "https://shop.example/t/1"


async def test_a_wrong_link_is_replaced_when_the_mails_are_read_again(hass, engine, new_shop, told) -> None:  # noqa: F811
    entry = await new_shop(tracker_mail(SHIPPED, f'<a href="{FOLLOW}">Suivez le colis</a>', "<2@test>", 2))
    (parcel,) = entry.runtime_data.parcels.values()
    parcel.url = ARTICLE  # as an earlier version kept it
    await press_reread(hass)
    (parcel,) = entry.runtime_data.parcels.values()
    assert shipment_in(parcel.url) == "SHIP1"


async def test_a_parcel_older_than_the_list(hass, engine, new_shop) -> None:  # noqa: F811
    """Its mail leads to its page: the account opens it, and the number and the day of delivery are known."""
    pages = {BASE + link(ORDER, "SHIP1"): tracking_page(code="DELIVERED", number="FR123456789", carrier="Livré par Amazon")}
    page = AsyncMock(side_effect=lambda session, url: pages.get(url, orders_page()))
    with patch.object(Amazon, "_async_page", page):
        entry = await new_shop(
            shipped_mail(when=dt_util.utcnow() - timedelta(days=40)), lookback_days=60, keep_days=60,
        )
        (account,) = entry.runtime_data.accounts.values()
        (parcel,) = await parcels(hass)
        assert (parcel["number"], parcel["stage"], parcel["needs"]) == ("FR123456789", "delivered", "")
        assert parcel["contents"] == "Lampe" and account.client.mailed == {"SHIP1": ORDER}
        # Finished: its page is not opened again.
        page.reset_mock()
        await again(hass, entry)
        assert page.await_count == 1 and account.client.mailed == {}


async def test_only_the_parcels_of_this_site(hass, engine, new_shop, told) -> None:  # noqa: F811
    await new_shop(shipped_mail(), data={**AMAZON, "site": "amazon.de"})
    client = next(iter(hass.config_entries.async_entries("parcel_butler")[0].runtime_data.accounts.values())).client
    assert client.mailed == {}


@pytest.mark.parametrize("answer", ["<html>Sorry</html>", tracking_page(OTHER, "SHIP9"), ShopAuthError("sign in")])
async def test_a_page_that_is_not_ours(hass, answer) -> None:
    """Of another account, or too old: the account still works, and the page is left alone after a few times."""
    client = Amazon(AMAZON)
    client.mailed = {"SHIP1": ORDER}
    with patch.object(client, "_async_page", AsyncMock()) as page:
        for _ in range(MAX_TRIES):
            page.side_effect = [orders_page(), answer]
            assert await client.async_read(None, set(), NOW) == []
        page.side_effect = [orders_page()]
        assert await client.async_read(None, set(), NOW) == []


async def test_a_page_that_does_not_answer_is_asked_again(hass) -> None:
    client = Amazon(AMAZON)
    client.mailed = {"SHIP1": ORDER}
    with patch.object(client, "_async_page", AsyncMock()) as page:
        for _ in range(MAX_TRIES + 1):
            page.side_effect = [orders_page(), ShopError("HTTP 503")]
            assert await client.async_read(None, set(), NOW) == []
        page.side_effect = [orders_page(), ShopCaptchaError("CAPTCHA")]
        with pytest.raises(ShopCaptchaError):
            await client.async_read(None, set(), NOW)
        page.side_effect = [orders_page(), tracking_page(code="BRAND_NEW")]
        (parcel,) = await client.async_read(None, set(), NOW)
        assert (parcel.key, parcel.stage, client.unknown) == ("SHIP1", None, {"BRAND_NEW"})


async def test_few_pages_at_a_time(hass) -> None:
    client = Amazon(AMAZON)
    client.mailed = {"A": ORDER, "B": OTHER, "C": OTHER}
    with (
        patch("custom_components.parcel_butler.shops.amazon.MAX_PAGES", 1),
        patch.object(client, "_async_page", AsyncMock(side_effect=[orders_page(), tracking_page(OTHER, "B")])),
    ):
        assert [p.key for p in await client.async_read(None, {"A"}, NOW)] == ["B"]


@pytest.mark.parametrize(("status", "headers", "times"), [
    (404, {}, MAX_TRIES),
    (302, {"Location": "https://www.amazon.de/"}, MAX_TRIES),
    (503, {}, MAX_TRIES + 2),  # no answer, this time
])
async def test_a_page_that_does_not_exist_is_given_up(hass, aioclient_mock, no_pause, status, headers, times) -> None:  # noqa: F811
    client = Amazon(AMAZON)
    client.mailed, client._cookies = {"SHIP1": ORDER}, {"a": "b"}
    aioclient_mock.get(f"{BASE}/your-orders/orders?timeFilter=last30", text=orders_page())
    aioclient_mock.get(BASE + link(ORDER, "SHIP1"), status=status, headers=headers)
    async with shop_session(hass) as session:
        for _ in range(MAX_TRIES + 2):
            assert await client.async_read(session, set(), NOW) == []
    assert sum("shipmentId" in str(call[1]) for call in aioclient_mock.mock_calls) == times


async def test_a_broken_link_does_not_lose_the_parcel(hass, engine, new_shop, told) -> None:  # noqa: F811
    entry = await new_shop(raw(
        "Amazon.fr <shipment-tracking@amazon.fr>", 'Expédié : "Lampe"', ident="<broken@test>",
        html=f'<p>Votre colis a été expédié.</p><p>N° de commande {ORDER}</p>'
        '<a href="https://[x/progress-tracker/package?shipmentId=SHIP1">Suivre votre colis</a>',
    ))
    (parcel,) = entry.runtime_data.parcels.values()
    assert (parcel.order, parcel.stage, parcel.url) == (ORDER, "shipped", "")


@pytest.mark.parametrize(("url", "tracks"), [
    ("https://shop.example/dp/t1", True), (f"{BASE}/dp/B000000000", False), ("https://www.amazon.co.uk/Cat-Tracker/dp/B0", False),
])
def test_only_amazon_has_articles_at_this_address(url, tracks) -> None:
    mail = open_mail(raw(
        "Shop <info@shop.example>", "Your order 7001234567 has shipped",
        html=f'<p>Your order 7001234567 has shipped.</p><a href="{url}">Track your parcel</a>',
    ))
    assert read_mail(mail).track_url == (url if tracks else "")
