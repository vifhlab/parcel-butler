"""The photo of the delivery, in the mails of those that give one."""

from __future__ import annotations

from base64 import urlsafe_b64encode
from datetime import timedelta
import json

import pytest
from pytest_homeassistant.common import async_capture_events

from homeassistant.util import dt as dt_util

from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.parcels import Parcel

from .conftest import MAILBOX
from .samples import UPS, photo_mail, raw as mail_of
from .test_all_sources import mails
from .test_integration import act, parcels

JPEG, PNG = b"\xff\xd8\xff" + b"photo", b"\x89PNG\r\n\x1a\n" + b"photo"
ORDER = "123-1234567-1234567"


def raw(*what, when=None, **more) -> bytes:
    """Written now: its carrier may have answered since the samples were."""
    return mail_of(*what, when=when or dt_util.utcnow() + timedelta(minutes=1), **more)


def token(kind: str = "DELIVERY_PHOTO") -> str:
    head, body = (urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=") for part in ({"alg": "HS256"}, {"documentType": kind}))
    return urlsafe_b64encode(f"{head}.{body}.signature".encode()).decode()


COLISSIMO = f"https://www.colissimo.fr/notification/picture/{token()}"
EVRI = "https://api.hermesworld.co.uk/enterprise-tracking-api/v1/parcels/urn:parcel_id:barcode:date:1:H00AA0000000001:2026-12-30/photo?passkey=0a-1b"
AMAZON = "https://us-prod-temp.s3.amazonaws.com/imageId-0a-1b?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=A%2Fus&X-Amz-Expires=9"
PIXEL = "https://www.colissimo.fr/open/pixel.gif?who=1"


def pictures(*urls: str) -> str:
    return '<p>Thank you, and see you soon for another parcel.</p><img src=""><img alt="none">' + "".join(f'<img src="{url.replace("&", "&amp;")}">' for url in urls)


def colissimo(*urls: str, number: str = UPS, subject: str = "Votre colis a bien été livré !") -> bytes:
    return raw(
        "La Poste-Colissimo <noreply@notif-colissimo-laposte.info>", subject, html=f"<p>N° du colis {number}</p>{pictures(*urls)}",
    )


def photo(mail: bytes) -> bytes | str:
    reading = read_mail(open_mail(mail))
    assert reading
    return reading.photo


@pytest.mark.parametrize(("sender", "subject", "url"), [
    ("Colissimo <noreply@notif-colissimo-laposte.info>", "Votre colis a bien été livré !", COLISSIMO),
    ("Evri <do-not-reply@evri.com>", "Evri has successfully delivered your parcel", EVRI),
    ("Amazon <order-update@amazon.com>", f"Delivered: Your Amazon.com order #{ORDER}", AMAZON),
    ("Amazon <order-update@amazon.co.uk>", "Delivered: 1 item", AMAZON.replace("us-prod-temp.s3", "gb-prod-temp.s3.eu-west-1")),
])
def test_the_address_of_the_photo(sender, subject, url) -> None:
    text = f"<p>Order {ORDER}</p>"
    assert photo(raw(sender, subject, html=text + pictures(PIXEL, url, PIXEL, url))) == url
    # Two photos: nothing says which one it is.
    other = COLISSIMO.replace(token(), token() + "%3D") if "picture" in url else url + "2"
    assert photo(raw(sender, subject, html=text + pictures(url, other))) == ""
    # The same address in the mail of anyone else.
    assert photo(raw("Shop <hello@shop.example>", "Your package was delivered", html=f"<p>Tracking number: {UPS}</p>" + pictures(url))) == ""


@pytest.mark.parametrize("url", [
    PIXEL,
    COLISSIMO.replace("https", "http"),
    COLISSIMO.replace("colissimo.fr", "colissimo.fr.evil.example"),
    COLISSIMO.replace("www.", "www.colissimo.fr@evil.example/"),
    f"https://www.colissimo.fr/notification/picture/{token('ADVERT')}",
    "https://www.colissimo.fr/notification/picture/../../open",
    "https://www.colissimo.fr/notification/picture/abc",
])
def test_no_other_picture(url) -> None:
    assert photo(colissimo(url)) == ""


def test_only_the_places_of_amazon() -> None:
    for url in (AMAZON.replace("us-", "xx-"), AMAZON.replace("imageId-", "advert-"), AMAZON.replace(".amazonaws.com", ".amazonaws.com.evil.example")):
        assert photo(raw("Amazon <order-update@amazon.com>", "Delivered: 1 item", html=f"<p>Order {ORDER}</p>" + pictures(url))) == ""


@pytest.mark.parametrize(("sender", "subject", "content", "named"), [
    ("UPS <mcinfo@ups.com>", "Your UPS Package was delivered", JPEG, {"ident": "<deliveryPhoto>"}),
    ("Walmart <help@walmart.com>", "Delivered: Gummies and 2 other items", PNG, {"ident": "<deliveryProofLabel>"}),
    ("FedEx <TrackingUpdates@fedex.com>", "Your shipment was delivered", JPEG, {"filename": "DeliveryPicture.jpeg"}),
])
def test_the_photo_in_the_mail(sender, subject, content, named) -> None:
    text = f"Your package was delivered. Order number: 2000123-45678901 {UPS}"
    assert photo(photo_mail(sender, subject, content, text, **named)) == content
    # Another picture, and the photo of another sender.
    assert photo(photo_mail(sender, subject, content, text, filename="logo.jpeg")) == b""
    assert not photo(photo_mail("Shop <hello@shop.example>", subject, content, text, **named))
    assert open_mail(photo_mail(sender, subject, content, text, filename="logo.jpeg")).attached == {}


def test_not_before_the_delivery() -> None:
    assert photo(colissimo(COLISSIMO, subject="Votre colis est en cours de livraison")) == ""


async def follow(hass, new_entry, **options):
    entry = await new_entry(MAILBOX, **options)
    await act(hass, "add_parcel", number=UPS, name="Boots")
    (parcel,) = entry.runtime_data.parcels.values()
    return entry, entry.runtime_data, parcel


async def test_kept_before_it_is_announced_then_deleted(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    fired = async_capture_events(hass, "parcel_butler_event")
    aioclient_mock.get(COLISSIMO, content=JPEG)
    entry, manager, parcel = await follow(hass, new_entry)
    await mails(hass, entry, inbox, colissimo(PIXEL, COLISSIMO))
    assert (fired[-1].data["type"], fired[-1].data["photo"]) == ("delivered", True)
    assert await manager.async_photo(parcel) == JPEG
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [COLISSIMO]  # and no pixel
    assert hass.states.get("image.parcel_butler_photo_of_the_last_delivery").state != "unknown"
    manager._forget(parcel)
    await manager._async_track_tick(dt_util.utcnow())
    assert await manager.photos.async_read(parcel.id) is None


async def test_a_parcel_already_delivered_gets_it_when_mails_are_read_again(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    aioclient_mock.get(COLISSIMO, content=JPEG)
    entry, manager, parcel = await follow(hass, new_entry)
    parcel.stage, parcel.delivered = "delivered", dt_util.utcnow().isoformat()
    mail = colissimo(COLISSIMO)
    manager._seen[open_mail(mail).message_id] = None
    await mails(hass, entry, inbox, mail)
    assert not parcel.photo
    next(iter(manager.mailboxes.values())).again = True
    await mails(hass, entry, inbox, mail)
    assert parcel.photo and await manager.async_photo(parcel) == JPEG
    # Once kept, it is not asked for again.
    next(iter(manager.mailboxes.values())).again = True
    await mails(hass, entry, inbox, mail)
    assert len(aioclient_mock.mock_calls) == 1


async def test_a_photo_in_the_mail_needs_no_request(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry, manager, parcel = await follow(hass, new_entry)
    text = f"Your package was delivered. Tracking number: {UPS}"
    await mails(hass, entry, inbox, photo_mail("UPS <mcinfo@ups.com>", "Your UPS Package was delivered", b"not a picture", text, "<deliveryPhoto>"))
    assert (parcel.stage, parcel.photo) == ("delivered", False)
    await mails(hass, entry, inbox, photo_mail("UPS <mcinfo@ups.com>", "Your UPS Package was delivered", JPEG, f"{text} Bye.", "<deliveryPhoto>"))
    assert await manager.async_photo(parcel) == JPEG
    assert not aioclient_mock.mock_calls


@pytest.mark.parametrize("answer", [{"status": 404}, {"exc": TimeoutError()}, {"content": b"<html>"}])
async def test_without_its_photo_a_parcel_is_still_delivered(hass, engine, inbox, new_entry, aioclient_mock, answer) -> None:
    aioclient_mock.get(COLISSIMO, **answer)
    entry, _, parcel = await follow(hass, new_entry)
    await mails(hass, entry, inbox, colissimo(COLISSIMO))
    assert (parcel.stage, parcel.photo) == ("delivered", False)


async def test_nothing_is_asked_for_a_parcel_that_is_not_listed(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry, manager, parcel = await follow(hass, new_entry)
    manager._forget(parcel)
    manager._ignored[UPS] = None
    await mails(hass, entry, inbox, colissimo(COLISSIMO), colissimo(COLISSIMO, number="AMBIGUOUS1"))
    assert not manager.parcels and not aioclient_mock.mock_calls


async def test_two_parcels_in_a_mail_get_no_photo(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    entry, _, parcel = await follow(hass, new_entry)
    html = '<script type="application/ld+json">[{"trackingNumber": "%s"}, {"trackingNumber": "AMBIGUOUS1"}]</script>' % UPS
    await mails(hass, entry, inbox, raw(
        "Colissimo <noreply@notif-colissimo-laposte.info>", "Votre colis a bien été livré !", html=html + "<p>Bonjour</p>" + pictures(COLISSIMO),
    ))
    assert (parcel.stage, parcel.photo) == ("delivered", False)
    assert not aioclient_mock.mock_calls


async def test_an_order_without_a_number_and_the_gift_mode(hass, engine, inbox, new_entry, aioclient_mock) -> None:
    aioclient_mock.get(AMAZON, content=JPEG)
    entry = await new_entry(MAILBOX, gift_mode=True, gift_hide_shop=True)
    sender, text = "Amazon <order-update@amazon.com>", f"<p>Order {ORDER}</p>"
    await mails(hass, entry, inbox, raw(sender, "Shipped: 1 item", html=text + "<p>Your package has shipped</p>", when=dt_util.utcnow() - timedelta(hours=9)))
    await mails(hass, entry, inbox, raw(sender, "Delivered: 1 item", html=text + pictures(AMAZON)))
    (parcel,) = entry.runtime_data.parcels.values()
    assert parcel.photo
    (shown,) = await parcels(hass)
    assert shown["photo"] is False
    assert await entry.runtime_data.async_photo(parcel) is None


@pytest.mark.parametrize("listed", [False, True])
async def test_two_parcels_that_are_the_same_keep_the_photo(hass, engine, new_entry, listed) -> None:
    _, manager, parcel = await follow(hass, new_entry)
    other = Parcel(shop="Shop", photo=True)
    manager.parcels[other.id] = other
    if listed:
        await manager.photos.async_tidy([other.id])
    await manager.photos.async_save(other.id, JPEG)
    manager._combine(parcel, other, dt_util.utcnow())
    await manager._async_track_tick(dt_util.utcnow())
    await hass.async_block_till_done()
    assert await manager.async_photo(parcel) == JPEG
    await manager.photos.async_move("nothing", "there")  # must not raise
