"""The mail providers offered by default.

Servers checked in Thunderbird's public database (autoconfig.thunderbird.net), except those marked "doc", which come
from the provider's documentation. Any other IMAP provider goes through "Other".
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Provider:
    """A provider: its server, its countries and how to sign in."""

    name: str
    server: str
    countries: tuple[str, ...] = ()
    """Where it is mostly used. Empty: anywhere."""
    oauth: bool = False
    local_part: bool = False
    """The username is the part before the @."""
    help_url: str = ""
    """Where to create the app password."""
    mail_url: str = ""
    """Opens a mail from its Message-ID, or from its conversation at Gmail, on the provider's site or in Apple's Mail app (message:).

    Only addresses that lead to that very mail: no search by subject or sender."""


PROVIDERS: dict[str, Provider] = {
    "gmail": Provider(
        "Gmail", "imap.gmail.com", help_url="https://myaccount.google.com/apppasswords",
        mail_url="https://mail.google.com/mail/?authuser={address}#all/thread-f:{thread}",  # even once in the trash, unlike a search
    ),
    "outlook": Provider("Outlook, Hotmail, Live, Microsoft 365", "outlook.office365.com", oauth=True),
    "icloud": Provider(
        "iCloud Mail", "imap.mail.me.com", local_part=True, help_url="https://account.apple.com/account/manage",
        mail_url="message:%3C{message_id}%3E",  # the website has no such address
    ),
    "yahoo": Provider("Yahoo Mail", "imap.mail.yahoo.com", help_url="https://login.yahoo.com/account/security"),
    "aol": Provider("AOL", "imap.aol.com", help_url="https://login.aol.com/account/security"),
    "fastmail": Provider(
        "Fastmail", "imap.fastmail.com", help_url="https://app.fastmail.com/settings/security",
        mail_url="https://app.fastmail.com/mail/search:msgid:%3C{message_id}%3E",
    ),  # doc
    "gmx": Provider("GMX", "imap.gmx.com"),
    "mailcom": Provider("mail.com", "imap.mail.com"),
    "zoho": Provider("Zoho Mail (zoho.com)", "imap.zoho.com"),
    "zoho_eu": Provider("Zoho Mail (zoho.eu)", "imap.zoho.eu"),
    "ionos": Provider("IONOS", "imap.ionos.com"),  # doc
    "ovh": Provider("OVHcloud", "ssl0.ovh.net"),
    "gandi": Provider("Gandi", "mail.gandi.net"),
    # By country
    "a1": Provider("A1", "securemail.a1.net", ("AT",)),
    "att": Provider("AT&T", "imap.mail.att.net", ("US",)),
    "bell": Provider("Bell, Sympatico", "imap.bell.net", ("CA",)),
    "bluewin": Provider("Bluewin (Swisscom)", "imaps.bluewin.ch", ("CH",)),
    "bol_br": Provider("BOL (bol.com.br)", "imap.bol.com.br", ("BR",), local_part=True),
    "bouygues": Provider("Bouygues Telecom (bbox)", "imap.bbox.fr", ("FR",)),  # doc
    "bt": Provider("BT", "mail.btinternet.com", ("GB",)),
    "daum": Provider("Daum", "imap.daum.net", ("KR",)),
    "free": Provider("Free", "imap.free.fr", ("FR",), local_part=True),
    "gmx_net": Provider("GMX (gmx.de, gmx.net, gmx.at, gmx.ch)", "imap.gmx.net", ("DE", "AT", "CH")),
    "infomaniak": Provider("Infomaniak", "mail.infomaniak.com", ("CH",)),  # doc
    "ionos_de": Provider("IONOS (ionos.de)", "imap.ionos.de", ("DE",)),  # teltarif.de/email-adresse
    "kpn": Provider("KPN, Planet, XS4ALL", "imap.kpnmail.nl", ("NL",)),
    "laposte": Provider("La Poste (laposte.net)", "imap.laposte.net", ("FR",), local_part=True),
    "libero": Provider("Libero, Inwind, IOL", "imapmail.libero.it", ("IT",)),
    "mailru": Provider("Mail.ru", "imap.mail.ru", ("RU",)),
    "naver": Provider("Naver", "imap.naver.com", ("KR",)),
    "netease_163": Provider("NetEase 163", "imap.163.com", ("CN",)),
    "netease_126": Provider("NetEase 126", "imap.126.com", ("CN",)),
    "o2_pl": Provider("o2.pl", "poczta.o2.pl", ("PL",), local_part=True),
    "onet": Provider("Onet", "imap.poczta.onet.pl", ("PL",)),
    "orange": Provider("Orange, Wanadoo", "imap.orange.fr", ("FR",)),
    "posteo": Provider("Posteo", "posteo.de", ("DE",)),
    "proximus": Provider("Proximus, Skynet", "imap.proximus.be", ("BE",)),
    "qq": Provider("QQ Mail", "imap.qq.com", ("CN",)),
    "sapo": Provider("SAPO", "imap.sapo.pt", ("PT",)),
    "seznam": Provider("Seznam", "imap.seznam.cz", ("CZ",)),
    "sfr": Provider("SFR, Neuf", "imap.sfr.fr", ("FR",)),
    "sky": Provider("Sky", "imap.tools.sky.com", ("GB", "IE")),
    "strato": Provider("STRATO", "imap.strato.de", ("DE",)),
    "tonline": Provider("T-Online", "secureimap.t-online.de", ("DE",)),
    "telstra": Provider("Telstra, BigPond", "imap.telstra.com", ("AU",)),
    "tiscali": Provider("Tiscali", "imap.tiscali.it", ("IT",)),
    "uol": Provider("UOL", "imap.uol.com.br", ("BR",), local_part=True),
    "virgilio": Provider("Virgilio", "in.virgilio.it", ("IT",)),
    "virginmedia": Provider("Virgin Media", "imap.virginmedia.com", ("GB",)),
    "vodafone_de": Provider("Vodafone, Arcor (vodafone.de, arcor.de)", "imap.vodafonemail.de", ("DE",)),
    "webde": Provider("WEB.DE", "imap.web.de", ("DE",), local_part=True),
    "wp": Provider("Wirtualna Polska (wp.pl)", "imap.wp.pl", ("PL",), local_part=True),
    "xtra": Provider("Xtra (Spark)", "imap.xtra.co.nz", ("NZ",)),
    "yandex": Provider("Yandex", "imap.yandex.com", ("RU",)),
    "ziggo": Provider("Ziggo", "imap.ziggo.nl", ("NL",)),
    "custom": Provider("IMAP", ""),
}
_FIRST = ("gmail", "outlook", "icloud", "yahoo")


def listed_for(country: str | None) -> list[str]:
    """The providers in the order to show: the largest, those of this country, the ones for anywhere, then the rest."""
    def rank(key: str) -> int:
        countries = PROVIDERS[key].countries
        return 0 if key in _FIRST else 4 if key == "custom" else 1 if country in countries else 3 if countries else 2

    return sorted(PROVIDERS, key=rank)


def usernames(provider: str, address: str) -> list[str]:
    """Usernames to try, most likely first."""
    local = address.split("@")[0]
    if PROVIDERS[provider].local_part:
        return list(dict.fromkeys((local, address)))
    return [address]


def mail_url(provider: str, address: str, message_id: str, thread: str = "") -> str:
    """The address that opens this mail, empty if the provider has none or if what it needs is not known."""
    template = PROVIDERS[provider].mail_url
    plain = message_id.strip().strip("<>")
    if not template or not (thread if "{thread}" in template else plain):
        return ""
    return template.format(address=quote(address, safe=""), message_id=quote(plain, safe=""), thread=thread)
