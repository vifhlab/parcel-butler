"""The hours of a delivery, in the mails: read, then combined with those of the carrier's site."""

from datetime import UTC, date, datetime, time, timedelta

import pytest

from custom_components.parcel_butler.mail.parse import hours_in, open_mail, read_mail
from custom_components.parcel_butler.parcels import Parcel

from .samples import raw

DAY = date(2026, 12, 31)
FIVE = (time(12, 5), time(14, 5))


@pytest.mark.parametrize(("text", "hours"), [
    ("Votre colis sera livré ce jour.\nIl sera livré\naujourd'hui\nentre 12:05 et 14:05", FIVE),
    ("Livraison prévue le 31/12 entre 12h05 et 14h05", FIVE),
    ("Votre colis sera livré le 31 déc. 2026 de 12h à 14h", (time(12), time(14))),
    ("Your parcel is arriving today between 2:15pm and 3:15pm", (time(14, 15), time(15, 15))),
    ("Expected delivery: today, 2 - 4 PM", (time(14), time(16))),
    ("Arriving today 10 - 2 pm", (time(10), time(14))),
    ("Arriving today 12 am - 1 am", (time(0), time(1))),
    ("Zustellung heute zwischen 12:05 und 14:05 Uhr", FIVE),
    ("Lieferung am 31. Dezember von 12 bis 14 Uhr", (time(12), time(14))),
    ("Entrega prevista hoy entre las 12:05 y las 14:05", FIVE),
    ("Consegna prevista oggi tra le 12:05 e le 14:05", FIVE),
    ("Je pakket wordt vandaag tussen 12:05 en 14:05 uur bezorgd", FIVE),
    ("Entrega prevista hoje entre as 12:05 e as 14:05", FIVE),
    ("Data dostawy: dzisiaj między 12:05 a 14:05", FIVE),
    ("Leveransdatum i dag mellan kl. 12.05 och 14.05", FIVE),
    ("Forventet levering i dag kl. 12 - 14", (time(12), time(14))),
    # Not the hours of this delivery, or not hours.
    ("Livraison prévue le 31/12. Nos conseillers répondent de 9h à 18h", None),
    ("Livraison prévue aujourd'hui\nPoint relais ouvert de 9h à 18h", None),
    ("Expected delivery between 31 December and 2 January", None),
    ("Lieferung am 31.12 - 02.01", None),
    ("Livraison prévue aujourd'hui avant 14h", None),
    ("Arriving today: 2-4 items", None),
    ("Arriving today 14 pm - 15 pm", None),
    ("Livraison prévue aujourd'hui de 25h à 26h", None),
    ("Livraison prévue aujourd'hui de 14:05 à 12:05", None),
    ("Livraison prévue demain entre 12:05 et 14:05", None),
])
def test_hours(text, hours) -> None:
    assert hours_in(text, DAY, DAY, "FR") == hours


def test_the_mail_of_a_carrier() -> None:
    html = "<p>N° du colis 6A12345678901</p><p>Votre colis Amazon sera livré ce jour.</p><p>Il sera livré</p><p>aujourd'hui</p><p>entre 12:05 et 14:05</p>"
    mail = open_mail(raw("La Poste <noreply@notif-colissimo-laposte.info>", "Votre colis arrive !", "", html, when=datetime(2026, 12, 31, 7, tzinfo=UTC)))
    reading = read_mail(mail, "FR")
    assert (reading.expected, reading.hours) == (DAY, FIVE)


def at(hour, minute=0):
    return datetime(2026, 12, 31, hour, minute, tzinfo=UTC)


def iso(hour, minute=0):
    return at(hour, minute).isoformat()


SITE = (iso(9, 30), iso(13, 30))
MAIL = (iso(11, 5), iso(13, 5))


def window(parcel):
    return parcel.expected_from, parcel.expected_until


def followed(said, start=SITE[0], end=SITE[1]) -> Parcel:
    parcel = Parcel()
    parcel.expect(end, said, True, start, end)
    return parcel


def test_the_mail_is_more_precise_than_the_site() -> None:
    parcel = followed(at(6))
    parcel.hear("2026-12-31", at(7), MAIL, True, True)
    assert window(parcel) == MAIL and parcel.expected == MAIL[1]
    # The site says the same again, then a wider window: nothing better.
    parcel.expect(SITE[1], at(8), True, *SITE)
    parcel.expect(iso(17), at(9), True, iso(8), iso(17))
    assert window(parcel) == MAIL and parcel.expected_sure
    # A mail without hours changes nothing. Then the site has news.
    parcel.hear("2026-12-31", at(9), None, True, True)
    assert window(parcel) == MAIL
    parcel.expect(iso(16), at(10), True, iso(15), iso(16))
    assert (window(parcel), parcel.hours_said) == ((iso(15), iso(16)), "")
    # The same mail, read again: the site changed since.
    parcel.hear("2026-12-31", at(7), MAIL, True, True)
    assert window(parcel) == (iso(15), iso(16))


def test_a_mail_read_again_still_narrows_the_window() -> None:
    parcel = followed(at(8), SITE[0][:16], SITE[1][:16])
    parcel.hear("2026-12-31", at(7), MAIL, True, True)
    assert window(parcel) == MAIL


def test_a_shop_only_fills_what_the_carrier_does_not_say() -> None:
    parcel = followed(at(6))
    parcel.hear("2026-12-31", at(7), MAIL, True, False)
    assert window(parcel) == SITE
    parcel = followed(at(6), "", "2026-12-31")
    parcel.hear("2026-12-31", at(7), MAIL, True, False)
    parcel.expect("2026-12-31", at(8), True, "", "2026-12-31")
    assert window(parcel) == MAIL and parcel.expected == "2026-12-31"


def test_another_day_and_older_mails() -> None:
    parcel = followed(at(6))
    parcel.hear("2027-01-02", at(7), ("2027-01-02T09:00:00+00:00", "2027-01-02T10:00:00+00:00"), False, True)
    assert window(parcel) == SITE
    parcel = Parcel()
    parcel.hear("2026-12-31", at(7), MAIL, False, True)
    assert window(parcel) == MAIL
    parcel.hear("2026-12-31", at(6), SITE, True, True)
    assert window(parcel) == MAIL, "an older mail"
    parcel.hear("2027-01-02", at(8), None, False, False)
    assert (parcel.expected, window(parcel), parcel.hours_said) == ("2027-01-02", (None, None), "")


async def test_shown_with_the_time_zone_of_the_user(hass, engine, inbox, new_entry) -> None:
    from custom_components.parcel_butler.mail.imap import Scan

    from .conftest import MAILBOX

    await hass.config.async_set_time_zone("Europe/Paris")
    html = "<p>N° du colis 6A12345678901</p><p>Votre colis Amazon a été expédié. Il sera livré demain entre 12:05 et 14:05</p>"
    mail = open_mail(raw("La Poste <noreply@notif-colissimo-laposte.info>", "Votre colis arrive !", "", html))
    inbox.return_value = {"INBOX": Scan([mail], {"validity": 1, "uid": 1})}
    entry = await new_entry(MAILBOX)
    (parcel,) = entry.runtime_data.parcels.values()
    day = (mail.when.date() + timedelta(1)).isoformat()
    assert (parcel.expected[:10], parcel.expected_from[:16], parcel.expected_until[:16]) == (day, f"{day}T12:05", f"{day}T14:05")
    assert parcel.expected_from.endswith(("+01:00", "+02:00"))
