"""Reading a mailbox, with a stand-in for the server. It must stay read-only."""

from datetime import date
import re
import time
from unittest.mock import patch

import pytest

from custom_components.parcel_butler.mail import imap

from .samples import GOOD, photo_mail, raw

MAILS = {1: raw(*GOOD[3][1:5]), 2: raw("Amazon.de <store-news@amazon.de>", "Neue Angebote", "Heute"), 3: raw(*GOOD[4][1:5])}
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
            if "X-GM-THRID" in args[0]:
                return "OK", [b"5" if "X-GM-THRID 11" in args[0] else b""]
            resume = re.match(r"UID (\d+)", args[0])
            uids = [u for u in MAILS if not resume or u >= int(resume[1])] or [max(MAILS)]
            return "OK", [b" ".join(b"%d" % u for u in uids)]
        if args[1] == "(X-GM-THRID)":
            return "OK", [b"1 (X-GM-THRID 11 UID 5)"]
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
    server.log.clear()
    assert imap.trashed(ACCOUNT, {"11", "33"}) == {"11"}
    assert server.log[1:] == ["SEARCH OR X-GM-THRID 11 X-GM-THRID 33", "FETCH 5", "logout"], "one request for all of them"
    assert imap.trashed(ACCOUNT, {"33"}) == set()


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
    found = imap.check(imap.Account("x", 993, ["test"], "right", folders=["Envoyés"]))
    assert found == ["INBOX", "[Gmail]/Corbeille", "Envoyés & reçus", 'Say "hi"']


def test_inbox_is_offered_under_its_own_name(server) -> None:
    """Some servers write it "Inbox", and others leave it out."""
    for lines in ([rb'() "/" Inbox', rb'() "/" Parcels'], [rb'() "/" Parcels']):
        with patch.object(server, "list", return_value=("OK", lines)):
            assert imap.check(imap.Account("x", 993, ["test"], "right")) == ["INBOX", "Parcels"]


def test_a_malformed_folder_list_does_not_freeze() -> None:
    """A line without its closing quote is refused at once, instead of trying every way to read its backslashes."""
    started = time.perf_counter()
    assert imap._LISTED.match(b'() "' + b"\\!" * 24) is None
    assert time.perf_counter() - started < 0.5
    assert imap._LISTED.match(rb'(\HasNoChildren) "\\" "INBOX\\Sent"')["name"] == rb'"INBOX\\Sent"'


@pytest.mark.parametrize("said", ["[UNAVAILABLE] Temporary failure", "[ALERT] Too many simultaneous connections. (Failure)"])
def test_a_busy_server_does_not_blame_the_password(server, said) -> None:
    with patch.object(server, "login", side_effect=imap.imaplib.IMAP4.error(said)), pytest.raises(imap.MailError) as caught:
        imap.check(ACCOUNT)
    assert type(caught.value) is imap.MailError


def test_a_refused_password_stays_refused(server) -> None:
    said = "[AUTHENTICATIONFAILED] Invalid credentials, try again later"
    with patch.object(server, "login", side_effect=imap.imaplib.IMAP4.error(said)), pytest.raises(imap.MailAuthError):
        imap.check(ACCOUNT)


def test_only_the_start_of_a_large_mail_is_read(server) -> None:
    asked = []
    real = server.uid
    with patch.object(imap, "MAX_SIZE", 100), patch.object(server, "uid", side_effect=lambda *a: asked.append(a) or real(*a)):
        scan = imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"]
    assert len(scan.mails) == 2
    assert ("FETCH", "1", "(BODY.PEEK[]<0.100>)") in asked


@pytest.mark.parametrize(("most", "kept"), [(100, {}), (10_000, {"deliveryphoto": b"\xff\xd8\xffphoto"})])
def test_an_attached_photo_is_read_whole_or_not_at_all(server, most, kept) -> None:
    mail = photo_mail("UPS <mcinfo@ups.com>", "Your UPS Package was delivered", b"\xff\xd8\xffphoto", ident="<deliveryPhoto>")
    with patch.dict(MAILS, {1: mail}), patch.object(imap, "MAX_SIZE", 100), patch.object(imap, "MAX_SIZE_WITH_PHOTO", most):
        scan = imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"]
    assert next(m for m in scan.mails if m.subject == "Your UPS Package was delivered").attached == kept


def test_a_mail_that_the_server_refuses_is_asked_again(server) -> None:
    real, refusing = server.uid, True

    def uid(command, *args):
        return ("NO", [b"later"]) if refusing and command == "FETCH" and args[0] == "1" and "HEADER" not in args[1] else real(command, *args)

    with patch.object(server, "uid", side_effect=uid):
        scan = imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"]
        assert (len(scan.mails), scan.cursor) == (1, {"validity": 7, "uid": 3, "refused": {"1": 1}})
        kept = scan.cursor
        for tries in range(2, imap.MAX_TRIES):
            scan = imap.scan(ACCOUNT, {"INBOX": scan.cursor}, date(2026, 1, 5))["INBOX"]
            assert (scan.mails, scan.cursor["refused"]) == ([], {"1": tries})
        scan = imap.scan(ACCOUNT, {"INBOX": scan.cursor}, date(2026, 1, 5))["INBOX"]
        assert (scan.cursor, [m.unread for m in scan.skipped]) == ({"validity": 7, "uid": 3}, ["unreadable"])
        refusing = False
        scan = imap.scan(ACCOUNT, {"INBOX": kept}, date(2026, 1, 5))["INBOX"]
    assert (len(scan.mails), scan.cursor) == (1, {"validity": 7, "uid": 3})


def test_a_mail_that_cannot_be_opened_does_not_hide_the_others(server) -> None:
    real = imap.open_mail

    def broken(content):
        if content == MAILS[1]:
            raise RuntimeError("odd")
        return real(content)

    with patch.object(imap, "open_mail", side_effect=broken):
        scan = imap.scan(ACCOUNT, {}, date(2026, 1, 5))["INBOX"]
    assert (len(scan.mails), scan.cursor["uid"], [m.unread for m in scan.skipped if m.unread]) == (1, 3, ["unreadable"])


@pytest.mark.parametrize("charset", ["undefined", "nothing-known", "a\0b"])
def test_a_charset_that_does_not_exist(charset) -> None:
    mail = imap.open_mail(f"From: a@b.example\nSubject: x\nContent-Type: text/plain; charset=\"{charset}\"\n\nYour parcel".encode())
    assert mail.text == "Your parcel"
