"""Who sends the mail: a carrier, a known shop, or someone else.

Carrier identifiers are those of the engine's catalog. A shop missing here is still read: its name then comes from the
sender. The list only names the most common ones properly.
"""

from __future__ import annotations

import re

CARRIERS: dict[str, tuple[str, ...]] = {
    # France
    "la-poste": ("laposte.fr", "laposte.info", "notif-colissimo-laposte.info", "colissimo.fr"),
    "chronopost": ("chronopost.fr", "chronopost.com", "chronoshop2shop.fr"),
    "mondial-relay": ("mondialrelay.fr", "mondialrelay.com", "mondialrelay.be"),
    "relais-colis": ("relaiscolis.com",),
    "colis-prive": ("colisprive.com", "colisprive.fr"),
    "dpd-fr": ("dpd.fr", "pickup.fr"),
    "gls-fr": ("gls-france.com",),
    "geodis": ("geodis.com", "geodis.fr"),
    "heppner": ("heppner.fr", "heppner-group.com"),
    "colisweb": ("colisweb.com",),
    "ciblex": ("ciblex.fr",),
    "vinted-go": ("vintedgo.com",),
    # World
    "dhl": ("dhl.com", "dhl.fr", "dhl.de"),
    "ups": ("ups.com",),
    "fedex": ("fedex.com",),
    "tnt": ("tnt.com", "tnt.fr"),
    "usps": ("usps.com",),
    "dpd": ("dpd.com", "dpdgroup.com"),
    "dpd-uk": ("dpd.co.uk",),
    "gls-de": ("gls-group.eu", "gls-group.com"),
    "royal-mail": ("royalmail.com",),
    "evri": ("evri.com",),
    "hermes-de": ("myhermes.de", "hermesworld.com"),
    "spring-gds": ("postnl.nl", "postnl.com", "postnl.post"),
    "bpost": ("bpost.be",),
    "swiss-post": ("post.ch",),
    "austrian-post": ("post.at",),
    "poste-italiane": ("poste.it",),
    "correos-spain": ("correos.es", "correos.com"),
    "seur": ("seur.com",),
    "ctt": ("ctt.pt",),
    "inpost": ("inpost.pl", "inpost.fr", "inpost.eu", "inpost.it"),
    "postnord": ("postnord.com", "postnord.se", "postnord.dk"),
    "canada-post": ("canadapost.ca", "postescanada.ca", "canadapost-postescanada.ca"),
    "purolator": ("purolator.com",),
    "australia-post": ("auspost.com.au",),
    "japan-post": ("post.japanpost.jp",),
    "aramex": ("aramex.com",),
    "aliexpress": ("cainiao.com",),
    "yunexpress": ("yunexpress.com", "yuntrack.com"),
    "four-px": ("4px.com",),
    "sf-express": ("sf-express.com", "sf-international.com"),
    "gofo-fr": ("gofo.com", "gofoexpress.fr"),
    "paack": ("paack.co", "paack.com"),
}

# A domain name without extension covers every country (amazon.fr, amazon.de...).
SHOPS: dict[str, tuple[str, ...]] = {
    # France, by audience as measured by Fevad
    "Amazon": ("amazon",),
    "Leboncoin": ("leboncoin",),
    "E.Leclerc": ("leclerc", "e-leclerc", "e.leclerc"),
    "Vinted": ("vinted",),
    "Lidl": ("lidl",),
    "Carrefour": ("carrefour",),
    "Cdiscount": ("cdiscount",),
    "Temu": ("temu", "temuemail"),
    "Fnac": ("fnac",),
    "Darty": ("darty",),
    "SHEIN": ("shein", "sheinemail"),
    "AliExpress": ("aliexpress",),
    "eBay": ("ebay",),
    "Boulanger": ("boulanger",),
    "Leroy Merlin": ("leroymerlin",),
    "Decathlon": ("decathlon",),
    "Zalando": ("zalando", "zalando-prive"),
    "Rakuten": ("rakuten", "priceminister"),
    "Veepee": ("veepee", "vente-privee"),
    "Showroomprivé": ("showroomprive",),
    "La Redoute": ("laredoute",),
    "Back Market": ("backmarket",),
    "ManoMano": ("manomano",),
    "Castorama": ("castorama",),
    "IKEA": ("ikea",),
    "Conforama": ("conforama",),
    "BUT": ("but",),
    "Maisons du Monde": ("maisonsdumonde",),
    "Auchan": ("auchan",),
    "Intermarché": ("intermarche",),
    "Action": ("action",),
    "Cultura": ("cultura",),
    "Micromania": ("micromania",),
    "LDLC": ("ldlc",),
    "Materiel.net": ("materiel",),
    "TopAchat": ("topachat",),
    "Rue du Commerce": ("rueducommerce",),
    "Sephora": ("sephora",),
    "Nocibé": ("nocibe",),
    "Yves Rocher": ("yves-rocher", "yvesrocher"),
    "Kiabi": ("kiabi",),
    "Spartoo": ("spartoo",),
    "Sarenza": ("sarenza",),
    "Oscaro": ("oscaro",),
    "Truffaut": ("truffaut",),
    # World
    "Etsy": ("etsy",),
    "Walmart": ("walmart",),
    "Target": ("target",),
    "Best Buy": ("bestbuy",),
    "Costco": ("costco",),
    "The Home Depot": ("homedepot",),
    "Wayfair": ("wayfair",),
    "Mercado Libre": ("mercadolibre", "mercadolivre"),
    "Shopee": ("shopee",),
    "Lazada": ("lazada",),
    "Flipkart": ("flipkart",),
    "Alibaba": ("alibaba",),
    "Banggood": ("banggood",),
    "Otto": ("otto",),
    "MediaMarkt": ("mediamarkt",),
    "bol": ("bol",),
    "Coolblue": ("coolblue",),
    "Allegro": ("allegro",),
    "ASOS": ("asos",),
    "H&M": ("hm",),
    "Zara": ("zara",),
    "Uniqlo": ("uniqlo",),
    "Nike": ("nike",),
    "adidas": ("adidas",),
    "Zooplus": ("zooplus",),
    "Apple": ("apple",),
    "Samsung": ("samsung",),
    "Google Store": ("google",),
    "Dell": ("dell",),
    "HP": ("hp",),
    "Lenovo": ("lenovo",),
}

_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac"}
_PREFIXES = re.compile(
    r"(?i)^(?:(?:le |the )?(?:service|équipe|equipe|team|support|contact|info|no-?reply|ne pas r[ée]pondre)"
    r"(?: client(?:s|èle)?)?(?: de| d'| chez|:| -)? ?)+"
)


def domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().lower().rstrip(">.")


def _brand(domain: str) -> str:
    """The brand in a domain: "amazon" for "mail.amazon.co.uk"."""
    parts = domain.split(".")
    if parts[-1] == "leclerc":
        return "leclerc"
    if len(parts) < 2:
        return domain
    if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return parts[-3]
    return parts[-2]


def carrier_of(address: str) -> str | None:
    """The carrier that sent this mail."""
    domain = domain_of(address)
    for carrier, domains in CARRIERS.items():
        if any(domain == d or domain.endswith(f".{d}") for d in domains):
            return carrier
    return None


def brand_of(address: str) -> str:
    """The brand in the sender's address."""
    return _brand(domain_of(address))


def listed_name(name: str) -> str:
    """A shop's name as the list writes it: "AMAZON" is Amazon. Any other name is left as it is."""
    return next((shop for shop, brands in SHOPS.items() if name.lower() in (shop.lower(), *brands)), name)


def known_shop(address: str) -> str | None:
    brand = brand_of(address)
    for name, brands in SHOPS.items():
        if brand in brands:
            return name
    return None


def shop_name(address: str, display: str) -> str:
    """The shop's name: from the list, else the one the sender uses, else its domain."""
    if name := known_shop(address):
        return name
    display = _PREFIXES.sub("", display.strip().strip("\"'")).strip()
    if display and "@" not in display and 2 <= len(display) <= 40:
        return display
    return brand_of(address).capitalize()
