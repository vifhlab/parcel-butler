"""What was ordered, in the words of the shop.

No shop writes it the same way, but nearly all give a quantity with each article. That quantity is what tells an article
from any other text: without one, nothing is read, as a wrong name is worse than none.
"""

from __future__ import annotations

import re

MAX_LENGTH = 350  # of all the articles
MAX_NAME = 250  # of one of them
_F = re.IGNORECASE

_AMOUNT = r"(?:(?:[A-Z]{2,3}|[^\W\d_]{0,2}[$€£¥₹]|zł|kr\.?) ?)?-?\d[\d ]{0,6}(?:[.,]\d{3})*(?:[.,]\d{2})?(?: ?(?:[A-Z]{3}|[$€£¥₹]|zł|kr\.?|Kč|Ft|lei))?"
_PRICE = re.compile(rf"^(?:[^\W\d_][^\d:]{{0,24}}: ?)?{_AMOUNT}(?: {_AMOUNT})?$")
_LABEL = (
    r"(?:qt[ée]|quantit[ée]s?|quantity|qty|menge|anzahl|st[üu]ckzahl|cantidad|cant|quantit[àa]|q\.?t[àa]|aantal|hoeveelheid|"
    r"quantidade|qtde?|ilo[śs][ćc]|antal|antall|m[äa]ngd)"
)
_PIECES = r"(?:pcs|pc|pi[èe]ces?|st[üu]ck|stk|szt|ks|pz|uds?|unidades?|unit[àa]|stuks?)"

# "A lamp × 2", "A lamp x2", with its price or not.
_AFTER = re.compile(rf"^(.+?) ?(?:× ?|\bx)\d{{1,3}}(?: {_AMOUNT})?$")
# "2x A lamp", "2 × A lamp".
_BEFORE = re.compile(r"^\d{1,3} ?[x×] (?!\d+(?:[.,]\d+)? ?(?:k?g|[mc]?l|[mc]?m)\b)(.+)$", _F)
# "A lamp Quantity: 2 Price: 2.00 €". Before the label there can also be nothing, or only a size.
_LABELLED = re.compile(rf"^(.*?)\W*\b{_LABEL}\.? ?[:：]? ?\d{{1,3}}\b(?! ?%)", _F)
# "A lamp 1 pcs 5,00 €".
_COUNTED = re.compile(rf"^(.*?) ?\b\d{{1,3}} {_PIECES}\.?(?: {_AMOUNT})*$", _F)
# On a line of its own, below the article: "x2", "€ 3,00x2", "2x 10,00 EUR".
_ALONE = re.compile(rf"^(?:{_AMOUNT} ?)?[x×] ?\d{{1,3}}$|^\d{{1,3}} ?[x×] ?{_AMOUNT}(?: {_AMOUNT})?$", _F)
# On a line of its own, above the article: "2×".
_ABOVE = re.compile(r"^\d{1,3} ?[x×]$", _F)
_NUMBER_BELOW = re.compile(
    r"^(?:artikel-?(?:nr|nummer)|item (?:number|id)|num[ée]ro (?:de l')?(?:objet|d'objet)|n[°ºo]\.? (?:de l')?(?:d')?objet|"
    r"n[úu]mero (?:de(?:l)? )?art[íi]culo|(?:numero|codice) (?:dell')?oggetto|objectnummer|artikelnummer)\.? ?[:：]", _F
)

# What stands between an article and its quantity.
_ABOUT = re.compile(
    r"^(?:(?:taille|size|gr[öo](?:ß|ss)e|talla|taglia|maat|tamanho|rozmiar|storlek|st[øo]rrelse|couleur|colou?r|farbe|colore?|kleur|cor|kolor|f[äa]rg|farve|"
    r"[ée]tat|condition|zustand|estado|condizione?|staat|stan|skick|variante?|variant|option|style|mod[èe]le|"
    r"vendu|vendeur|exp[ée]di[ée]|sold|seller|ships|verk[aä]uf\w*|versand|vendido|vendedor|venduto|venditore|verkocht|verkoper|"
    r"prix|price|preis|einzelpreis|precio|prezzo|prijs|pre[çc]o|cena|pris|r[ée]f[ée]?r?e?n?c?e?s?|sku|ean|isbn|"
    r"art(?:ikel|icle|[íi]culo|icolo)?[ .-]*(?:nr|no|nummer|number|n[°ºo])|(?:n[°ºo]|num[ée]ro)\.? (?:d'|de l'|de )?(?:article|produit|objet)|item (?:number|no|id))\b.*|"
    r"pos\. ?\d+|(?:more |plus d'|weitere )?(?:infos?|informations?|informationen|details?|d[ée]tails)\b.*|"
    r"ebay[- ].*|\$item\..*|[\W\d_]*)$", _F
)
# The same words, stuck to the end of the article in a table.
_LINK_AFTER = re.compile(r" (?:informations? sur (?:le|l')\s?(?:produit|article)|product (?:information|details)|produktinformationen)$", _F)

# Not an article, although it can have a quantity or a price.
_NOT_ONE = re.compile(
    r"https?:|www\.|@|\b(?:total|sous-total|subtotal|zwischensumme|gesamt\w*|summe|totale|totaal|suma|"
    r"livraison|exp[ée]dition|frais|shipping|delivery|versand\w*|lieferung|env[íi]o|gastos|spedizione|consegna|verzend\w*|bezorg\w*|"
    r"portes|frete|dostawa|wysy[łl]ka|frakt|tva|vat|mwst|iva|btw|"
    r"remise|r[ée]duction|discount|rabatt?|coupon|voucher|gutschein|descuento|sconto|korting|"
    r"commande|order|bestell\w*|pedido|ordine|zam[óo]wieni\w*|colis|parcel|package|paket|paquete|pacco|"
    r"qt[ée]|quantit\w*|quantity|menge|payment|paiement|zahlung|points?)\b", _F
)
# The text of a button.
_BUTTON = re.compile(
    r"^(?:voir|suivre|afficher|g[ée]rer|view|see|track|manage|shop|ver|seguir|vedi|traccia|bekijk|volg|zobacz|[śs]led[źz]|visa|se|sp[åa]ra)\b"
    r"(?=.*\b(?:votre|vos|ta|tes|la|le|les|mon|ma|mes|your|my|the|order|details?|purchase|tu|mi|el|il|tuo|je|jouw|din|dine?|detaljer|szczeg[óo][łl]y)\b)|"
    r"\b(?:ansehen|anzeigen|verfolgen|pr[üu]fen|bekijken|volgen)$", _F
)
# Heads the articles that the shop would like to sell.
_ADVERT = re.compile(
    r"\b(?:vous (?:aimerez|aimeriez|pourriez aussi|pourriez [êe]tre)|(?:pourrai(?:en)?t|devrai(?:en)?t) (?:aussi |[ée]galement )?vous (?:plaire|int[ée]resser)|"
    r"nos (?:suggestions|recommandations)|recommand[ée]s? pour|"
    r"you (?:may|might) (?:also )?(?:like|love|enjoy)|recommended|recommendations|frequently bought|customers (?:who|also)|"
    r"k[öo]nnte (?:dir|ihnen|dich|sie) (?:auch )?(?:gefallen|interessieren)|empfehlungen|empfohlen|h[äa]ufig zusammen|kunden kauften|"
    r"(?:te|le) (?:puede|podr[íi]a) (?:gustar|interesar)|tambi[ée]n te|recomenda\w*|"
    r"potrebber?o? (?:interessart|piacert|interessarl)i|consigliati|vaak samen|vind je misschien|aanbevolen|"
    r"mo[żz]e ci si|polecane|polecamy)\b", _F
)


def _article(text: str) -> str:
    """The name of an article, or nothing if the text cannot be one."""
    text = _LINK_AFTER.sub("", text.strip(" \t-–—•*|·,;[]")).strip()
    if not 3 <= len(text) <= 250 or sum(c.isalpha() for c in text) < 3 or text.endswith((":", "?", "!")):
        return ""
    if _ABOUT.match(text) or _PRICE.match(text) or _NOT_ONE.search(text) or _BUTTON.search(text):
        return ""
    if text.endswith(".") and not text.endswith("..") and len(text.split()) > 6:
        return ""  # a sentence
    return text


def _above(lines: list[str], index: int) -> str:
    """The article whose quantity or number is on this line: just above, but for its price, size, seller..."""
    for line in reversed(lines[max(0, index - 6):index]):
        line = line.strip(" \t-–—•*|·")
        if not line or _ABOUT.match(line) or _PRICE.match(line):
            continue
        return _article(line)
    return ""


def _of_line(lines: list[str], index: int, sku: bool) -> str:
    line = lines[index]
    if len(line) > 300:
        return ""
    if _ABOVE.match(line):
        below = next((x for x in lines[index + 1:index + 5] if x.strip(" -–—•*|·")), "")
        return _article(below)
    if _ALONE.match(line):
        if sku:
            # Below the title, which is always cut, comes what was chosen: a color, a size, in any words.
            return next((_article(x) for x in reversed(lines[max(0, index - 3):index]) if re.search(r"(?:\.{3}|…)$", x)), "")
        return _above(lines, index)
    if _NUMBER_BELOW.match(line):
        return _above(lines, index)
    for pattern in (_LABELLED, _COUNTED):
        if found := pattern.match(line):
            return _article(found[1]) or (_above(lines, index) if not found[1] or _ABOUT.match(found[1]) else "")
    if found := _AFTER.match(line) or _BEFORE.match(line):
        return _article(found[1])
    return ""


def shorten(text: str, length: int) -> str:
    """A text that is too long, cut between two words when it has some."""
    if len(text) <= length:
        return text
    cut = text[:length - 1]
    if text[length - 1] != " " and " " in cut[length // 2:]:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "…"


def join(names: list[str]) -> str:
    """Several articles in one text, each once and whole: when there are too many, the last ones are left out."""
    text = ""
    for name in dict.fromkeys(shorten(name, MAX_NAME) for name in names):
        longer = f"{text}, {name}" if text else name
        if len(longer) > MAX_LENGTH:
            return f"{text}, …"
        text = longer
    return text


def trim(contents: str) -> str:
    """A list kept by an earlier version, made as short as `join` does. It only has the text: a comma ends an article."""
    if len(contents) <= MAX_LENGTH:
        return contents
    listed, comma, _ = contents[:MAX_LENGTH + 2].rpartition(", ")
    return f"{listed}, …" if comma else shorten(contents, MAX_NAME)


def items_in(text: str, sku: bool = False) -> str:
    """The articles that a mail lists. `sku`: the shop writes the variant below the title, without saying so."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if len(line) <= 90 and _ADVERT.search(line):
            lines = lines[:index]
            break
    return join([name for index in range(len(lines)) if (name := _of_line(lines, index, sku))])
