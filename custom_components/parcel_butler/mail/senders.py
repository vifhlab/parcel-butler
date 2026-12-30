"""Who sends the mail: a carrier, a known shop, or someone else.

Carrier identifiers are those of the engine's catalog. A shop missing here is still read: its name then comes from the
sender. The list only names the most common ones properly.
"""

from __future__ import annotations

import re

# Brands with one company per country: the engine has one identifier for each. Their key ends with a star.
FAMILIES: dict[str, dict[str, str]] = {
    "dpd*": {
        **{c: f"dpd-{c.lower()}" for c in (
            "AT", "BE", "DE", "FR", "GR", "HU", "IE", "NL", "PL", "PT", "RO", "ZA",
        )}, "GB": "dpd-uk", "CH": "dpd", "LI": "dpd", "IT": "brt",
    },
    "gls*": {
        **{c: f"gls-{c.lower()}" for c in (
            "AT", "CA", "CH", "CZ", "DE", "ES", "FR", "HU", "IT", "NL", "PL", "RO", "SI", "SK", "US",
        )}, "PT": "gls-es", "AD": "gls-es", "LI": "gls-ch", "SM": "gls-it",
    },
    "hermes*": {"DE": "hermes-de", "AT": "hermes-at", "GB": "evri-uk"},
    "gofo*": {"US": "gofo", "CA": "gofo-ca", "ES": "gofo-es", "FR": "gofo-fr", "IT": "gofo-it", "NL": "gofo-nl"},
    "correos*": {
        "ES": "correos-spain", "BO": "correos-bolivia", "CL": "correos-chile", "CR": "correos-costa-rica",
        "CU": "correos-cuba", "EC": "correos-ecuador", "GT": "correos-guatemala", "MX": "correos-de-mexico",
        "NI": "correos-nicaragua", "PA": "correos-panama", "SV": "correos-el-salvador",
    },
    "correios*": {
        "BR": "correios-br", "AO": "correios-angola", "CV": "correios-cabo-verde", "GW": "correios-guine-bissau",
    },
    "dhl-ecommerce*": {
        "US": "dhl-ecommerce", "GB": "dhl-ecommerce-uk", "NL": "dhl-ecommerce-nl", "BE": "dhl-ecommerce-nl",
        "PL": "dhl-ecommerce-pl", "ES": "dhl-ecommerce-es",
    },
    "la-poste*": {"": "la-poste", "CH": "swiss-post", "BE": "bpost"},  # "" is any other country
}

# The names that mails give them. Those that are also common words are left out (Bring, Posten, Posti, An Post...).
NAMES: dict[str, str] = {
    "4px": "four-px", "airmee": "airmee", "aramex": "aramex", "auspost": "australia-post",
    "australia post": "australia-post", "austrian post": "austrian-post", "österreichische post": "austrian-post",
    "blue dart": "blue-dart", "bluedart": "blue-dart", "bpost": "bpost", "brt": "brt", "budbee": "budbee",
    "cainiao": "aliexpress", "canada post": "canada-post", "postes canada": "canada-post", "canpar": "canpar",
    "cargus": "cargus", "česká pošta": "ceska-posta", "chronopost": "chronopost", "ciblex": "ciblex",
    "colis privé": "colis-prive", "colis prive": "colis-prive", "colissimo": "la-poste", "colisweb": "colisweb",
    "correios": "correios*", "correos": "correos*", "correos express": "correos-express", "ctt": "ctt",
    "ctt express": "ctt-express", "delhivery": "delhivery", "deutsche post": "dhl", "dhl": "dhl",
    "dhl ecommerce": "dhl-ecommerce*", "dhl express": "dhl-express", "dhl parcel": "dhl-ecommerce*", "dpd": "dpd*",
    "econt": "econt", "evri": "evri-uk", "fan courier": "fan-courier", "fedex": "fedex", "geodis": "geodis",
    "gls": "gls*", "gofo": "gofo*", "helthjem": "helthjem", "heppner": "heppner", "hermes": "hermes*",
    "hermes germany": "hermes-de",
    "india post": "india-post", "inpost": "inpost", "instabox": "instabox", "intelcom": "intelcom",
    "japan post": "japan-post", "la poste": "la-poste*", "lasership": "ontrac", "magyar posta": "magyar-posta",
    "matkahuolto": "matkahuolto", "mondial relay": "mondial-relay", "mrw": "mrw", "nacex": "nacex",
    "ninja van": "ninja-van", "nova poshta": "nova-poshta", "nz post": "nz-post", "omniva": "omniva",
    "ontrac": "ontrac", "paack": "paack", "packeta": "packeta", "parcelforce": "parcelforce",
    "poczta polska": "poczta-polska", "pocztex": "poczta-polska", "poste italiane": "poste-italiane",
    "postnl": "spring-gds", "postnord": "postnord", "purolator": "purolator", "relais colis": "relais-colis",
    "royal mail": "royal-mail", "sagawa": "sagawa", "sda": "poste-italiane", "sendle": "sendle", "seur": "seur",
    "singpost": "singapore-post", "swiss post": "swiss-post", "schweizerische post": "swiss-post", "tnt": "tnt",
    "uniuni": "uniuni", "united parcel service": "ups", "united states postal service": "usps",
    "federal express": "fedex", "ups": "ups", "usps": "usps", "veho": "veho", "vinted go": "vinted-go", "yamato": "yamato",
    "yodel": "inpost", "yunexpress": "yunexpress", "zásilkovna": "packeta",
}

# Where their mails come from. A name without extension covers every country (dpd.de, dpd.nl...).
CARRIERS: dict[str, tuple[str, ...]] = {
    # Several countries
    "dhl": ("dhl",),
    "dhl-ecommerce-nl": ("dhlparcel.nl", "dhlecommerce.nl"),
    "dhl-ecommerce-uk": ("dhlparcel.co.uk", "dhlecommerce.co.uk"),
    "ups": ("ups",),
    "fedex": ("fedex",),
    "tnt": ("tnt",),
    "dpd*": ("dpd", "dpdgroup"),
    "gls*": ("gls-group",),
    "inpost": ("inpost", "yodel.co.uk", "myyodel.co.uk"),
    "mondial-relay": ("mondialrelay",),
    "postnord": ("postnord",),
    "packeta": ("packeta", "zasilkovna"),
    "omniva": ("omniva",),
    "aramex": ("aramex",),
    "vinted-go": ("vintedgo",),
    "budbee": ("budbee",),
    "instabox": ("instabox",),
    "ninja-van": ("ninjavan",),
    "sameday": ("sameday.ro", "sameday.bg", "sameday.hu"),
    "gofo*": ("gofo", "gofoexpress"),
    "paack": ("paack",),
    "aliexpress": ("cainiao",),
    "yunexpress": ("yunexpress", "yuntrack"),
    "four-px": ("4px",),
    "sf-express": ("sf-express", "sf-international"),
    # Austria, Belgium, Germany, Luxembourg, Netherlands, Switzerland
    "austrian-post": ("post.at",),
    "bpost": ("bpost",),
    "swiss-post": ("post.ch",),
    "post-luxembourg": ("post.lu",),
    "spring-gds": ("postnl",),
    "trunkrs": ("trunkrs",),
    "hermes-de": ("myhermes.de", "hermesworld.com"),
    "hermes-at": ("myhermes.at",),
    "gls-de": ("gls-pakete.de",),
    # France
    "la-poste": ("laposte.fr", "laposte.info", "notif-colissimo-laposte.info", "colissimo.fr"),
    "chronopost": ("chronopost", "chronoshop2shop.fr"),
    "relais-colis": ("relaiscolis.com",),
    "colis-prive": ("colisprive",),
    "dpd-fr": ("pickup.fr",),
    "gls-fr": ("gls-france.com",),
    "geodis": ("geodis.com", "geodis.fr"),
    "heppner": ("heppner.fr", "heppner-group.com"),
    "colisweb": ("colisweb.com",),
    "ciblex": ("ciblex.fr",),
    # Ireland, United Kingdom
    "royal-mail": ("royalmail.com",),
    "parcelforce": ("parcelforce.com", "parcelforce.co.uk"),
    "evri-uk": ("evri.com",),
    "dpd-uk": ("dpdlocal.co.uk",),
    "an-post": ("anpost.com", "anpost.ie"),
    # Italy, Portugal, Spain
    "poste-italiane": ("poste.it", "posteitaliane.it", "sda.it"),
    "brt": ("brt.it",),
    "gls-it": ("gls-italy.com",),
    "correos-spain": ("correos.es", "correos.com"),
    "correos-express": ("correosexpress.com",),
    "seur": ("seur",),
    "mrw": ("mrw.es",),
    "nacex": ("nacex",),
    "tipsa": ("tip-sa.com",),
    "gls-es": ("gls-spain.es",),
    "ctt": ("ctt.pt",),
    "ctt-express": ("cttexpress.com",),
    # Northern and Eastern Europe
    "bring-posten": ("bring.com", "bring.no", "posten.no"),
    "posti": ("posti.fi", "posti.com"),
    "matkahuolto": ("matkahuolto.fi",),
    "airmee": ("airmee.com",),
    "poczta-polska": ("poczta-polska.pl", "pocztex.pl"),
    "ceska-posta": ("ceskaposta.cz", "cpost.cz"),
    "ppl": ("ppl.cz",),
    "slovenska-posta": ("posta.sk",),
    "magyar-posta": ("posta.hu",),
    "posta-romana": ("posta-romana.ro",),
    "fan-courier": ("fancourier.ro",),
    "cargus": ("cargus.ro",),
    "speedy": ("speedy.bg",),
    "econt": ("econt.com",),
    "elta": ("elta.gr", "elta-courier.gr"),
    "acs-courier": ("acscourier.net",),
    "nova-poshta": ("novaposhta.ua", "novapost.com"),
    # Americas
    "usps": ("usps.com",),
    "ontrac": ("ontrac.com", "lasership.com"),
    "veho": ("shipveho.com",),
    "uniuni": ("uniuni.com",),
    "canada-post": ("canadapost.ca", "postescanada.ca", "canadapost-postescanada.ca"),
    "purolator": ("purolator",),
    "canpar": ("canpar",),
    "intelcom": ("intelcom.ca", "dragonflyshipping.ca"),
    "correos-de-mexico": ("correosdemexico.gob.mx",),
    "correos-chile": ("correos.cl",),
    "correios-br": ("correios.com.br",),
    "correo-argentino": ("correoargentino.com.ar",),
    "andreani": ("andreani.com",),
    "blue-express": ("blue.cl",),
    # Asia, Oceania
    "australia-post": ("auspost.com.au",),
    "sendle": ("sendle.com",),
    "couriersplease": ("couriersplease.com.au",),
    "aramex-au": ("aramex.com.au",),
    "aramex-nz": ("aramex.co.nz",),
    "nz-post": ("nzpost.co.nz",),
    "japan-post": ("japanpost.jp",),
    "yamato": ("kuronekoyamato.co.jp",),
    "sagawa": ("sagawa-exp.co.jp",),
    "singapore-post": ("singpost.com",),
    "hongkong-post": ("hongkongpost.hk", "hongkongpost.com"),
    "india-post": ("indiapost.gov.in",),
    "delhivery": ("delhivery.com",),
    "blue-dart": ("bluedart.com",),
}

# A domain name without extension covers every country (amazon.fr, amazon.de...).
SHOPS: dict[str, tuple[str, ...]] = {
    # Several countries
    "Amazon": ("amazon",),
    "eBay": ("ebay",),
    "AliExpress": ("aliexpress",),
    "Alibaba": ("alibaba",),
    "Temu": ("temu", "temuemail"),
    "SHEIN": ("shein", "sheinemail"),
    "Etsy": ("etsy",),
    "Vinted": ("vinted",),
    "Zalando": ("zalando", "zalando-prive", "zalando-lounge"),
    "ASOS": ("asos",),
    "H&M": ("hm",),
    "Zara": ("zara",),
    "Mango": ("mango",),
    "Uniqlo": ("uniqlo",),
    "Nike": ("nike",),
    "adidas": ("adidas",),
    "Decathlon": ("decathlon",),
    "IKEA": ("ikea",),
    "Lidl": ("lidl",),
    "Carrefour": ("carrefour",),
    "Costco": ("costco",),
    "MediaMarkt": ("mediamarkt", "mediaworld"),
    "Leroy Merlin": ("leroymerlin",),
    "ManoMano": ("manomano",),
    "Back Market": ("backmarket",),
    "Rakuten": ("rakuten", "priceminister"),
    "Veepee": ("veepee", "vente-privee"),
    "Sephora": ("sephora",),
    "Zooplus": ("zooplus",),
    "iHerb": ("iherb",),
    "Banggood": ("banggood",),
    "Action": ("action",),
    "Apple": ("apple",),
    "Samsung": ("samsung",),
    "Google Store": ("google",),
    "Dell": ("dell",),
    "HP": ("hp",),
    "Lenovo": ("lenovo",),
    # Austria, Germany, Switzerland
    "Otto": ("otto",),
    "Kaufland": ("kaufland",),
    "ABOUT YOU": ("aboutyou",),
    "Saturn": ("saturn",),
    "Thalia": ("thalia",),
    "Tchibo": ("tchibo",),
    "Douglas": ("douglas",),
    "notebooksbilliger.de": ("notebooksbilliger",),
    "Alternate": ("alternate",),
    "Conrad": ("conrad",),
    "Kleinanzeigen": ("kleinanzeigen",),
    "Galaxus": ("galaxus",),
    "Digitec": ("digitec",),
    # Belgium, Netherlands
    "bol": ("bol",),
    "Coolblue": ("coolblue",),
    "Wehkamp": ("wehkamp",),
    "HEMA": ("hema",),
    "Marktplaats": ("marktplaats",),
    # France
    "Leboncoin": ("leboncoin",),
    "E.Leclerc": ("leclerc", "e-leclerc", "e.leclerc"),
    "Cdiscount": ("cdiscount",),
    "Fnac": ("fnac",),
    "Darty": ("darty",),
    "Boulanger": ("boulanger",),
    "Showroomprivé": ("showroomprive",),
    "La Redoute": ("laredoute",),
    "Castorama": ("castorama",),
    "Conforama": ("conforama",),
    "BUT": ("but",),
    "Maisons du Monde": ("maisonsdumonde",),
    "Auchan": ("auchan",),
    "Intermarché": ("intermarche",),
    "Cultura": ("cultura",),
    "Micromania": ("micromania",),
    "LDLC": ("ldlc",),
    "Materiel.net": ("materiel",),
    "TopAchat": ("topachat",),
    "Rue du Commerce": ("rueducommerce",),
    "Nocibé": ("nocibe",),
    "Yves Rocher": ("yves-rocher", "yvesrocher"),
    "Kiabi": ("kiabi",),
    "Spartoo": ("spartoo",),
    "Sarenza": ("sarenza",),
    "Oscaro": ("oscaro",),
    "Truffaut": ("truffaut",),
    # Ireland, United Kingdom
    "Argos": ("argos",),
    "Currys": ("currys",),
    "John Lewis": ("johnlewis",),
    "Marks & Spencer": ("marksandspencer",),
    "Next": ("next",),
    "Very": ("very",),
    "Boots": ("boots",),
    "Screwfix": ("screwfix",),
    # Italy, Spain
    "Unieuro": ("unieuro",),
    "IBS": ("ibs",),
    "El Corte Inglés": ("elcorteingles",),
    "PcComponentes": ("pccomponentes",),
    "Wallapop": ("wallapop",),
    # Northern and Eastern Europe, Turkey
    "Elgiganten": ("elgiganten",),
    "Elkjøp": ("elkjop",),
    "Boozt": ("boozt",),
    "CDON": ("cdon",),
    "Verkkokauppa.com": ("verkkokauppa",),
    "Allegro": ("allegro",),
    "Empik": ("empik",),
    "Alza": ("alza",),
    "eMAG": ("emag",),
    "Trendyol": ("trendyol",),
    "Hepsiburada": ("hepsiburada",),
    # Americas
    "Walmart": ("walmart",),
    "Target": ("target",),
    "Best Buy": ("bestbuy",),
    "The Home Depot": ("homedepot",),
    "Lowe's": ("lowes",),
    "Wayfair": ("wayfair",),
    "Newegg": ("newegg",),
    "Chewy": ("chewy",),
    "Macy's": ("macys",),
    "Poshmark": ("poshmark",),
    "Canadian Tire": ("canadiantire",),
    "Mercado Libre": ("mercadolibre", "mercadolivre"),
    "Magazine Luiza": ("magazineluiza", "magalu"),
    # Asia, Oceania
    "Shopee": ("shopee",),
    "Lazada": ("lazada",),
    "Flipkart": ("flipkart",),
    "Myntra": ("myntra",),
    "JB Hi-Fi": ("jbhifi",),
    "Kogan": ("kogan",),
}

_SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac"}
# Extensions of two letters that say nothing about the country.
_ANYWHERE = {"ai", "cc", "co", "eu", "fm", "gg", "io", "ly", "me", "sh", "to", "tv", "ws"}
_PREFIXES = re.compile(
    r"(?i)^(?:(?:le |the |il |das |het )?(?:service|équipe|equipe|equipo|team|support|contact|info|no-?reply|kundenservice|"
    r"kundendienst|klantenservice|atenci[óo]n al cliente|servicio|servizio|ne pas r[ée]pondre|nicht antworten|no responder|"
    r"non rispondere)(?: client(?:s|èle|i|es|e)?)?(?: de| di| van| von| d'| chez|:| -)?(?: |$))+"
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


def country_of(domain: str) -> str:
    """The country that the extension of a domain tells, such as "DE". Empty for .com and the like."""
    last = domain.rsplit(".", 1)[-1]
    if len(last) != 2 or last in _ANYWHERE:
        return ""
    return "GB" if last == "uk" else last.upper()


def carrier_at(domain: str) -> str | None:
    """The carrier behind a domain: an identifier of the engine, or a family that `in_country` settles."""
    brand = _brand(domain)
    found = None
    for carrier, names in CARRIERS.items():
        for name in names:
            if "." in name and (domain == name or domain.endswith(f".{name}")):
                return carrier  # the whole domain says more than the brand
            if name == brand:
                found = carrier
    return found


def in_country(carrier: str, country: str) -> str | None:
    """The identifier of a carrier in this country. None if it has several and nothing says which."""
    family = FAMILIES.get(carrier)
    return carrier if family is None else family.get(country) or family.get("")


def carrier_of(address: str) -> str | None:
    """The carrier that sent this mail, as `carrier_at` gives it."""
    return carrier_at(domain_of(address))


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


def public_name(shop: str) -> str:
    """A shop's name for a report that others will read. Any that is not in the list could be the name of a person."""
    return shop if shop in SHOPS else "other" if shop else ""


def shop_name(address: str, display: str) -> str:
    """The shop's name: from the list, else the one the sender uses, else its domain."""
    if name := known_shop(address):
        return name
    display = _PREFIXES.sub("", display.strip().strip("\"'")).strip()
    if display and "@" not in display and 2 <= len(display) <= 40:
        return display
    return brand_of(address).capitalize()


def settle(carriers: set[str], country: str) -> tuple[str | None, tuple[str, ...]]:
    """The one carrier that these names mean in a country. If its brand has one per country and nothing says which,
    None, and those it can be."""
    known = {c for c in (in_country(name, country) for name in carriers) if c}
    open_ = [set(FAMILIES[name].values()) for name in carriers if not in_country(name, country)]
    if any(not known & family for family in open_) and (known or len(open_) > 1):
        return None, ()
    if len(known) == 1:
        carrier = next(iter(known))
        return carrier, tuple(sorted({i for n in carriers for i in FAMILIES.get(n, {}).values()} - {carrier}))
    return None, () if known else tuple(sorted(open_[0])) if open_ else ()
