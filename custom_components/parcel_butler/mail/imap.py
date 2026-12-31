"""Read a mailbox over IMAP, read-only. Call it outside the event loop."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import imaplib
import logging
import re
import ssl
from typing import Any

from .parse import Mail, open_mail, worth_opening
from .pictures import attaches_photo
from .senders import carrier_of, known_shop

_LOGGER = logging.getLogger(__name__)

TIMEOUT = 40
MAX_SIZE = 1_500_000  # of a larger mail, only the start is read: the text comes before the attachments
MAX_SIZE_WITH_PHOTO = 12_000_000  # for those who attach the photo of the delivery, which has to be whole
MAX_TRIES = 5  # for a mail that the server refuses to give
THREADS = 40  # looked for in one request
BATCH = 100
MAX_OPENED = 60

_UID = re.compile(rb"UID (\d+)")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
# (\HasNoChildren \Trash) "/" "[Gmail]/Trash"
_LISTED = re.compile(rb'\((?P<flags>[^)]*)\) (?:"(?:\\.|[^"\\])*"|NIL) (?P<name>.+)', re.S)
# Refused for now, and not because of the password (RFC 5530, and what Gmail and others write).
_BUSY = re.compile(r"\[(?:UNAVAILABLE|INUSE|LIMIT|SERVERBUG)\]|too many (?:\w+ ){0,2}connections|try again later|temporar", re.I)
_REFUSED = re.compile(r"\[(?:AUTHENTICATIONFAILED|AUTHORIZATIONFAILED|EXPIRED)\]", re.I)
_THREAD = re.compile(rb"X-GM-THRID (\d+)")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class MailError(Exception):
    """The mailbox could not be read."""


class MailAuthError(MailError):
    """Username, password or token refused."""


class MailFolderError(MailError):
    """The folder does not exist. Many servers translate folder names, so it comes with the ones that exist."""

    def __init__(self, folder: str, available: list[str] | None = None) -> None:
        super().__init__(folder)
        self.folder = folder
        self.available = available or []


@dataclass
class Account:
    server: str
    port: int
    usernames: list[str]
    password: str = ""
    access_token: str = ""
    folders: list[str] = field(default_factory=lambda: ["INBOX"])


@dataclass
class Scan:
    """The mails to read in a folder, and where to resume next time."""

    mails: list[Mail]
    cursor: dict[str, Any]
    more: bool = False
    skipped: list[Mail] = field(default_factory=list)
    """The headers of the mails of known shops and carriers that were not opened. Those of anyone else are not kept."""


def _connect(account: Account) -> imaplib.IMAP4_SSL:
    try:
        return imaplib.IMAP4_SSL(
            account.server, account.port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT
        )
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(f"{account.server}: {err}") from err


def _login(account: Account) -> imaplib.IMAP4_SSL:
    error: Exception | None = None
    for username in account.usernames:
        client = _connect(account)
        try:
            if account.access_token:
                auth = f"user={username}\x01auth=Bearer {account.access_token}\x01\x01".encode()
                sent = False

                def answer(_: bytes, auth: bytes = auth) -> bytes:
                    # After a refusal, the server sends its reason and waits for an empty answer.
                    nonlocal sent
                    if sent:
                        return b""
                    sent = True
                    return auth

                client.authenticate("XOAUTH2", answer)
            else:
                client.login(username, account.password)
            return client
        except imaplib.IMAP4.abort as err:
            _close(client)
            raise MailError(str(err)) from err
        except (imaplib.IMAP4.error, UnicodeEncodeError) as err:
            error = err
            _close(client)
            if _BUSY.search(str(err)) and not _REFUSED.search(str(err)):
                raise MailError(str(err)) from err
        except OSError as err:
            _close(client)
            raise MailError(str(err)) from err
    raise MailAuthError(str(error))


def _close(client: imaplib.IMAP4_SSL) -> None:
    try:
        client.logout()
    except (OSError, imaplib.IMAP4.error):
        pass


def _select(client: imaplib.IMAP4_SSL, folder: str) -> int:
    """Open a folder read-only: no mail is marked as read. Returns its UIDVALIDITY."""
    encoded = _utf7(folder).replace("\\", "\\\\").replace('"', '\\"')
    status, _ = client.select(f'"{encoded}"', readonly=True)
    if status != "OK":
        raise MailFolderError(folder)
    _, data = client.response("UIDVALIDITY")
    return int(data[0]) if data and data[0] else 0


def _utf7(name: str) -> str:
    """Folder names with accents are written in modified UTF-7 (RFC 3501)."""
    out, extra = [], ""

    def flush() -> None:
        nonlocal extra
        if extra:
            out.append("&" + extra.encode("utf-7").decode()[1:].rstrip("-").replace("/", ",") + "-")
            extra = ""

    for char in name:
        if " " <= char <= "~":
            flush()
            out.append("&-" if char == "&" else char)
        else:
            extra += char
    flush()
    return "".join(out)


def _plain(name: str) -> str:
    """The reverse of _utf7."""

    def decode(match: re.Match[str]) -> str:
        return ("+" + match[1].replace(",", "/") + "-").encode().decode("utf-7") if match[1] else "&"

    return re.sub(r"&([^-]*)-", decode, name)


def _listed(client: imaplib.IMAP4_SSL) -> list[tuple[str, bytes]]:
    """The folders that can be read, as the user sees them, with their flags in lower case."""
    status, lines = client.list()
    folders = []
    for line in lines if status == "OK" else []:
        # A name with special characters may come apart from the rest of its line.
        listed = _LISTED.match(line[0] if isinstance(line, tuple) else line or b"")
        if not listed or b"\\noselect" in listed["flags"].lower():
            continue
        name = line[1] if isinstance(line, tuple) else listed["name"].strip()
        if not isinstance(line, tuple) and name.startswith(b'"'):
            name = re.sub(rb"\\(.)", rb"\1", name[1:-1])
        try:
            folders.append((_plain(name.decode()), listed["flags"].lower()))
        except UnicodeDecodeError:
            continue
    return folders


def _folders(client: imaplib.IMAP4_SSL) -> list[str]:
    """INBOX first: every server has it (RFC 3501), whatever its case and even when it is not listed."""
    others = {name for name, _ in _listed(client) if name.upper() != "INBOX"}
    return ["INBOX", *sorted(others, key=lambda name: (name.casefold(), name))]


def check(account: Account) -> list[str]:
    """Check the connection and the folders to read. Returns all those of the mailbox."""
    client = _login(account)
    try:
        for folder in account.folders:
            try:
                _select(client, folder)
            except MailFolderError:
                raise MailFolderError(folder, _folders(client)) from None
        return _folders(client)
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(str(err)) from err
    finally:
        _close(client)


def scan(account: Account, cursors: dict[str, dict[str, Any]], since: date) -> dict[str, Scan]:
    """The new mails of each folder that may be about a parcel."""
    client = _login(account)
    try:
        return {folder: _scan(client, folder, cursors.get(folder, {}), since) for folder in account.folders}
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(str(err)) from err
    finally:
        _close(client)


def trashed(account: Account, threads: set[str]) -> set[str] | None:
    """Which of these Gmail conversations are in the trash. None if it cannot be told."""
    client = _login(account)
    try:
        trash = next((name for name, flags in _listed(client) if b"\\trash" in flags.split()), None)
        if trash is None or "X-GM-EXT-1" not in client.capabilities:
            return None
        _select(client, trash)
        found: set[str] = set()
        wanted = sorted(threads)
        for part in (wanted[n : n + THREADS] for n in range(0, len(wanted), THREADS)):
            query = "OR " * (len(part) - 1) + " ".join(f"X-GM-THRID {thread}" for thread in part)
            status, data = client.uid("SEARCH", query)
            if status != "OK":
                raise MailError(f"SEARCH {trash}")
            if not (uids := (data[0] or b"").split() if data else []):
                continue
            status, data = client.uid("FETCH", b",".join(uids).decode(), "(X-GM-THRID)")
            if status != "OK":
                raise MailError(f"FETCH {trash}")
            found |= {thread[1].decode() for line in data if isinstance(line, bytes) and (thread := _THREAD.search(line))}
        return found & threads
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(str(err)) from err
    finally:
        _close(client)


def _scan(client: imaplib.IMAP4_SSL, folder: str, cursor: dict[str, Any], since: date) -> Scan:
    validity = _select(client, folder)
    if cursor.get("validity") != validity:
        cursor = {}
    last = cursor.get("uid", 0)
    # The mails that the server refused to give, and how many times.
    refused = {int(uid): tries for uid, tries in cursor.get("refused", {}).items()}
    day = f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"
    query = f"UID {last + 1}:*" if last else f"SINCE {day}"
    status, data = client.uid("SEARCH", query)
    if status != "OK":
        raise MailError(f"SEARCH {folder}")
    # "n:*" always returns the last mail, even when already read.
    uids = sorted({*refused, *(u for u in map(int, (data[0] or b"").split()) if u > last)})

    gmail = "X-GM-EXT-1" in client.capabilities
    mails: list[Mail] = []
    skipped: list[Mail] = []
    for start in range(0, len(uids), BATCH):
        batch = uids[start : start + BATCH]
        wanted, left = _wanted(client, batch)
        skipped += left
        there = {uid for uid, *_ in wanted}
        refused = {uid: tries for uid, tries in refused.items() if uid in there or uid not in batch}
        for uid, headers, whole in wanted:
            content = "BODY.PEEK[]" if whole else f"BODY.PEEK[]<0.{MAX_SIZE}>"
            status, body = client.uid("FETCH", str(uid), f"(X-GM-THRID {content})" if gmail else f"({content})")
            tries = refused.pop(uid, 0) + 1
            if status != "OK":
                if tries < MAX_TRIES:
                    refused[uid] = tries
                else:
                    headers.unread = "unreadable"
                    skipped.append(headers)
                continue
            raw = next((part[1] for part in body or [] if isinstance(part, tuple)), None)
            if raw:
                if not (mail := _open(raw)):
                    headers.unread = "unreadable"
                    skipped.append(headers)
                    continue
                # Around the content, never in it: a mail could pretend to be another one.
                around = b" ".join(part[0] if isinstance(part, tuple) else part or b"" for part in body)
                if gmail and (thread := _THREAD.search(around)):
                    mail.thread = thread[1].decode()
                if not whole:
                    mail.attached = {}  # maybe cut
                mails.append(mail)
        last = max(last, batch[-1])
        if len(mails) >= MAX_OPENED and start + BATCH < len(uids):
            return Scan(mails, _resume(validity, last, refused), more=True, skipped=skipped)
    return Scan(mails, _resume(validity, last, refused), skipped=skipped)


def _resume(validity: int, last: int, refused: dict[int, int]) -> dict[str, Any]:
    return {"validity": validity, "uid": last, **({"refused": {str(u): tries for u, tries in refused.items()}} if refused else {})}


def _open(raw: bytes) -> Mail | None:
    """None: it cannot be read, which must not stop the reading of the others."""
    try:
        return open_mail(raw)
    except Exception as err:
        _LOGGER.warning("A mail could not be read: %s", type(err).__name__)
        _LOGGER.debug("The mail that could not be read", exc_info=True)
        return None


def _wanted(client: imaplib.IMAP4_SSL, uids: list[int]) -> tuple[list[tuple[int, Mail, bool]], list[Mail]]:
    """Sort by sender and subject, without downloading the content of other mails: those to open, and those of `skipped`.

    Those to open come with their headers, and whether they are small enough to be read whole.
    """
    status, data = client.uid(
        "FETCH", ",".join(map(str, uids)), "(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])"
    )
    if status != "OK":
        raise MailError("FETCH")
    wanted, skipped = [], []
    for index, part in enumerate(data):
        if not isinstance(part, tuple):
            continue
        # Some servers give the UID after the content.
        after = data[index + 1] if index + 1 < len(data) and isinstance(data[index + 1], bytes) else b""
        uid, size = _UID.search(part[0]) or _UID.search(after), _SIZE.search(part[0]) or _SIZE.search(after)
        if not uid or not (mail := _open(part[1])):
            continue
        if worth_opening(mail):
            most = MAX_SIZE_WITH_PHOTO if attaches_photo(mail.sender) else MAX_SIZE
            wanted.append((int(uid[1]), mail, not size or int(size[1]) <= most))
        elif known_shop(mail.sender) or carrier_of(mail.sender):
            skipped.append(mail)
    return sorted(wanted, key=lambda one: one[0]), skipped
