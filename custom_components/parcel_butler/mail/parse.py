"""What a mail says about a parcel: its stage, its possible numbers, its order.

Numbers found here are only candidates: the engine then confirms which ones are real tracking numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email import message_from_bytes, policy
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import unquote, urlsplit

from .senders import CARRIERS, brand_of, carrier_of, known_shop, listed_name, shop_name

SHIPPED, OUT, READY, DELIVERED = "shipped", "out_for_delivery", "ready_for_pickup", "delivered"

LINK, SCHEMA, LABEL, PATTERN = "link", "schema", "label", "pattern"

_F = re.IGNORECASE

# --- Sorting by subject, before opening the mail ---

SUBJECT_WORDS = re.compile(
    r"colis|livr|exp[ée]di|suivi|transporteur|en route|en chemin|point relais|command|achat|retrait|"
    r"parcel|package|ship|deliver|dispatch|tracking|on (?:its|the) way|order|courier|"
    r"paket|sendung|versand|verschickt|zugestellt|lieferung|unterwegs|bestellung|"
    r"env[ií]o|enviad|paquete|pedido|entrega|en camino|seguimiento|"
    r"spedi|pacco|consegn|ordine|verzonden|bezorg|pakket|onderweg|bestelling|encomenda|rastre|przesy|paczk",
    _F,
)

_IGNORE_SUBJECT = re.compile(
    r"\bretour\b|rembours|refund|\breturn(?:s|ed|ing)?\b|r[üu]cksendung|devoluci|\breso\b|"
    r"votre avis|ton avis|donnez|[ée]valu|enqu[êe]te|satisfaction|feedback|review|rate your|bewert|"
    r"facture|invoice|rechnung|newsletter|"
    r"article vendu|avez vendu|as vendu|bordereau|[ée]tiquette d'(?:envoi|exp)|you(?:'ve)? sold|"
    r"annul|cancel|storniert|"
    r"livraison (?:offerte|gratuite)|free (?:shipping|delivery)|frais de port|-\s?\d{2}\s?%|code promo|soldes",
    _F,
)

# --- Stages ---

# What has not happened yet: removed from the text before looking for a stage.
_NOT_YET = re.compile(
    r"(?:d[èe]s que|lorsque|quand|une fois|apr[èe]s que|as soon as|once|when|after|if|sobald|wenn|cuando|quando|zodra)\b"
    r"[^.!?\n]{0,120}|"
    r"(?:sera|seront|va [êe]tre|vont [êe]tre|will be|wird|ser[áa]|sar[àa])(?: \w+){0,2} "
    r"(?:livr|exp[ée]di|envoy|remis|deliver|ship|dispatch|sent|versandt|verschickt|geliefert|zugestellt|enviad|entregad"
    r"|spedit|consegnat)\w*|"
    r"(?:pas encore|not yet|bient[ôo]t|soon|noch nicht)[^.!?\n]{0,60}",
    _F,
)

_STAGES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (DELIVERED, re.compile(
        r"(?:a|ai|avez|ont) (?:bien )?[ée]t[ée] (?:livr[ée]|remis(?:e)? (?:[àa]|en main|dans)|distribu[ée]|retir[ée]|r[ée]cup[ée]r[ée])|"
        r"(?:est|sont) (?:bien )?(?:livr[ée]|arriv[ée]e?s? (?:chez vous|[àa] destination))|livraison effectu[ée]e|"
        r"^\s*livr[ée]e?s?\b(?! par| en| sous| avant| gratuit)|"
        r"(?:has|have|was|were) (?:been )?(?:successfully )?delivered|^\s*delivered\b|"
        r"(?:wurde|wurden) (?:erfolgreich )?(?:zugestellt|geliefert)|^\s*zugestellt\b|"
        r"ha sido entregado|hemos entregado|[èe] stat[oa] consegnat[oa]|is bezorgd|foi entregue|zosta[łl]a dostarczona",
        _F | re.M)),
    (READY, re.compile(
        r"(?:disponible|pr[êe]te?|arriv[ée]e?)[^.!?\n]{0,30}(?:relais|locker|consigne|bureau de poste|point de retrait|retir[ée])|"
        r"(?:vous|t')\s?attend|peut [êe]tre retir[ée]|venez (?:le )?(?:chercher|retirer|r[ée]cup[ée]rer)|"
        r"ready (?:for|to) (?:be )?(?:pick(?:ed)?[ -]?up|collect\w*)|available for (?:pick ?up|collection)|"
        r"liegt (?:zur abholung )?bereit|abholbereit|listo para recoger|disponible para recoger|pronto per il ritiro|"
        r"ligt klaar|gotowa do odbioru", _F)),
    (OUT, re.compile(
        r"en cours de livraison|(?:livr[ée]e?s?|arrive|livraison)[^.!?\n]{0,25}aujourd'hui|en tourn[ée]e|"
        r"out for delivery|(?:arriving|delivered|delivery|arrives) today|"
        r"in zustellung|kommt heute|wird heute|en reparto|in consegna|wordt vandaag|saiu para entrega", _F)),
    (SHIPPED, re.compile(
        r"(?:a|ont) (?:bien )?[ée]t[ée] (?:exp[ée]di|envoy|confi|remise? (?:au|[àa] notre) transporteur|pris(?:e)? en charge)\w*|"
        r"vient d'[êe]tre (?:exp[ée]di|envoy|confi|pris(?:e)? en charge)\w*|(?:est|sont) (?:exp[ée]di\w*|en route|en chemin|partie?s?\b|en transit)|"
        r"avons (?:exp[ée]di|envoy)\w*|a envoy[ée] (?:ton|votre) (?:colis|article)|^\s*exp[ée]di[ée]e?s?\b|"
        r"en cours d'acheminement|exp[ée]dition de (?:votre|ta) commande|confirmation d'exp[ée]dition|"
        r"(?:votre|ton) colis (?:est|arrive)|"
        r"(?:has|have) (?:been )?(?:shipped|dispatched|sent)|(?:is|are) on (?:its|the|their) way|^\s*(?:shipped|dispatched)\b|"
        r"^tracking (?:information|details|number) for your (?:[\w.-]+ ){0,2}order|"
        r"(?:order|package|parcel|item)s? (?:has |have )?(?:just )?shipped|shipping confirmation|we(?:'ve| have) shipped|"
        r"(?:wurde|wurden) (?:versandt|verschickt|versendet)|ist unterwegs|versandbest[äa]tigung|"
        r"(?:ha sido|hemos) enviado|est[áa] en camino|[èe] stat[oa] spedit[oa]|[èe] in viaggio|"
        r"is (?:verzonden|onderweg)|foi enviad[oa]|est[áa] a caminho|zosta[łl]a (?:wys[łl]ana|nadana)", _F | re.M)),
)

# The progress bar of a shop names every step, whatever the parcel is at: "Commandé, Expédié, En cours de livraison, Livré".
_STEP = (
    r"(?:command[ée]e?|commande (?:pass[ée]e|re[çc]ue|confirm[ée]e|valid[ée]e)|(?:en )?pr[ée]paration|pr[ée]par[ée]e?|"
    r"exp[ée]di[ée]e?|en (?:transit|route|livraison|cours de livraison)|livr[ée]e?|"
    r"ordered|order (?:placed|received|confirmed)|processing|preparing|packed|shipped|dispatched|in transit|"
    r"out for delivery|delivered|"
    r"bestellt|in bearbeitung|versandt|verschickt|unterwegs|in zustellung|zugestellt|geliefert|"
    r"pedido|preparado|enviado|en (?:camino|reparto)|entregado|"
    r"ordinato|spedito|in (?:transito|consegna)|consegnato)"
)
_STEPS = re.compile(rf"(?<!\w){_STEP}(?:\W+{_STEP}){{2,}}(?!\w)", _F)
# An order confirmation: nothing has left yet, whatever its text says about what comes next.
_ORDERED = re.compile(
    r"^\W*(?:command[ée]e?|ordered|bestellt|pedido|ordinato)\s*:|"
    r"\b(?:commande|order|bestellung|pedido|ordine)\b[^.!?\n]{0,40}\b(?:re[çc]ue|enregistr[ée]e|confirm[ée]e|valid[ée]e|"
    r"received|confirmed|best[äa]tigt|eingegangen|confirmado|recibido|confermato|ricevuto)\b|"
    r"confirmation (?:de |d')(?:votre |ta |la )?commande|merci (?:pour|de) (?:votre|ta) commande|order confirmation|"
    r"thank(?:s| you) for your order|bestellbest[äa]tigung|confirmaci[óo]n de(?:l| tu| su) pedido|conferma (?:dell')?ordine",
    _F,
)
_MOVES = re.compile(r"exp[ée]di|livr|ship|dispatch|deliver|versand|versend|zustell|liefer|envi|entreg|sped|consegn", _F)

# --- Numbers ---

_LABEL = re.compile(
    r"(?:(?:num[ée]ro|n[°ºo]\.?|code|r[ée]f(?:[ée]rence|\.)?) ?(?:de |du |d'|d’)?(?:votre )?"
    r"(?:suivi|colis|exp[ée]dition|envoi)(?: (?:du |de (?:votre )?)?colis)?|"
    r"(?:colis|suivi|envoi) ?(?:n[°ºo]\.?|num[ée]ro)|"
    r"(?:tracking|parcel|shipment|package|waybill|consignment)[ -]?(?:number|no\.?|id|code|#|nr\.?)|"
    r"(?:sendungs|paket|tracking)[ -]?(?:verfolgungs)?(?:nummer|nr\.?|code|id)|"
    r"(?:n[úu]mero|c[óo]digo) de (?:seguimiento|env[íi]o|rastreo|rastreio|localizador)|"
    r"(?:codice|numero) (?:di )?(?:tracciamento|tracking|spedizione)|"
    r"track ?& ?trace(?:[ -]?(?:code|nummer))?|(?:volg|zending)nummer|numer przesy[łl]ki)",
    _F,
)
_AFTER_LABEL = re.compile(r"[\s:：#°()\-–>]*(?:(?:est|is|ist|es|le|the|n°)\b[\s:：]*)?([A-Z0-9][A-Z0-9 .\-]{5,48})(?![a-zà-ÿ])")
# In the mail of a carrier: "votre colis AMAZON 520 011 114 705", without the words "tracking number".
_IN_GROUPS = re.compile(
    r"\b(?:colis|parcel|package|paket|sendung|paquete|env[íi]o|pacco|pakket)\b(?: [\w.&'-]{2,20}){0,2}? "
    r"(\d{2,5}(?: \d{2,5}){1,7})(?![\w/€$£%:]| ?(?:€|eur\b))", _F
)
_TOKEN = re.compile(r"(?<![\w@/.=%&+-])[A-Z0-9]{8,35}(?![\w@/=%&-])")
_PHONE = re.compile(r"^(?:0[1-9]\d{8}|(?:0033|33)[1-9]\d{8})$")
# A link to the order: its text says so, or its address has the number of the order.
_ORDER_WORD = r"(?:commande|order|bestellung|bestelling|pedido|ordine)"
_SEE = (
    r"(?:voir|vois|afficher?|consulter?|acc[ée]der|g[ée]rer|d[ée]tails?|view|see|show|manage|check|ansehen|anzeigen|"
    r"zu deiner|zur|ver|consultar|vedi|visualizza|bekijk)"
)
_ORDER_TEXT = re.compile(rf"^(?=.*\b{_SEE}\b)(?=.*\b{_ORDER_WORD}\b).{{5,60}}$", _F)
_ORDER_PATH = re.compile(r"order|commande|bestell|pedido|ordin[ei]|purchase|achat", _F)
_NOT_THE_ORDER = re.compile(
    r"track|suiv|retour|return|cancel|annul|invoice|facture|rechnung|review|avis|feedback|survey|help|aide|contact|"
    r"support|unsubscribe|qr-?code|conditions|autres?\b|other\b|histor", _F
)
_CARRIERS = (
    r"colissimo|la poste|chronopost|mondial relay|relais colis|colis priv[ée]|dpd|gls|geodis|heppner|colisweb|ciblex|"
    r"vinted go|dhl|ups|fedex|tnt|usps|royal mail|evri|hermes|postnl|bpost|correos|seur|inpost|postnord|purolator|"
    r"cainiao|yunexpress|gofo|paack"
)
_CARRIER_NAMES = re.compile(rf"\b({_CARRIERS})\b", _F)
_AMAZON_ORDER = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
# "Commande n. : 123", "commande Auchan n°123", "order with the reference 123". What follows is only looked at, not
# consumed: in "Détails de la commande / Commande : 123", the second word has its chance too.
_ORDER = re.compile(
    r"(?i:commande|\border|bestell(?:nummer|ung)|bestelnummer|pedido|ordine)"
    rf"(?:(?: (?!(?i:colis|suivi|parcel|package|paket|pakket|pacco|tracking|{_CARRIERS})\b)[A-Z][\w&'.-]{{1,20}}){{1,2}}"
    r"(?= (?i:n[°ºo]|n\.|num[ée]ro|number|nummer|#)))?"
    r"[\s:：#(]*"
    r"(?i:(?:(?:with (?:the )?|avec la )?r[ée]f(?:[ée]rence|\.)|num[ée]ro|number|nummer|id\b|n\.?[°ºo]\.?|n\.|nr\.?))?"
    r"[\s:：#]*(?=([A-Za-z0-9][A-Za-z0-9\-_/]{4,60}))"
)
_DATE = re.compile(r"\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})|\d{4}[/-]\d{1,2}[/-]\d{1,2}")
# "21412345Date de commande": two cells of a table without a space in between.
_NEXT_CELL = re.compile(r"(?<=\d)[A-Z][a-z]{2,}.*$")
_CUSTOMER = re.compile(
    r"(?:(?:customer|client|kunden|klant)[ -]?(?:number|no\.?|id|nummer|nr\.?)|(?:num[ée]ro|n[°ºo]\.?) (?:de )?client|"
    r"n[úu]mero de cliente|(?:codice|numero) cliente)[\s:：#]*([A-Z0-9]{5,20})\b",
    _F,
)
_SENT_BY = re.compile(
    r"(?i:exp[ée]di[ée]e? par|envoy[ée]e? par|de la part de|commande chez|colis de(?: chez)?|(?:votre|ton) colis|sent by|parcel from|package from|"
    r"order from) (?!notre|votre|nos|our|your|the|la |le |les |N(?:o|r|um[ée]ro)\b)([A-Z0-9][\w&'. -]{1,30}?)"
    r"(?= (?:est|a|sera|va|vous|is|has|will)\b| \d{2}|[.,;:!\n]|$)"
)
_SENDER = re.compile(
    r"\b(?:exp[ée]diteur|sender|absender|remitente|mittente)(?: ?[:：]\s*|\n)"
    r"(?!destinataire|adresse|recipient|address|empf[äa]nger)(\w[\w&'. -]{1,30}?)(?=[,;:!\n]|$)",
    _F,
)

_TRACK_TEXT = re.compile(
    r"suiv(?:re|i|ez)|track|o[ùu] est|sendung|verfolg|seguir|seguimiento|rastre|traccia|segui|volg", _F
)
_TRACK_PATH = re.compile(r"track|suivi|trace|parcel|colis|sendung|seguimiento|numero|barcode|shipment", _F)
# "Chronopost via La Boutique": a shop that writes in the name of its carrier.
_VIA = re.compile(rf"^{_CARRIER_NAMES.pattern} via (?=\w)", _F)
# Return conditions name carriers too: "ne peut pas être retourné normalement par la poste".
_ABOUT_RETURNS = re.compile(r"^.*\b(?:retour|return|r[üu]cksend|devol|reso\b|resi\b).*$", _F | re.M)
_NAME_TO_ID = {
    "colissimo": "la-poste", "la poste": "la-poste", "colis privé": "colis-prive", "colis prive": "colis-prive",
    "mondial relay": "mondial-relay", "relais colis": "relais-colis", "vinted go": "vinted-go",
    "royal mail": "royal-mail", "correos": "correos-spain", "gofo": "gofo-fr", "dpd": "dpd-fr", "gls": "gls-fr",
    "hermes": "hermes-de", "postnl": "spring-gds", "cainiao": "aliexpress",
}


def carrier_named(text: str) -> str | None:
    """The only carrier that a short text names, if we know its name."""
    named = {_NAME_TO_ID.get(name.lower(), name.lower()) for name in _CARRIER_NAMES.findall(text)}
    return named.pop() if len(named) == 1 else None


# --- Expected date ---

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("janvier", "january", "janv"), ("février", "fevrier", "february", "févr", "feb"), ("mars", "march", "mar"),
            ("avril", "april", "avr", "apr"), ("mai", "may"), ("juin", "june", "jun"), ("juillet", "july", "juil", "jul"),
            ("août", "aout", "august", "aug"), ("septembre", "september", "sept", "sep"),
            ("octobre", "october", "oct"), ("novembre", "november", "nov"), ("décembre", "decembre", "december", "déc", "dec"),
        ),
        1,
    )
    for name in names
}
_M = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ETA_CUE = re.compile(
    r"(?:livraison (?:est )?(?:pr[ée]vue|estim[ée]e)|date de livraison|arriv(?:e|era|ée pr[ée]vue)|sera livr[ée]e?|livr[ée]e? (?:le|entre)|"
    r"estimated (?:delivery|arrival)|expected (?:delivery|by)|arriving|will be delivered|delivery date)",
    _F,
)
_DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:er)?\.? ({_M})\b\.?(?: (\d{{4}}))?", _F)
_MONTH_DAY = re.compile(rf"\b({_M})\b\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}}))?", _F)
_WEEKDAYS = {
    name: number
    for number, names in enumerate((
        ("lundi", "monday"), ("mardi", "tuesday"), ("mercredi", "wednesday"), ("jeudi", "thursday"),
        ("vendredi", "friday"), ("samedi", "saturday"), ("dimanche", "sunday"),
    ))
    for name in names
}
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b", _F)
_NUMERIC = re.compile(r"\b(\d{2})/(\d{2})(?:/(\d{4}|\d{2}))?\b")


@dataclass(frozen=True)
class Candidate:
    """A possible number. `text` is what the engine must recognize: a number or a link."""

    text: str
    kind: str


@dataclass
class Mail:
    message_id: str
    sender: str
    display: str
    subject: str
    when: datetime | None
    text: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)
    schema: list[str] = field(default_factory=list)
    thread: str = ""
    """The number of its conversation, that only Gmail gives."""


@dataclass
class Reading:
    """What a mail says."""

    stage: str | None
    carrier: str | None
    """The carrier that writes, or the only one the mail names."""
    from_carrier: bool
    shop: str
    order: str
    expected: date | None
    candidates: list[Candidate]
    track_url: str = ""
    order_url: str = ""


class _Html(HTMLParser):
    """The readable text, links and schema.org data of an HTML mail."""

    _BLOCKS = frozenset({"p", "div", "tr", "br", "li", "h1", "h2", "h3", "h4", "table", "ul"})
    _VOID_META = frozenset({"meta", "link"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.schema: list[str] = []
        self._skip = 0
        self._json = False
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        prop = values.get("itemprop", "").lower()
        if prop == "trackingnumber" and values.get("content"):
            self.schema.append(values["content"])
        elif prop == "trackingurl" and (url := values.get("href") or values.get("content")):
            self.schema.append(url)
        if tag == "script" and "ld+json" in values.get("type", ""):
            self._json = True
        elif tag in ("style", "script", "title"):
            self._skip += 1
        elif tag == "a":
            self._href, self._anchor = values.get("href"), []
        if tag in self._BLOCKS:
            self.parts.append("\n")
        elif tag == "td":
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._json:
            self._json = False
        elif tag in ("style", "script", "title"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._href:
            self.links.append((self._href.strip(), " ".join("".join(self._anchor).split())))
            self._href = None
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._json:
            self._read_json(data)
        elif not self._skip:
            self.parts.append(data)
            if self._href is not None:
                self._anchor.append(data)

    def _read_json(self, data: str) -> None:
        try:
            pending = [json.loads(data)]
        except ValueError:
            return
        while pending:
            node = pending.pop()
            if isinstance(node, list):
                pending.extend(node)
            elif isinstance(node, dict):
                for key, value in node.items():
                    if key in ("trackingNumber", "trackingUrl") and isinstance(value, str) and value:
                        self.schema.append(value)
                    elif isinstance(value, (dict, list)):
                        pending.append(value)


def _clean(text: str) -> str:
    text = re.sub("[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", text).replace("’", "'").replace("\u00a0", " ")
    text = re.sub(r"[ \t\r\f\v\u2007\u202f]+", " ", text)
    return re.sub(r" ?\n[ \n]*", "\n", text).strip()


def _header(message: Message, name: str) -> str:
    try:
        return " ".join(str(message[name] or "").split())
    except Exception:  # noqa: BLE001  a malformed header must not stop the reading
        return ""


def open_mail(raw: bytes) -> Mail:
    """A mail as the server gives it, or its headers only."""
    message = message_from_bytes(raw, policy=policy.default)
    display, address = parseaddr(_header(message, "From"))
    try:
        when = parsedate_to_datetime(_header(message, "Date"))
    except (TypeError, ValueError):
        when = None
    mail = Mail(
        _header(message, "Message-ID"), address.lower(), display, _header(message, "Subject").replace("’", "'"), when
    )
    plain, html = "", ""
    for part in message.walk():
        kind = part.get_content_type()
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        if kind not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        try:
            text = payload.decode(part.get_content_charset() or "utf-8")
        except (LookupError, UnicodeDecodeError):
            text = payload.decode("utf-8", "replace")
        if kind == "text/plain":
            plain += text + "\n"
        else:
            html += text
    if html:
        reader = _Html()
        reader.feed(html)
        reader.close()
        mail.links, mail.schema = reader.links, reader.schema
        mail.text = _clean("".join(reader.parts))
    if len(mail.text) < 40 and plain:
        mail.text = _clean(plain)
    if plain:
        known = {url for url, _ in mail.links}
        mail.links += [(u, "") for u in re.findall(r"https?://[^\s<>\")\]]+", plain) if u not in known]
    return mail


# "[owner/repository] ...": GitHub and others, about software. This one has "parcel" in its name.
_REPOSITORY = re.compile(r"(re: ?)?\[[\w.-]+/[\w.-]+\]", re.I)


def worth_opening(mail: Mail) -> bool:
    """From sender and subject only: can this mail be about a parcel?"""
    if _IGNORE_SUBJECT.search(mail.subject) or _REPOSITORY.match(mail.subject):
        return False
    return bool(carrier_of(mail.sender) or SUBJECT_WORDS.search(mail.subject))


def _stage(mail: Mail) -> str | None:
    """The subject first, as it says the essential. Then the start of the text."""
    ordered = _ORDERED.search(mail.subject) and not _MOVES.search(mail.subject)
    for text in (mail.subject,) if ordered else (mail.subject, mail.text[:1500]):
        text = _NOT_YET.sub(" ", _STEPS.sub(" ", text))
        for stage, pattern in _STAGES:
            if pattern.search(text):
                return stage
    return None


def _orders(text: str, brand: str = "") -> list[str]:
    """Order numbers, the first one being the most likely. `brand`: the shop's name, sometimes glued to the number."""
    found = _AMAZON_ORDER.findall(text)
    for value in _ORDER.findall(text):
        value = _NEXT_CELL.sub("", value).strip("-_/")
        if brand and value.lower().startswith(brand) and value[len(brand):].isdigit():
            value = value[len(brand):]
        # Few digits: only a code in capitals, or any word would do.
        enough = _has_digits(value) or (_has_digits(value, 1) and re.fullmatch(r"[A-Z0-9]{8,20}", value))
        if enough and 5 <= len(value) <= 40 and not _DATE.fullmatch(value):
            found.append(value)
    return list(dict.fromkeys(o.upper() for o in found))


def _has_digits(value: str, least: int = 4) -> bool:
    return sum(c.isdigit() for c in value) >= least


def _labelled(text: str) -> list[str]:
    """Numbers written after "tracking number", including in groups separated by spaces."""
    found: list[str] = []
    for label in _LABEL.finditer(text):
        after = _AFTER_LABEL.match(text, label.end())
        if not after:
            continue
        groups: list[str] = []
        for group in after[1].split():
            ended = group.endswith(".")
            group = group.strip(".-")
            if not group or not re.fullmatch(r"[A-Z0-9.\-]+", group) or (len(group) > 1 and group.isalpha() and groups):
                break
            groups.append(re.sub(r"[.\-]", "", group))
            if ended:
                break
        joined = "".join(groups)
        for value in (joined, groups[0] if groups else ""):
            if 7 <= len(value) <= 35 and _has_digits(value) and not _PHONE.match(value):
                found.append(value)
    return list(dict.fromkeys(found))


def expected_in(text: str, sent: date) -> date | None:
    """The delivery day that a text written on `sent` announces."""
    for cue in _ETA_CUE.finditer(text):
        zone = text[cue.start() : cue.end() + 60]
        after = zone.lower()
        if "aujourd'hui" in after or "ce jour" in after or "today" in after:
            return sent
        if "demain" in after or "tomorrow" in after:
            return sent + timedelta(days=1)
        if m := _DAY_MONTH.search(zone):
            day, month, year = int(m[1]), _MONTHS[m[2].lower()], m[3]
        elif m := _MONTH_DAY.search(zone):
            day, month, year = int(m[2]), _MONTHS[m[1].lower()], m[3]
        elif m := _NUMERIC.search(zone):
            day, month, year = int(m[1]), int(m[2]), m[3]
        elif m := _WEEKDAY.search(zone):
            return sent + timedelta(days=(_WEEKDAYS[m[1].lower()] - sent.weekday()) % 7)
        else:
            continue
        number = int(year) + (2000 if year and len(year) == 2 else 0) if year else sent.year
        try:
            result = date(number, month, day)
            if not year and result < sent - timedelta(days=60):
                result = date(number + 1, month, day)
        except ValueError:
            continue
        if -2 <= (result - sent).days <= 90:
            return result
    return None


def _is_carrier_link(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == d or host.endswith(f".{d}") for domains in CARRIERS.values() for d in domains)


def _order_url(mail: Mail, order: str) -> str:
    """The page of the order at the shop, if the mail leads to it."""
    named = ""
    for url, label in mail.links:
        if not url.startswith("https://") or len(url) > 2000 or _NOT_THE_ORDER.search(label):
            continue
        address = unquote(url)
        address = address[max(address.rfind("https://"), 0):]  # behind a link that counts clicks
        path = address.split("?", 1)[0]
        if _NOT_THE_ORDER.search(path):
            continue
        if order and (label.strip("#").upper() == order or (order in address.upper() and _ORDER_PATH.search(path))):
            return url
        if not named and _ORDER_TEXT.match(label):
            named = url
    if not named and _AMAZON_ORDER.fullmatch(order) and known_shop(mail.sender) == "Amazon":
        # Amazon's mails only link to the tracking. This is where its site shows an order.
        domain = mail.sender.rsplit("@", 1)[-1]
        return f"https://www.{domain[domain.index('amazon.'):]}/your-orders/order-details?orderID={order}"
    return named


def read_mail(mail: Mail) -> Reading | None:
    """Read a mail. Returns None if it is not about a parcel on its way to us."""
    if not worth_opening(mail):
        return None
    whole = f"{mail.subject}\n{mail.text}"
    sender_carrier = carrier_of(mail.sender)
    stage = _stage(mail)
    if stage is None and not sender_carrier:
        return None

    orders = _orders(whole, brand_of(mail.sender))
    compact_orders = {re.sub(r"[-_/]", "", o) for o in orders}
    other_numbers = compact_orders | {n.upper() for n in _CUSTOMER.findall(whole)}
    candidates: list[Candidate] = []
    track_url = ""
    for value in mail.schema[:6]:
        candidates.append(Candidate(value.strip(), LINK if value.startswith("http") else SCHEMA))
    for url, label in mail.links:
        if not url.startswith("http") or len(url) > 2000:
            continue
        try:
            carrier_link = _is_carrier_link(url)
        except ValueError:
            continue
        tracks = bool(_TRACK_TEXT.search(label))
        if tracks and not track_url:
            track_url = url
        if carrier_link and (tracks or _TRACK_PATH.search(url)):
            candidates.append(Candidate(url, LINK))
    candidates += [Candidate(v, LABEL) for v in _labelled(whole) if v not in compact_orders]
    if sender_carrier:
        grouped = (m.replace(" ", "") for m in _IN_GROUPS.findall(whole))
        candidates += [Candidate(v, PATTERN) for v in grouped if 10 <= len(v) <= 30 and not _PHONE.match(v)]
    known = {c.text for c in candidates}
    for value in _TOKEN.findall(whole):
        if value not in known and value not in other_numbers and _has_digits(value, 6) and not _PHONE.match(value):
            candidates.append(Candidate(value, PATTERN))
            known.add(value)

    named = {
        _NAME_TO_ID.get(name.lower(), name.lower())
        for name in _CARRIER_NAMES.findall(_ABOUT_RETURNS.sub("", whole))
    }
    if via := _VIA.match(mail.display):
        named = {_NAME_TO_ID.get(via[1].lower(), via[1].lower())}
    carrier = sender_carrier or (named.pop() if len(named) == 1 else None)

    if sender_carrier:
        senders = (by[1].strip() for pattern in (_SENT_BY, _SENDER) for by in pattern.finditer(whole))
        shop = next((s for s in senders if not _CARRIER_NAMES.fullmatch(s) and not _has_digits(s)), "")
        shop = listed_name(shop)
    else:
        shop = shop_name(mail.sender, _VIA.sub("", mail.display))
    sent = mail.when.date() if mail.when else date.today()
    return Reading(
        stage=stage,
        carrier=carrier,
        from_carrier=bool(sender_carrier),
        shop=shop,
        order=orders[0] if orders else "",
        expected=expected_in(whole[:6000], sent),
        candidates=list(dict.fromkeys(candidates))[:24],
        track_url=track_url,
        order_url="" if sender_carrier else _order_url(mail, orders[0] if orders else ""),
    )


__all__ = ["Candidate", "Mail", "Reading", "known_shop", "open_mail", "read_mail", "worth_opening"]
