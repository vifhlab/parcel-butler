"""Opens the card in Chromium, with a stand-in for Home Assistant, and measures how much of its code was run.

Kept out of tests/: these need a browser, and not Home Assistant.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from playwright.sync_api import Page, sync_playwright
import pytest

CARD = Path(__file__).parent.parent / "custom_components/parcel_butler/www/parcel-butler-card.js"
SOURCE = CARD.read_text("utf-8")
SITE = "http://homeassistant.test"
NOW = "2026-12-30T10:00:00+01:00"  # a Wednesday
# Under this share of the code of the card, its tests fail. Its texts and its style do not count.
AT_LEAST = 95

# What Home Assistant gives to a card. `calls` keeps what the card asked it, `refuse` is the error it answers.
STAND_IN = """
window.calls = [];
window.refuse = null;
window.carriers = [{id: "ups", name: "UPS"}, {id: "la-poste", name: "La Poste"}];
window.photo = null;
window.user = {is_admin: true};
window.sources = ["mailbox"];
window.linksAsked = 0;
window.linksFail = false;
window.links = {};
window.missing = undefined;
window.rereading = false;
window.give = (parcels, language) => {
  const states = {}, entities = {};
  for (const [key, list] of Object.entries(parcels)) {
    // What the mails give is not in the states: the card asks for it.
    const told = list.map(({subject, mail_url, mail_trashed, order_url, url, ...rest}) => {
      links[rest.id] = {subject, mail_url, mail_trashed, order_url, url};
      return rest;
    });
    const apps = key === "in_progress" && missing ? {missing_apps: missing} : {};
    states[`sensor.${key}`] = {state: String(list.length), attributes: {parcels: told, ...apps, ...(key === "in_progress" ? {rereading} : {})}};
    entities[`sensor.${key}`] = {platform: "parcel_butler", translation_key: key};
  }
  for (const key of sources) entities[`sensor.${key}`] = {platform: "parcel_butler", translation_key: key};
  document.querySelector("#it").hass = {
    states, entities, user, language, locale: {language},
    localize: (key) => key,
    callService: async (domain, service, data) => {
      calls.push([`${domain}.${service}`, data]);
      if (refuse) throw refuse;
    },
    callWS: async (message) => {
      if (message.type === "parcel_butler/links") {
        linksAsked++;
        if (linksFail) throw new Error("not connected");
        return structuredClone(links);
      }
      calls.push([message.type]);
      return carriers;
    },
    fetchWithAuth: async (url) => { calls.push([url]); return new Response(photo, {status: photo ? 200 : 404}); },
    loadBackendTranslation: async () => (key, values) =>
      key.endsWith(".unknown_carrier.message") ? `Transporteur inconnu : ${values.name}` : "",
  };
};
null;
"""

_ran: dict[tuple[int, int], int] = {}


class Card:
    """The card on a page, as a user sees it."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self._language = "fr"

    def show(
        self, *active: dict[str, Any], delivered: list[dict] | None = None, problems: list[dict] | None = None,
        language: str = "fr", config: dict[str, Any] | None = None,
    ) -> Card:
        """The first time, puts the card on the page. Then, gives it a new list."""
        if not self.page.locator("#it").count():
            self.page.evaluate(
                """config => {
                    const card = document.createElement("parcel-butler-card");
                    card.id = "it";
                    card.setConfig(config);
                    document.body.append(card);
                }""", config or {},
            )
        self.give({"in_progress": active, "delivered": delivered or [], "problems": problems or []}, language)
        return self

    def give(self, lists: dict[str, Any], language: str = "fr") -> None:
        self.page.evaluate("([lists, language]) => give(lists, language)", [lists, language])

    def open(self, name: str):
        """Unfolds a parcel, and returns it."""
        self.page.locator("button.row", has_text=name).click()
        return self.page.locator(".parcel", has_text=name)

    @property
    def calls(self) -> list[list[Any]]:
        return self.page.evaluate("calls")

    def button(self, name: str):
        return self.page.get_by_role("button", name=name, exact=True)


def parcel(ident: str = "p1", **known: Any) -> dict[str, Any]:
    """A parcel with what the card asks for (`Manager.whole`)."""
    return {
        "id": ident, "title": "Une lampe", "name": "", "number": "1Z999AA10123456784", "carrier": "ups", "carrier_name": "UPS",
        "shop": "Boutique", "order": "", "contents": "", "stage": "in_transit", "collected": False, "status": "",
        "expected": None, "expected_from": None, "expected_until": None, "updated": None, "delivered": None, "place": "",
        "pickup_point": "", "pickup_until": None, "pickup_hours": [], "delivery_carrier": None, "delivery_carrier_name": "",
        "delivery_number": "", "charges": None, "action": "", "returning": False, "signature": False, "note": "",
        "stops": None, "photo": False, "needs": "", "choices": [], "error": "", "mailbox": "", "subject": "", "mail_url": "",
        "mail_trashed": False, "url": "", "order_url": "", "sender": "", "events": [], **known,
    }


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        # CHROMIUM: another browser than the one that `playwright install chromium` brings.
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        yield browser
        browser.close()


@pytest.fixture
def new_page(browser):
    """Opens a page that has loaded the card. Any error in the page fails the test."""
    opened, errors = [], []

    def new(**device: Any) -> Page:
        context = browser.new_context(**{"locale": "fr-FR", "timezone_id": "Europe/Paris", **device})
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", errors.append)
        page.clock.install(time=NOW)
        files = {f"{SITE}/": ("text/html", "<!doctype html><html lang=fr><body></body></html>"),
                 f"{SITE}/card.js": ("text/javascript", SOURCE)}

        def answer(route) -> None:
            if route.request.url in files:
                kind, body = files[route.request.url]
                route.fulfill(content_type=f"{kind}; charset=utf-8", body=body)
            else:
                route.abort()  # nothing leaves the tests

        context.route("**/*", answer)
        coverage = context.new_cdp_session(page)
        coverage.send("Profiler.enable")
        coverage.send("Profiler.startPreciseCoverage", {"callCount": True, "detailed": True})
        page.goto(f"{SITE}/")
        page.evaluate(STAND_IN)
        page.add_script_tag(url=f"{SITE}/card.js", type="module")
        page.wait_for_function("!!customElements.get('parcel-butler-card')")
        opened.append((context, coverage))
        return page

    yield new
    for context, coverage in opened:
        _keep(coverage.send("Profiler.takePreciseCoverage")["result"])
        context.close()
    assert not errors


@pytest.fixture
def card(new_page) -> Card:
    return Card(new_page())


def _keep(scripts: list[dict[str, Any]]) -> None:
    """Notes the characters of the card that were run: an inner range replaces what its outer one says."""
    for script in scripts:
        if script["url"] != f"{SITE}/card.js":
            continue
        ran = bytearray(len(SOURCE))
        ranges = [r for function in script["functions"] for r in function["ranges"]]
        for r in sorted(ranges, key=lambda r: (r["startOffset"], -r["endOffset"])):
            start, end = r["startOffset"], r["endOffset"]
            ran[start:end] = (b"\1" if r["count"] else b"\0") * (end - start)
        for at, value in enumerate(ran):
            if value:
                _ran[at] = 1


def _measure() -> tuple[float, list[str]]:
    """The share of the lines of code that were run in full, and the other ones."""
    code, missed, at, skipped = 0, [], 0, ""
    for number, line in enumerate(SOURCE.splitlines(keepends=True), 1):
        text = line.strip()
        if text.startswith("const TEXT = "):
            skipped = "};"
        elif text.startswith("const CSS = "):
            skipped = "`;"
        # A line that only closes something, or a comment, says nothing.
        if not skipped and any(c.isalnum() for c in text) and not text.startswith(("//", "/*", "*")):
            code += 1
            begins = at + len(line) - len(line.lstrip())
            if not all(i in _ran for i in range(begins, begins + len(text))):
                missed.append(str(number))
        if skipped and line.rstrip("\n") == skipped:
            skipped = ""
        at += len(line)
    return 100 * (1 - len(missed) / code), missed


def pytest_terminal_summary(terminalreporter) -> None:
    if _ran:
        share, missed = _measure()
        terminalreporter.write_line(f"Card: {share:.0f} % of its lines run in full. Others: {', '.join(missed) or 'none'}")
        if share < AT_LEAST:
            terminalreporter.write_line(f"At least {AT_LEAST} % is wanted when all the tests run.")


def pytest_sessionfinish(session, exitstatus) -> None:
    # Only when all the tests ran: a chosen few cannot run everything.
    chosen = session.config.option.keyword or any(".py" in arg for arg in session.config.args)
    if exitstatus == 0 and not chosen and _measure()[0] < AT_LEAST:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
