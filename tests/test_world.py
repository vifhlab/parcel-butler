"""Mails, days, carriers and mail providers of other countries than France."""

from datetime import UTC, date, datetime

import pytest

from custom_components.parcel_butler.mail.parse import carrier_named, expected_in, open_mail, read_mail, worth_opening
from custom_components.parcel_butler.mail.providers import PROVIDERS, listed_for
from custom_components.parcel_butler.mail.senders import CARRIERS, FAMILIES, NAMES, carrier_of, in_country

from .samples import raw

SENT = date(2026, 12, 28)  # a Monday
S, O, R, D = "shipped", "out_for_delivery", "ready_for_pickup", "delivered"


def read(sender, subject, text, country=""):
    mail = raw(f"Shop <info@{sender}>", subject, text, when=datetime(2026, 12, 28, 12, tzinfo=UTC))
    return read_mail(open_mail(mail), country)


@pytest.mark.parametrize(("subject", "text", "stage"), [
    # German
    ("Versandt: „USB-Kabel“", "Ihr Paket wurde versandt. Zustellung: Mittwoch", S),
    ("Deine Bestellung ist auf dem Weg", "Wir haben deine Bestellung heute verschickt.", S),
    ("Ihr Paket kommt heute", "Ihre Sendung ist in Zustellung.", O),
    ("Dein Paket liegt zur Abholung bereit", "Es liegt in der Filiale Hauptstraße für dich bereit.", R),
    ("Ihr Paket kann jetzt abgeholt werden", "Paketshop Kiosk", R),
    ("Zugestellt: „USB-Kabel“", "Ihr Paket wurde zugestellt.", D),
    ("Ihre Sendung wurde Ihnen heute zugestellt", "Vielen Dank", D),
    ("Ihr Paket wurde beim Nachbarn abgegeben", "Schmidt", D),
    # Spanish
    ("Enviado: \"Cable USB-C\"", "Tu paquete está en camino. Llega mañana", S),
    ("Tu pedido se ha enviado", "Se ha enviado tu pedido.", S),
    ("Tu paquete ha salido a reparto", "Llega hoy", O),
    ("Tu pedido está listo para recoger", "Tienda Centro", R),
    ("Entregado: \"Cable USB-C\"", "Tu paquete se ha entregado", D),
    ("Tu pedido ha sido entregado al transportista", "Pronto tendrás más noticias", None),
    # Italian
    ("Spedito: \"Cavo USB-C\"", "Il tuo pacco è in viaggio", S),
    ("Il tuo ordine è partito", "Il corriere ha preso in consegna il pacco: è stato preso in consegna oggi.", S),
    ("Il tuo pacco è in consegna", "Arriva oggi", O),
    ("Il tuo pacco è pronto per il ritiro", "Punto di ritiro Bar Centrale", R),
    ("Consegnato: \"Cavo USB-C\"", "Il tuo pacco è stato consegnato", D),
    # Dutch
    ("Je bestelling is verzonden", "Je pakket is onderweg", S),
    ("Je pakket wordt vandaag bezorgd", "De bezorger is onderweg", O),
    ("Je pakket ligt voor je klaar", "Bij het PostNL-punt", R),
    ("Je pakket is bezorgd", "Bedankt", D),
    # Portuguese, Polish, Swedish, Danish, Norwegian
    ("A sua encomenda foi enviada", "A caminho", S),
    ("O seu pedido saiu para entrega", "Chega hoje", O),
    ("O seu pedido foi entregue", "Obrigado", D),
    ("Twoje zamówienie zostało wysłane", "Paczka jest w drodze", S),
    ("Twoja paczka jest gotowa do odbioru", "Paczkomat", R),
    ("Twoja przesyłka została doręczona", "Dziękujemy", D),
    ("Ditt paket är på väg", "Hej", S),
    ("Ditt paket har levererats till ombud", "Det finns att hämta i butiken", R),
    ("Din pakke er leveret", "Hej", D),
    ("Pakken din er klar til henting", "Hei", R),
    # Not there yet, or not about a parcel for us.
    ("Bestellbestätigung", "Vielen Dank für Ihre Bestellung. Sobald sie versandt wurde, erhalten Sie eine E-Mail.", None),
    ("Pedido: \"Cable USB-C\"", "Gracias por tu pedido. Enviado\nEn reparto\nEntregado", None),
    ("Conferma dell'ordine", "Ti scriveremo quando il pacco sarà spedito.", None),
    ("Versandkostenfrei nur heute", "Ihr Paket wurde versandt", None),
    ("Il tuo rimborso", "Il pacco è stato consegnato", None),
    ("Zwrot przyjęty", "Paczka została dostarczona", None),
])
def test_stages(subject, text, stage):
    reading = read("shop.example", subject, text)
    assert (reading and reading.stage) == stage


@pytest.mark.parametrize(("text", "day"), [
    ("Zustellung: Mittwoch, 30. Dezember", 30), ("Voraussichtliche Lieferung 30.12.2026", 30),
    ("Ihr Paket wird voraussichtlich am 30.12. zugestellt", 30), ("Lieferung morgen", 29),
    ("Ihre Sendung kommt übermorgen", 30), ("Lieferung am Donnerstag", 31),
    ("Entrega prevista: 30 de diciembre de 2026", 30), ("Llega mañana", 29), ("Llega el miércoles", 30),
    ("Llegará el miércoles por la mañana", 30), ("Será entregado el 30/12", 30),
    ("Consegna prevista: mercoledì 30 dicembre", 30), ("Arriva domani", 29), ("Data di consegna: 30/12/2026", 30),
    ("Verwachte bezorging: woensdag 30 december", 30), ("Je pakket wordt morgen bezorgd", 29), ("Bezorgdatum 30-12-2026", 30),
    ("Previsão de entrega: 30 de dezembro", 30), ("Chega amanhã", 29),
    ("Przewidywana dostawa: 30 grudnia", 30), ("Beräknad leverans: onsdag 30 december", 30),
    ("Forventet levering: 30. desember", 30), ("Forventet levering i morgen", 29),
    ("Estimated delivery: 30th December", 30), ("Estimated delivery: December 30, 2026", 30),
    ("Expected delivery 2026-12-30", 30), ("Livraison prévue après-demain", 30), ("Livraison prévue le 30/12", 30),
    ("Livraison prévue : 30 décembre. Commande passée aujourd'hui", 30),
])
def test_expected_day(text, day):
    assert expected_in(text, SENT) == date(2026, 12, day)


@pytest.mark.parametrize(("text", "sender", "reader", "day"), [
    # 01/02: in English, the country decides.
    ("Estimated delivery: 01/02/2027", "shop.us", "US", date(2027, 1, 2)),
    ("Estimated delivery: 1/2/2027", "shop.com", "US", date(2027, 1, 2)),
    ("Estimated delivery: 01/02/2027", "shop.co.uk", "US", date(2027, 2, 1)),
    ("Estimated delivery: 01/02/2027", "shop.com", "GB", None),
    ("Estimated delivery: 01/02/2027", "shop.ca", "CA", None),
    ("Estimated delivery: 01/02/2027", "shop.com", "", None),
    # Only one reading makes sense: a delivery is not months away.
    ("Estimated delivery: 01/05/2027", "shop.com", "GB", date(2027, 1, 5)),
    ("Estimated delivery: 12/30", "shop.com", "", date(2026, 12, 30)),
    ("Estimated delivery: 30/12", "shop.com", "", date(2026, 12, 30)),
    # The other languages put the day first.
    ("Livraison prévue le 01/02/2027", "shop.com", "FR", date(2027, 2, 1)),
    ("Entrega estimada: 01/02/2027", "shop.com", "ES", date(2027, 2, 1)),
    ("Entrega estimada: 01/02/2027", "shop.com", "US", None),
])
def test_day_or_month_first(text, sender, reader, day):
    assert read(sender, "Your order has shipped", text, reader).expected == day


@pytest.mark.parametrize(("sender", "text", "country", "carrier", "shown"), [
    ("shop.com", "Carrier: DPD", "DE", "dpd-de", ""),
    ("shop.de", "Versand mit GLS", "DE", "gls-de", ""),
    ("shop.it", "Corriere: GLS", "", "gls-it", ""),
    ("shop.fr", "Transporteur : DPD", "FR", "dpd-fr", ""),
    ("shop.com", "Carrier: DPD", "", None, "DPD"),
    ("shop.com", "Carrier: DPD", "JP", None, "DPD"),
    ("shop.de", "Versand mit DPD", "FR", None, "DPD"),  # sent from another country: either company
    ("shop.com", "Carrier: Hermes", "GB", "evri-uk", ""),
    ("shop.com", "Enviado por Correos", "MX", "correos-de-mexico", ""),
    ("shop.com", "Carrier: DHL Express", "US", "dhl-express", ""),
    ("shop.com", "La Poste, Colissimo", "FR", "la-poste", ""),
    ("shop.ch", "La Poste", "CH", "swiss-post", ""),
    ("shop.com", "DPD or UPS", "DE", None, ""),
    ("dpd.nl", "Your parcel", "FR", "dpd-nl", ""),
    ("dpd.com", "Your parcel", "PL", "dpd-pl", ""),
    ("gls-group.eu", "Your parcel", "", None, "GLS"),
])
def test_the_carrier_depends_on_the_country(sender, text, country, carrier, shown):
    reading = read(sender, "Your order has shipped", text, country)
    assert (reading.carrier, reading.carrier_text) == (carrier, shown)
    if shown:
        assert "dpd-de" in reading.family or "gls-de" in reading.family


def test_carrier_names():
    assert carrier_named("DPD", "NL") == ("dpd-nl", True)
    assert carrier_named("DPD") == (None, True)
    assert carrier_named("Unheard of") == (None, False)
    for carrier in {*CARRIERS, *NAMES.values()}:
        assert not carrier.endswith("*") or carrier in FAMILIES
    assert carrier_of("x@notifications.royalmail.com") == "royal-mail"
    assert carrier_of("x@gls-italy.com") == "gls-it"
    assert carrier_of("x@laposte.net") is None  # a mailbox
    assert in_country("ups", "") == "ups"


@pytest.mark.parametrize(("text", "numbers"), [
    ("Sendungsnummer: 00340434161094042557", ["00340434161094042557"]),
    ("Número de guía: 12345678901", ["12345678901"]),
    ("Codice di tracciamento: 1UW0123456789", ["1UW0123456789"]),
    ("Nr przesyłki: 620012345678901234567890", ["620012345678901234567890"]),
    ("AWB: 12345678901", ["12345678901"]),
    # Phone numbers.
    ("Questions? Call 18005551234", []), ("Tel. 030 12345678", []), ("Hotline: 0800 1234567", []), ("+44 2071234567", []),
])
def test_numbers(text, numbers):
    reading = read("shop.example", "Your order has shipped", text)
    assert [c.text for c in reading.candidates] == numbers


@pytest.mark.parametrize(("text", "order"), [
    ("Bestell-Nr. 123456789", "123456789"), ("Auftragsnummer: 123456789", "123456789"),
    ("Número de pedido: 123456789", "123456789"), ("Tu orden #123456789", "123456789"),
    ("Numero ordine 123456789", "123456789"), ("Bestelnummer: 123456789", "123456789"),
    ("Numer zamówienia: 123456789", "123456789"),
])
def test_order_numbers(text, order):
    assert read("shop.example", "Your order has shipped", text).order == order


def test_worth_opening():
    for subject in ("Ihre Lieferung", "Je pakket", "Twoje zamówienie", "Din pakke", "Sua encomenda"):
        assert worth_opening(open_mail(raw("Shop <a@shop.example>", subject, "x"))), subject


def test_providers_of_the_country_first():
    assert set(listed_for("BR")) == set(PROVIDERS)
    for country, first in (("DE", "gmx_net"), ("FR", "bouygues"), ("PL", "o2_pl"), ("JP", "aol"), (None, "aol")):
        order = listed_for(country)
        assert (order[:5], order[-1]) == (["gmail", "outlook", "icloud", "yahoo", first], "custom")
    for key, provider in PROVIDERS.items():
        assert key == "custom" or "." in provider.server
