"""Read a mailbox over IMAP, read-only. Call it outside the event loop."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import imaplib
import re
import ssl

from .parse import Mail, open_mail, worth_opening
from .senders import carrier_of, known_shop

TIMEOUT = 40
MAX_SIZE = 1_500_000
BATCH = 100
MAX_OPENED = 60

_UID = re.compile(rb"UID (\d+)")
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
# (\HasNoChildren \Trash) "/" "[Gmail]/Trash"
_LISTED = re.compile(rb'\((?P<flags>[^)]*)\) (?:"(?:\\.|[^"\\])*"|NIL) (?P<name>.+)', re.S)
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
    cursor: dict[str, int]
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
    return sorted((name for name, _ in _listed(client)), key=lambda name: (name.upper() != "INBOX", name.casefold()))


def check(account: Account) -> None:
    """Check the connection and the folders."""
    client = _login(account)
    try:
        for folder in account.folders:
            try:
                _select(client, folder)
            except MailFolderError:
                raise MailFolderError(folder, _folders(client)) from None
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(str(err)) from err
    finally:
        _close(client)


def scan(account: Account, cursors: dict[str, dict[str, int]], since: date) -> dict[str, Scan]:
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
        found = set()
        for thread in threads:
            status, data = client.uid("SEARCH", f"X-GM-THRID {thread}")
            if status != "OK":
                raise MailError(f"SEARCH {trash}")
            if data and data[0]:
                found.add(thread)
        return found
    except (OSError, imaplib.IMAP4.error) as err:
        raise MailError(str(err)) from err
    finally:
        _close(client)


def _scan(client: imaplib.IMAP4_SSL, folder: str, cursor: dict[str, int], since: date) -> Scan:
    validity = _select(client, folder)
    last = cursor.get("uid", 0) if cursor.get("validity") == validity else 0
    day = f"{since.day:02d}-{_MONTHS[since.month - 1]}-{since.year}"
    query = f"UID {last + 1}:*" if last else f"SINCE {day}"
    status, data = client.uid("SEARCH", query)
    if status != "OK":
        raise MailError(f"SEARCH {folder}")
    # "n:*" always returns the last mail, even when already read.
    uids = sorted(u for u in map(int, (data[0] or b"").split()) if u > last)

    gmail = "X-GM-EXT-1" in client.capabilities
    mails: list[Mail] = []
    skipped: list[Mail] = []
    for start in range(0, len(uids), BATCH):
        batch = uids[start : start + BATCH]
        wanted, left = _wanted(client, batch)
        skipped += left
        for uid in wanted:
            _, body = client.uid("FETCH", str(uid), "(X-GM-THRID BODY.PEEK[])" if gmail else "(BODY.PEEK[])")
            raw = next((part[1] for part in body or [] if isinstance(part, tuple)), None)
            if raw:
                mail = open_mail(raw)
                # Around the content, never in it: a mail could pretend to be another one.
                around = b" ".join(part[0] if isinstance(part, tuple) else part or b"" for part in body)
                if gmail and (thread := _THREAD.search(around)):
                    mail.thread = thread[1].decode()
                mails.append(mail)
        last = batch[-1]
        if len(mails) >= MAX_OPENED and start + BATCH < len(uids):
            return Scan(mails, {"validity": validity, "uid": last}, more=True, skipped=skipped)
    return Scan(mails, {"validity": validity, "uid": last}, skipped=skipped)


def _wanted(client: imaplib.IMAP4_SSL, uids: list[int]) -> tuple[list[int], list[Mail]]:
    """Sort by sender and subject, without downloading the content of other mails: those to open, and those of `skipped`."""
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
        if not uid or (size and int(size[1]) > MAX_SIZE):
            continue
        mail = open_mail(part[1])
        if worth_opening(mail):
            wanted.append(int(uid[1]))
        elif known_shop(mail.sender) or carrier_of(mail.sender):
            skipped.append(mail)
    return sorted(wanted), skipped
