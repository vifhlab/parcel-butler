"""Reading a mailbox, with a stand-in for the server. It must stay read-only."""

from datetime import date
import re
import time
from unittest.mock import patch

import pytest

from custom_components.parcel_butler.mail import imap

from .samples import BAD, GOOD, raw

MAILS = {1: raw(*GOOD[3][1:5]), 2: raw(*BAD[0][1:]), 3: raw(*GOOD[4][1:5])}
ACCOUNT = imap.Account("imap.example.org", 993, ["test@example.org", "test"], "right")


class Server:
    """The few IMAP commands that are used."""

    def __init__(self) -> None:
        self.validity = b"7"
        self.log: list[str] = []
        self.capabilities = ("IMAP4REV1",)

    def login(self, username, password):
        if password != "right" or username != "test":
            raise imap.imaplib.IMAP4.error("no")

    def authenticate(self, mechanism, answer):
        """As imaplib does: each question of the server is given to `answer`."""
        self.log.append(f"{mechanism} {answer(b'').decode()}")
        if "right" not in self.log[-1]:
            assert answer(b'{"status":"400"}') == b"", "the server waits for an empty answer after its reason"
            raise imap.imaplib.IMAP4.error("AUTHENTICATE failed")

    def logout(self):
        self.log.append("logout")

    def select(self, folder, readonly=False):
        assert readonly
        return ("OK" if folder in ('"INBOX"', '"Envoy&AOk-s"', '"[Gmail]/Corbeille"') else "NO"), []

    def list(self):
        return "OK", [
            rb'(\HasChildren \Noselect) "/" "[Gmail]"', rb'(\HasNoChildren \Trash) "/" "[Gmail]/Corbeille"',
            rb'(\HasNoChildren) "/" "Envoy&AOk-s &- re&AOc-us"', rb'(\HasNoChildren) "/" INBOX',
            (rb'(\HasNoChildren) "/" {8}', b'Say "hi"'), b"",
        ]

    def response(self, _):
        return "", [self.validity]

    def uid(self, command, *args):
        self.log.append(f"{command} {args[0]}")
        if command == "SEARCH":
            if thread := re.match(r"X-GM-THRID (\d+)", args[0]):
                return "OK", [b"5" if thread[1] == "11" else b""]
            resume = re.match(r"UID (\d+)", args[0])
            uids = [u for u in MAILS if not resume or u >= int(resume[1])] or [max(MAILS)]
            return "OK", [b" ".join(b"%d" % u for u in uids)]
        assert "PEEK" in args[1]  # or the mails would be marked as read
        out = []
        for uid in map(int, args[0].split(",")):
            data = MAILS[uid]
            if "HEADER" in args[1]:
                data = data.split(b"\n\n")[0] + b"\n\n"
            thread = b"X-GM-THRID %d%d " % (uid, uid) if "X-GM-THRID" in args[1] else b""
            out += [(b"1 (" + thread + b"UID %d RFC822.SIZE %d BODY {1}" % (uid, len(data)), data), b")"]
        return "OK", out


@pytest.fixture
def server():
    fake = Server()
    with patch.object(imap, "_connect", return_value=fake):
        yield fake


def test_scan_then_resume(server) -> None:
    scan = imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"]
    assert server.log[1] == "SEARCH SINCE 05-Jan-2026"
    assert len(scan.mails) == 2
    assert "FETCH 2" not in server.log  # the ordinary mail is never downloaded
    assert (scan.cursor, scan.more) == ({"validity": 7, "uid": 3}, False)
    assert imap.scan(ACCOUNT, {"INBOX": scan.cursor}, date(2026, 1, 5))["INBOX"].mails == []


def test_only_gmail_tells_the_conversation(server) -> None:
    assert {m.thread for m in imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"].mails} == {""}
    server.capabilities += ("X-GM-EXT-1",)
    assert [m.thread for m in imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"].mails] == ["11", "33"]


def test_conversations_in_the_trash(server) -> None:
    assert imap.trashed(ACCOUNT, {"11", "33"}) is None
    server.capabilities += ("X-GM-EXT-1",)
    assert imap.trashed(ACCOUNT, {"11", "33"}) == {"11"}


def test_a_rebuilt_mailbox_is_read_again(server) -> None:
    server.validity = b"8"
    assert len(imap.scan(ACCOUNT, {"INBOX": {"validity": 7, "uid": 3}}, date(2026, 1, 5))["INBOX"].mails) == 2


def test_errors(server) -> None:
    with pytest.raises(imap.MailAuthError):
        imap.check(imap.Account("x", 993, ["test"], "wrong"))
    with pytest.raises(imap.MailFolderError) as error:
        imap.check(imap.Account("x", 993, ["test"], "right", folders=["INBOX", "TRASH"]))
    assert error.value.folder == "TRASH"
    assert error.value.available == ["INBOX", "[Gmail]/Corbeille", "Envoyés & reçus", 'Say "hi"']


def test_sign_in_with_an_access_token(server) -> None:
    """Outlook takes no password."""
    account = imap.Account("x", 993, ["me@example.org"], "", access_token="right")
    imap.check(account)
    assert server.log[0] == "XOAUTH2 user=me@example.org\x01auth=Bearer right\x01\x01"
    with pytest.raises(imap.MailAuthError):
        imap.check(imap.Account("x", 993, ["me@example.org"], "", access_token="old"))


@pytest.mark.parametrize("failure", [imap.imaplib.IMAP4.abort("bye"), OSError("cut")])
@pytest.mark.parametrize("how", [{"password": "right"}, {"password": "", "access_token": "right"}])
def test_cut_during_the_sign_in(server, how, failure) -> None:
    """The mailbox is tried again later: nothing says that the password is wrong."""
    with (
        patch.object(server, "login", side_effect=failure), patch.object(server, "authenticate", side_effect=failure),
        pytest.raises(imap.MailError) as caught,
    ):
        imap.check(imap.Account("x", 993, ["test"], **how))
    assert type(caught.value) is imap.MailError
    assert server.log == ["logout"]


def test_server_out_of_reach() -> None:
    with patch.object(imap.imaplib, "IMAP4_SSL", side_effect=OSError("refused")), pytest.raises(imap.MailError, match="refused"):
        imap.check(ACCOUNT)


def test_folder_with_an_accent(server) -> None:
    imap.check(imap.Account("x", 993, ["test"], "right", folders=["Envoyés"]))


def test_a_malformed_folder_list_does_not_freeze() -> None:
    """A line without its closing quote is refused at once, instead of trying every way to read its backslashes."""
    started = time.perf_counter()
    assert imap._LISTED.match(b'() "' + b"\\!" * 24) is None
    assert time.perf_counter() - started < 0.5
    assert imap._LISTED.match(rb'(\HasNoChildren) "\\" "INBOX\\Sent"')["name"] == rb'"INBOX\\Sent"'
