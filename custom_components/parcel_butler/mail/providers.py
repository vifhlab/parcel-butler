"""The mail providers offered by default.

Servers checked in Thunderbird's public database (autoconfig.thunderbird.net), except those marked "doc", which come
from the provider's documentation. Any other IMAP provider goes through "Other".
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Provider:
    """A provider: its server, its domains and how to sign in."""

    name: str
    server: str
    domains: tuple[str, ...] = ()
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
        "Gmail", "imap.gmail.com", ("gmail.com", "googlemail.com"),
        help_url="https://myaccount.google.com/apppasswords",
        mail_url="https://mail.google.com/mail/?authuser={address}#all/thread-f:{thread}",  # even once in the trash, unlike a search
    ),
    "outlook": Provider(
        "Outlook, Hotmail, Live, Microsoft 365", "outlook.office365.com",
        ("outlook.com", "outlook.fr", "hotmail.com", "hotmail.fr", "live.com", "live.fr", "msn.com"), oauth=True,
    ),
    "icloud": Provider(
        "iCloud Mail", "imap.mail.me.com", ("icloud.com", "me.com", "mac.com"), local_part=True,
        help_url="https://account.apple.com/account/manage",
        mail_url="message:%3C{message_id}%3E",  # the website has no such address
    ),
    "yahoo": Provider(
        "Yahoo Mail", "imap.mail.yahoo.com", ("yahoo.com", "yahoo.fr", "ymail.com", "rocketmail.com"),
        help_url="https://login.yahoo.com/account/security",
    ),
    "orange": Provider("Orange, Wanadoo", "imap.orange.fr", ("orange.fr", "wanadoo.fr")),
    "free": Provider("Free", "imap.free.fr", ("free.fr",), local_part=True),
    "sfr": Provider("SFR, Neuf", "imap.sfr.fr", ("sfr.fr", "neuf.fr", "cegetel.net", "club-internet.fr")),
    "bouygues": Provider("Bouygues Telecom (bbox)", "imap.bbox.fr", ("bbox.fr",)),  # doc
    "laposte": Provider("La Poste (laposte.net)", "imap.laposte.net", ("laposte.net",), local_part=True),
    "ovh": Provider("OVHcloud", "ssl0.ovh.net"),
    "infomaniak": Provider("Infomaniak", "mail.infomaniak.com", ("ik.me", "infomaniak.com")),  # doc
    "aol": Provider(
        "AOL", "imap.aol.com", ("aol.com", "aol.fr"), help_url="https://login.aol.com/account/security"
    ),
    "gmx": Provider("GMX", "imap.gmx.com", ("gmx.com", "gmx.fr")),
    "gmx_net": Provider("GMX (Germany)", "imap.gmx.net", ("gmx.net", "gmx.de", "gmx.at", "gmx.ch")),
    "mailcom": Provider("mail.com", "imap.mail.com", ("mail.com",)),
    "webde": Provider("WEB.DE", "imap.web.de", ("web.de",), local_part=True),
    "tonline": Provider("T-Online", "secureimap.t-online.de", ("t-online.de",)),
    "libero": Provider("Libero", "imapmail.libero.it", ("libero.it",)),
    "zoho": Provider("Zoho Mail", "imap.zoho.com", ("zoho.com",)),
    "fastmail": Provider(
        "Fastmail", "imap.fastmail.com", ("fastmail.com", "fastmail.fm"),
        help_url="https://app.fastmail.com/settings/security",
        mail_url="https://app.fastmail.com/mail/search:msgid:%3C{message_id}%3E",
    ),  # doc
    "yandex": Provider("Yandex", "imap.yandex.com", ("yandex.com", "yandex.ru")),
    "mailru": Provider("Mail.ru", "imap.mail.ru", ("mail.ru", "inbox.ru", "list.ru", "bk.ru")),
    "qq": Provider("QQ Mail", "imap.qq.com", ("qq.com", "foxmail.com")),
    "custom": Provider("Other (IMAP)", ""),
}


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
