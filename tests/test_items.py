"""What was ordered, in the mails of any shop. All written by hand: the articles and numbers are made up."""

import pytest

from custom_components.parcel_butler.mail.imap import Scan
from custom_components.parcel_butler.mail.items import MAX_LENGTH, items_in, join, shorten, trim
from custom_components.parcel_butler.mail.parse import open_mail, read_mail
from custom_components.parcel_butler.parcels import Parcel, whole
from custom_components.parcel_butler.shops.amazon import parse_orders

from .conftest import MAILBOX
from .samples import GOOD, UPS, raw
from .test_all_sources import mails, parcels
from .test_integration import act
from .test_shops import BASE, ORDER, orders_page

SHIPPED = "Your order 1234567890 has shipped."


def contents(sender: str, subject: str, text: str = "", html: str = "") -> str:
    reading = read_mail(open_mail(raw(sender, subject, text, html)))
    assert reading
    return reading.contents


@pytest.mark.parametrize(("lines", "expected"), [
    # Shopify, in any language
    ("Articles dans cet envoi\nVase bleu × 1\nNoir", "Vase bleu"),
    ("Items in this shipment\nA lamp × 2\nBlack\nA blue shade × 1", "A lamp, A blue shade"),
    ("Dans ce colis\nTapis vert A1/B2 x1\nLot de cintres x1\nVous aimerez peut-être aussi...\nChaise pliante x1",
     "Tapis vert A1/B2, Lot de cintres"),
    # The quantity before the article
    ("Pos. 1\n1x Exemple Z9 rouge, Parapluie\nN° d'article: 100000001", "Exemple Z9 rouge, Parapluie"),
    ("-\n2×\n-\nExample Garden Bench\n-\nBestellung ansehen", "Example Garden Bench"),
    # The quantity after a label
    ("Cerf-volant avec dévidoir\n1,00 €\nTaille: Sans taille Qté: 1", "Cerf-volant avec dévidoir"),
    ("Bougie parfumée : 20 cm, blanche Quantité : 4 Prix : 2.00 €", "Bougie parfumée : 20 cm, blanche"),
    ("Bougie parfumée : 20 cm, blanche\nQuantité : 4\nPrix : 2.00 €", "Bougie parfumée : 20 cm, blanche"),
    ("Musterdecke 2 m breit...\nVerkauf durch Beispielhandel e.K.\nZustand: Neu\nMenge: 1", "Musterdecke 2 m breit..."),
    ("Zapatillas de montaña\nTalla: 42\nCantidad: 1", "Zapatillas de montaña"),
    ("Scarpe da corsa\nTaglia: 42\nQuantità: 1", "Scarpe da corsa"),
    ("Blauwe lamp\nAantal: 1", "Blauwe lamp"),
    # In pieces, or with the price
    ("Marque Peinture murale mate 5 l informations sur le produit 1 pcs 5,00 €", "Marque Peinture murale mate 5 l"),
    ("Graines de tournesol pour jardin\nNuméro de l'article 111111.1\n3x 10,00 EUR 30,00 EUR", "Graines de tournesol pour jardin"),
    # How much of it, or what it is again, between its name and its number
    ("Produit\nMontant TTC\nPlumeau de jeu pour chat\n1 plumeau de jeu\nNuméro de l'article 11111.1\n1 x 0,50 EUR\n0,50 EUR\n"
     "Croquettes Exemple Adult 1+ Poulet\n7 kg\nNuméro de l'article 222222.2\n1 x 50,00 EUR\n50,00 EUR\nValeur du colis TTC",
     "Plumeau de jeu pour chat, Croquettes Exemple Adult 1+ Poulet"),
    ("Beispiel Katzenfutter\n12 x 85 g Beutel\nArtikelnummer: 111111.1\n2 x 10,00 EUR", "Beispiel Katzenfutter"),
    ("Example cat food\n2.5kg\nQty: 1", "Example cat food"),
    ("Coussin pour chien\nL 60 x l 40 x H 10 cm\nQuantité : 1", "Coussin pour chien"),
    ("Pâtée pour chat\nLot de 3\nQuantité : 1", "Pâtée pour chat"),
    ("Pienso de ejemplo\n2 x 7 kg Cantidad: 1", "Pienso de ejemplo"),
    ("T-shirt bleu\nXL\nQty: 1", "T-shirt bleu"),
    ("Products\n7 Example Wonders\nQty: 1", "7 Example Wonders"),  # its own name
    # Nothing sure
    ("A lamp\nx1\n7 kg\nTotal\n7 kg\nQty: 1", "A lamp"),
    ("Livraison x1\nSous-total 2,00 €\nQuantité : 1", ""),
    ("Voir les détails\nQty: 1", ""),
    ("Menge: 1", ""),
    ("Thank you for your purchase. It is on its way to you now.\nx1", ""),
    ("Frequently bought together\nA keyboard x1", ""),
    ("Un poster 50 x 70 et un cadre", ""),
])
def test_the_quantity_tells_the_article(lines: str, expected: str) -> None:
    assert items_in(lines) == expected


def test_aliexpress_names_the_variant_below_the_title() -> None:
    text = "Order 1234567890123456 shipped\nExample lamp LED flat...\nVariant A\n€ 3,00x1\nOrder total\n3,00€"
    assert contents("AliExpress <transaction@notice.aliexpress.com>", "Order 1234567890123456: order shipped", text) == "Example lamp LED flat..."


@pytest.mark.parametrize(("subject", "text", "expected"), [
    ("Votre commande est livrée : Lampe bleue d'atelier...", "Lampe bleue d'atelier IP55\nPrix :\nEUR 3,00\nNuméro de l'objet :\n123456789012",
     "Lampe bleue d'atelier IP55"),
    ("📦 ORDER DELIVERED: Blue lamp for a wor...", "View order details\nItem number:\n123456789012", "Blue lamp for a wor..."),
    ("Your order has shipped", "Your order is on its way.\nBlue lamp\neBay Money Back Guarantee\nPrice:\nEUR 3.00\nItem number:\n123456789012", "Blue lamp"),
])
def test_ebay(subject: str, text: str, expected: str) -> None:
    assert contents("eBay <ebay@ebay.com>", subject, text) == expected


@pytest.mark.parametrize(("subject", "expected"), [
    ('Your Amazon.co.uk order of "Blue Party..." has been dispatched', "Blue Party..."),
    ('Ihre Amazon.de-Bestellung mit "Beispiel Kabel..." wurde versandt!', "Beispiel Kabel..."),
    ("Delivery update: Example Wireless...", "Example Wireless..."),
    ("Your Amazon.com order #111-1234567-1234567 has shipped", ""),
])
def test_amazon_names_it_in_other_ways(subject: str, expected: str) -> None:
    assert contents("Amazon <shipment-tracking@amazon.com>", subject, "Your package has shipped. Order 111-1234567-1234567") == expected


def test_schema_org() -> None:
    data = ('{"@type":"ParcelDelivery","trackingNumber":"1Z999AA10123456784",'
            '"itemShipped":[{"@type":"Product","name":"A lamp &amp; its shade"},{"name":"A bulb"}]}')
    html = f'<script type="application/ld+json">{data}</script><p>{SHIPPED}</p>'
    assert contents("A shop <hello@shop.example>", "Your order has shipped", html=html) == "A lamp & its shade, A bulb"


def test_a_carrier_does_not_know() -> None:
    text = "Votre colis XY123456789FR est en cours de livraison.\nColis standard x1\nQuantité : 1"
    assert contents("Chronopost <chronopost@notification.chronopost.fr>", "Votre colis sera livré aujourd'hui", text) == ""


def test_nothing_is_made_up_in_the_other_samples() -> None:
    for name, sender, subject, text, html, *_ in GOOD:
        reading = read_mail(open_mail(raw(sender, subject, text, html)))
        if reading and reading.shop not in ("Amazon", "eBay"):  # these are named in the subject
            assert not reading.contents, name


async def test_the_card_gets_it(hass, engine, inbox, new_entry) -> None:
    """From the mail that ships it, or from the one of its order."""
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, raw(
        "A shop <hello@shop.example>", "Thank you for your purchase!", "Order #2212345678\nShipping address: 1 Example Street\nA lamp × 1"))
    assert [(p["stage"], p["contents"]) for p in await parcels(hass)] == [("ordered", "A lamp")]
    await mails(hass, entry, inbox, raw(
        "A shop <hello@shop.example>", "Your order has shipped", f"Order #2212345678\nTracking number: {UPS}"))
    assert [(p["number"], p["contents"]) for p in await parcels(hass)] == [(UPS, "A lamp")]


SOCKS = [f"Funny knee-high socks, model {n} with a rather long name" for n in range(1, 6)]
SOCKS_MAIL = raw(
    "A shop <hello@shop.example>", "Your order has shipped",
    f"Order #2212345678\nTracking number: {UPS}\n" + "\n".join(f"{name} × 1" for name in SOCKS))


def test_a_long_list_is_whole() -> None:
    reading = read_mail(open_mail(SOCKS_MAIL))
    assert reading and reading.contents == ", ".join(SOCKS)


def test_too_many_articles() -> None:
    """The last ones are left out, never cut in the middle."""
    names = [f"Article, number {n}" for n in range(200)]
    text = join(names)
    assert MAX_LENGTH - 30 < len(text) <= MAX_LENGTH + 3 and text.endswith(", …")
    count = text.count("Article")
    assert text == ", ".join(names[:count]) + ", …"


@pytest.mark.parametrize(("text", "length", "expected"), [
    ("A blue lamp", 11, "A blue lamp"),
    ("A blue lamp", 10, "A blue…"),
    ("A blue lamp", 7, "A blue…"),
    ("A blue, tall lamp", 9, "A blue…"),
    ("Abcdefghijkl", 6, "Abcde…"),  # no space to cut at
])
def test_shorten(text: str, length: int, expected: str) -> None:
    assert shorten(text, length) == expected


def test_a_long_list_of_an_account() -> None:
    names = [f"{n}{'x' * 60}" for n in range(5)]
    ((_, ((_, listed),)),) = parse_orders(orders_page((ORDER, ["A"])).replace(
        '<div class="yohtmlc-product-title"><a>Lamp A</a></div>',
        "".join(f'<div class="yohtmlc-product-title"><a>{name}</a></div>' for name in names)), BASE)
    assert listed == ", ".join(names)


@pytest.mark.parametrize("size", range(20, 60))
def test_a_long_list_kept_before_gets_shorter(size: int) -> None:
    """At the start, as if it had just been read, and only once."""
    names = [f"Article {n} {'x' * size}" for n in range(20)]
    parcel = Parcel.load({"contents": ", ".join(names)})
    assert parcel.contents == join(names) and parcel.contents.endswith(", …")
    assert Parcel.load(parcel.dump()).contents == parcel.contents


def test_other_texts_kept_before() -> None:
    assert trim("A lamp, A bulb") == "A lamp, A bulb"
    assert trim("word " * 100).endswith("word…") and len(trim("word " * 100)) <= 250


def test_only_a_cut_text_is_replaced() -> None:
    long = ", ".join(SOCKS)
    assert whole("", "A lamp") == "A lamp"
    assert whole(long[:160], long) == long
    assert whole(long[:160], "Another article") == long[:160]
    assert whole("A lamp", "A lamp, A bulb") == "A lamp"  # a part of the order


async def test_a_list_cut_before_is_completed(hass, engine, inbox, new_entry) -> None:
    """Cut at 160 characters until 0.4.0-beta.6. The calendar keeps a short title."""
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, SOCKS_MAIL)
    parcel = entry.runtime_data.get(UPS)
    parcel.contents = ", ".join(SOCKS)[:160]
    (box,) = entry.runtime_data.mailboxes.values()
    await entry.runtime_data.async_reread(box)
    assert [p["contents"] for p in await parcels(hass)] == [", ".join(SOCKS)]
    await act(hass, "mark_delivered", parcel=UPS)
    (event,) = hass.data["calendar"].get_entity(hass.states.async_entity_ids("calendar")[0])._events()
    assert len(event.summary) <= 160 and event.summary.endswith("…") and ", ".join(SOCKS).startswith(event.summary[:-1])


ORDERED = raw("A shop <hello@shop.example>", "Thank you for your purchase!",
              "Order #2212345678\nShipping address: 1 Example Street\n" + "\n".join(f"{n} × 1" for n in [*SOCKS[:2], "Another article"]))


@pytest.mark.parametrize("kept", [True, False], ids=["order mail kept", "order mail in the trash"])
@pytest.mark.parametrize("ordered", [True, False], ids=["known since the order", "known since it left"])
async def test_an_article_missed_before_is_found(hass, engine, inbox, new_entry, ordered: bool, kept: bool) -> None:
    """When the mail that ships the parcel is read again, whichever mail announced the parcel first."""
    entry = await new_entry(MAILBOX)
    if ordered:
        await mails(hass, entry, inbox, ORDERED)
    two = raw("A shop <hello@shop.example>", "Your order has shipped",
              f"Order #2212345678\nTracking number: {UPS}\n{SOCKS[0]} × 1\n{SOCKS[1]} × 1")
    await mails(hass, entry, inbox, two)
    manager = entry.runtime_data
    parcel = manager.get(UPS)
    (box,) = manager.mailboxes.values()
    parcel.contents = "2 socks"
    inbox.return_value = {"INBOX": Scan([open_mail(m) for m in ([ORDERED, two] if kept else [two])], {"validity": 1, "uid": 3})}
    await manager.async_reread(box)
    assert parcel.contents == f"{SOCKS[0]}, {SOCKS[1]}"


async def test_the_account_of_the_shop_knows_better(hass, engine, inbox, new_entry) -> None:
    entry = await new_entry(MAILBOX)
    await mails(hass, entry, inbox, SOCKS_MAIL)
    manager = entry.runtime_data
    parcel = manager.get(UPS)
    parcel.contents, parcel.account = "3 socks", "an account"
    (box,) = manager.mailboxes.values()
    await manager.async_reread(box)
    assert parcel.contents == "3 socks"
