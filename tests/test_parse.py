from datetime import UTC, date, datetime

import pytest

from custom_components.parcel_butler.mail.parse import open_mail, read_mail

from .samples import BAD, GOOD, raw


@pytest.mark.parametrize("case", GOOD, ids=[c[0] for c in GOOD])
def test_good(case):
    _, sender, subject, text, html, stage, number, shop = case
    reading = read_mail(open_mail(raw(sender, subject, text, html)))
    assert reading and reading.stage == stage
    if shop:
        assert reading.shop == shop
    if number:
        assert any(number in c.text for c in reading.candidates)


@pytest.mark.parametrize("case", BAD, ids=[c[0] for c in BAD])
def test_bad(case):
    assert read_mail(open_mail(raw(*case[1:]))) is None


def test_amazon_order_and_date():
    from .samples import NOW
    from datetime import timedelta

    reading = read_mail(open_mail(raw(*GOOD[0][1:5])))
    assert reading.order == "171-1234567-1234567"
    assert reading.expected == NOW.date() + timedelta(days=1)
    assert reading.track_url.startswith("https://www.amazon.fr/")


def test_a_weekday_and_no_carrier_from_the_return_conditions():
    case = next(c for c in GOOD if c[0] == "amazon weekday")
    reading = read_mail(open_mail(raw(*case[1:5], when=datetime(2026, 1, 7, 12, tzinfo=UTC))))
    assert (reading.expected, reading.carrier) == (date(2026, 1, 10), None)


def test_the_shop_named_by_the_carrier():
    case = next(c for c in GOOD if c[0] == "colissimo today")
    reading = read_mail(open_mail(raw(*case[1:5], when=datetime(2026, 1, 7, 12, tzinfo=UTC))))
    assert (reading.carrier, reading.shop, reading.expected) == ("la-poste", "Amazon", date(2026, 1, 7))


@pytest.mark.parametrize(("text", "number"), [
    ("Tracking number: 1Z999AA10123456784. Estimated delivery: January 4", "1Z999AA10123456784"),
    ("Numéro de suivi : 6A 12345 67890 1\nMerci", "6A12345678901"),
    ("N° de colis : 1234 5678 9012 34. Livraison demain", "12345678901234"),
])
def test_label(text, number):
    from custom_components.parcel_butler.mail.parse import _labelled

    assert _labelled(text)[0] == number
