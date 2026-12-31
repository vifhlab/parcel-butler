"""The photo of the delivery, in the mails of the few that give one.

A mail holds many other pictures: logos, adverts, and tiny ones that tell the sender that it was opened. So a picture only
counts when it is surely the photo: its name in the mail, or its exact address, at the one who sends this mail.
"""

from __future__ import annotations

from base64 import urlsafe_b64decode
from collections.abc import Iterable, Mapping
import json
import re
from urllib.parse import unquote

from .senders import carrier_of, known_shop

# Its name in the mail, or that of the file, in lower case and without extension.
_ATTACHED = {"ups": "deliveryphoto", "fedex": "deliverypicture", "Walmart": "deliveryprooflabel"}
_ADDRESSES = {
    "la-poste": re.compile(r"https://www\.colissimo\.fr/notification/picture/(?P<token>[\w.=%~+-]+)"),
    "evri-uk": re.compile(r"https://api\.hermesworld\.co\.uk/enterprise-tracking-api/v\d+/parcels/[\w:.%-]+/photo\?passkey=[\w-]+"),
    # Three names and no pattern: anyone can open a place of another name at this host.
    "Amazon": re.compile(
        r"https://(?:us-prod-temp\.s3|gb-prod-temp\.s3\.eu-west-1|jp-prod-temp\.s3\.us-west-2)\.amazonaws\.com/imageId-[\w-]+\?[\w&=%.;~+/-]+"
    ),
}


def _sender(address: str) -> str:
    return carrier_of(address) or known_shop(address) or ""


def attaches_photo(address: str) -> bool:
    """Whether the mails of this sender come with the photo itself."""
    return _sender(address) in _ATTACHED


def photo_name(*names: str | None) -> str:
    """The name of a picture in a mail, if one of the senders calls its photos that way."""
    plain = (re.sub(r"\.(?:jpe?g|png)$", "", (name or "").strip(" <>").lower()) for name in names)
    return next((name for name in plain if name in _ATTACHED.values()), "")


def _of_delivery(token: str) -> bool:
    """Colissimo says in the address what the picture is."""
    token = unquote(token).rstrip("=")
    try:
        signed = urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        said = signed.split(".")[1]
        return json.loads(urlsafe_b64decode(said + "=" * (-len(said) % 4)))["documentType"] == "DELIVERY_PHOTO"
    except (ValueError, LookupError, TypeError):
        return False


def photo_in(address: str, attached: Mapping[str, bytes], pictures: Iterable[str]) -> bytes | str:
    """The photo of a mail that says "delivered": itself, or its address. Empty if there is none, or several."""
    sender = _sender(address)
    if name := _ATTACHED.get(sender):
        return attached.get(name, b"")
    if not (known := _ADDRESSES.get(sender)):
        return ""
    found = {
        url for url in pictures
        if (at := known.fullmatch(url)) and ("token" not in known.groupindex or _of_delivery(at["token"]))
    }
    return found.pop() if len(found) == 1 else ""
