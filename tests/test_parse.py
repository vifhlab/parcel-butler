from datetime import UTC, date, datetime

import pytest

from custom_components.parcel_butler.mail.parse import open_mail, read_mail

from .samples import BAD, CANCELLED, COLLECTED, GOOD, NOT_COLLECTED, NOT_ORDERED, ORDERED, raw


@pytest.mark.parametrize("case", GOOD, ids=[c[0] for c in GOOD])
def test_good(case):
    _, sender, subject, text, html, stage, number, shop = case
    reading = read_mail(open_mail(raw(sender, subject, text, html)))
    assert reading and reading.stage == stage
    if shop:
        assert reading.shop == shop
    if number:
        assert any(number in c.text for c in reading.candidates)


@pytest.mark.parametrize("case", ORDERED, ids=[c[0] for c in ORDERED])
def test_orders_that_have_not_shipped(case):
    reading = read_mail(open_mail(raw(*case[1:4])))
    assert (reading.stage, reading.order or reading.article, reading.candidates) == ("ordered", case[4], [])


@pytest.mark.parametrize("case", CANCELLED, ids=[c[0] for c in CANCELLED])
def test_cancelled_orders(case):
    reading = read_mail(open_mail(raw(*case[1:])))
    assert (reading.stage, reading.order) == ("cancelled", "2212345678")


def test_a_confirmation_that_says_how_to_cancel():
    text = "Votre commande n° 2212345678 est confirmée. Votre commande peut être annulée avant sa livraison."
    assert read_mail(open_mail(raw("Shop <x@shop.example>", "Merci pour votre commande", text))).stage == "ordered"


@pytest.mark.parametrize("case", COLLECTED, ids=[c[0] for c in COLLECTED])
def test_groceries_to_collect_are_not_parcels(case):
    assert read_mail(open_mail(raw(*case[1:]))) is None


def test_a_new_day_for_groceries_to_collect_is_not_read():
    text = "Commande n° 370000000. Auchan Drive Exemple. Nouveau créneau de retrait : livraison prévue le 31/12/2026 à 10h."
    assert read_mail(open_mail(raw("Auchan <info@auchan.example>", "Votre commande Drive a été modifiée", text))) is None


@pytest.mark.parametrize("case", NOT_COLLECTED, ids=[c[0] for c in NOT_COLLECTED])
def test_parcels_of_the_shops_with_groceries(case):
    assert read_mail(open_mail(raw(*case[1:4]))).stage == case[4]


@pytest.mark.parametrize("case", NOT_ORDERED, ids=[c[0] for c in NOT_ORDERED])
def test_orders_without_a_parcel(case):
    assert read_mail(open_mail(raw(*case[1:]))) is None


@pytest.mark.parametrize("case", BAD, ids=[c[0] for c in BAD])
def test_bad(case):
    assert read_mail(open_mail(raw(*case[1:]))) is None


@pytest.mark.parametrize("name", ["ebay de handed over", "ebay de delivered", "ebay delivered", "ebay update"])
def test_the_number_of_an_article_is_not_that_of_a_parcel(name):
    case = next(c for c in GOOD if c[0] == name)
    assert not any("123456789012" in c.text for c in read_mail(open_mail(raw(*case[1:5]))).candidates)


@pytest.mark.parametrize(("ids", "order"), [(["8012345678901234"] * 2, "8012345678901234"), (["8012345678901234", "8012345678901235"], "")])
def test_the_order_in_the_links_to_the_tracking(ids, order):
    """A parcel that holds several orders is not tied to one of them."""
    links = "".join(f'<a href="https://www.aliexpress.com/p/tracking/index.html?tradeOrderId={i}">Track</a>' for i in ids)
    reading = read_mail(open_mail(raw("AliExpress <a@notice.aliexpress.com>", "Package LP00123456789012: customs clearance started", "", links)))
    assert reading.order == order


def test_amazon_order_and_date():
    from datetime import timedelta

    from .samples import NOW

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


@pytest.mark.parametrize(("text", "orders"), [
    ("Commande n. : 2212345678 Passée le : 25/12/2026", ["2212345678"]),
    ("votre commande n°. 2212345678 et", ["2212345678"]),
    ("Votre commande Auchan n°371234567 a bien été payée", ["371234567"]),
    ("Votre commande zooplus471234567", ["471234567"]),
    ("Votre commande du 16/12/2026\nDate de commande :\n16/12/2026", []),
    ("Order date: 2026-12-16, order 2026/12/16", []),
    ("merci pour votre commande A6BCDEFGHJ du vendredi", ["A6BCDEFGHJ"]),
    ("Nº de commande : 21412345Date de commande : 05/12/2026Adresse", ["21412345"]),
    ("Your order with the reference 921234 has been shipped", ["921234"]),
    ("Détails de la commande\nCommande : 921234 passée le", ["921234"]),
    ("Numéro de commande\n40598f23-1234-4e72-b614-8c947ad81c11\nSuivre", ["40598F23-1234-4E72-B614-8C947AD81C11"]),
    ("Numéro de commande FR612345T46V Statut", ["FR612345T46V"]),
    ("Une commande #A101234 est en transit", ["A101234"]),
    ("Ihre Bestellung Nr. 123456789", ["123456789"]),
    ("N° de commande\n407-1234567-1234567", ["407-1234567-1234567"]),
    # Not order numbers: a parcel, a carrier's number, plain words.
    ("Votre commande Colis n° 6A12345678901", []),
    ("Votre commande DPD n° 12345678901234", []),
    ("Votre commande est partie, colis n° 6A12345678901", []),
    ("VOTRE COMMANDE EXPEDIEE", []),
])
def test_order_numbers(text, orders):
    from custom_components.parcel_butler.mail.parse import _orders

    assert _orders(text, "zooplus") == orders


LINK = "https://shop.example"


@pytest.mark.parametrize(("sender", "html", "url"), [
    ("shop.example", f'<a href="{LINK}/orders/abc/authenticate?key=x">Afficher votre commande</a>', f"{LINK}/orders/abc/authenticate?key=x"),
    ("shop.example", f'<a href="{LINK}/my/2212345678">2212345678</a>', f"{LINK}/my/2212345678"),
    ("shop.example", f'<a href="{LINK}/my-orders/2212345678?utm=x"><img></a>', f"{LINK}/my-orders/2212345678?utm=x"),
    ("shop.example", '<a href="https://click.example/r?U=https%3A%2F%2Fshop.example%2Forder%2F2212345678">Ici</a>',
     "https://click.example/r?U=https%3A%2F%2Fshop.example%2Forder%2F2212345678"),
    ("amazon.co.uk", "Order 171-1234567-1234567", "https://www.amazon.co.uk/your-orders/order-details?orderID=171-1234567-1234567"),
    # Something else than the order.
    ("shop.example", f'<a href="{LINK}/order/invoice/2212345678">ici</a>', ""),
    ("shop.example", f'<a href="{LINK}/orders">Vos commandes</a>', ""),
    ("shop.example", f'<a href="{LINK}/track">Suivre ma commande</a>', ""),
    ("shop.example", f'<a href="{LINK}/returns?order=2212345678">Retourner ma commande</a>', ""),
    ("shop.example", '<a href="https://api.qrserver.example/create-qr-code/?data=2212345678"></a>', ""),
    ("shop.example", '<a href="http://shop.example/order/2212345678">Voir ma commande</a>', ""),
    ("ups.com", f'<a href="{LINK}/orders/2212345678">Voir ma commande</a>', ""),
])
def test_link_to_the_order(sender, html, url):
    number = "" if "171-" in html else "Commande n° 2212345678 "
    mail = raw(f"Shop <info@{sender}>", "Votre colis a été expédié", "", f"<p>{number}</p>{html}<p>Merci de votre confiance, à bientôt</p>")
    assert read_mail(open_mail(mail)).order_url == url


def test_a_customer_number_is_not_a_parcel():
    text = "Votre commande 471234567 est en route.\nCustomer Number:\n51234567\nNuméro de colis:\n00ABC2D3"
    reading = read_mail(open_mail(raw("Zooplus <service@mail.zooplus.fr>", "Votre colis est en route", text)))
    assert (reading.order, [c.text for c in reading.candidates]) == ("471234567", ["00ABC2D3"])


def test_a_shop_that_writes_through_its_carrier():
    case = next(c for c in GOOD if c[0] == "shop through its carrier")
    reading = read_mail(open_mail(raw(*case[1:5], when=datetime(2026, 12, 18, 12, tzinfo=UTC))))
    assert (reading.carrier, reading.order, reading.expected) == ("chronopost", "21412345", date(2026, 12, 21))


@pytest.mark.parametrize(("text", "number"), [
    ("Tracking number: 1Z999AA10123456784. Estimated delivery: January 4", "1Z999AA10123456784"),
    ("Numéro de suivi : 6A 12345 67890 1\nMerci", "6A12345678901"),
    ("N° de colis : 1234 5678 9012 34. Livraison demain", "12345678901234"),
])
def test_label(text, number):
    from custom_components.parcel_butler.mail.parse import _labelled

    assert _labelled(text)[0] == number


@pytest.mark.parametrize(("sender", "subject", "text", "title"), [
    ("Vinted <no-reply@vinted.fr>", "Commande mise à jour pour Robe pour fille", "Ta commande est en cours d'acheminement !",
     "Robe pour fille"),
    ("Vinted <no-reply@vinted.co.uk>", "Order update for Blue dress", "Your order is on its way", "Blue dress"),
    ("Vinted <no-reply@vinted.de>", "Bestellupdate für Blaues Kleid", "Dein Paket ist unterwegs", "Blaues Kleid"),
    ("Vinted Go <no-reply@vinted.com>", "Your parcel arrives today! #1795000000000067",
     "Your parcel arrives today!\nTracking number: 1795000000000067\nOrder details\nBlue dress\n£3.00", "Blue dress"),
    ("Etsy <transaction@etsy.com>", "Shipping update for Blue dress", "Your order has shipped", ""),
])
def test_the_article_of_vinted(sender, subject, text, title) -> None:
    assert read_mail(open_mail(raw(sender, subject, text))).article == title


@pytest.mark.parametrize(("text", "stage"), [
    ("Ta commande a été annulée. Tu vas recevoir un remboursement.", "cancelled"),
    ("Le vendeur n'a pas expédié ta commande.", None),
])
def test_vinted_purchases_that_never_come(text, stage) -> None:
    reading = read_mail(open_mail(raw("Vinted <no-reply@vinted.fr>", "Commande mise à jour pour Robe", text)))
    assert (reading and reading.stage) == stage


def test_the_words_of_the_seller_do_not_count() -> None:
    """A title can say anything."""
    text = "Ta commande est en cours d'acheminement ! Livraison estimée au 2 janvier pour {0}."
    for title in ("DVD Retour vers le futur", "Pull livré demain", "Sac DHL"):
        mail = open_mail(raw("Vinted <no-reply@vinted.fr>", f"Commande mise à jour pour {title}", text.format(title)))
        reading = read_mail(mail, "FR")
        assert (reading.stage, reading.carrier, reading.article) == ("shipped", None, title)
