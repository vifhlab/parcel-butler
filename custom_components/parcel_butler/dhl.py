"""DHL's own tracking page, opened in the browser app when DHL refuses the engine.

The page asks DHL about the parcel by itself, as for any visitor. Once DHL has accepted, its answer is read in the page.
Nothing is solved or worked around: if DHL refuses the page too, the parcel stays without tracking.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime
import json
import re
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import DELIVERED, EXCEPTION, FAILED, OUT_FOR_DELIVERY, READY, REGISTERED, RETURNED
from .engine import EngineError, NotFound

CARRIER = "dhl"
_PAGE = "https://www.dhl.de/{language}/privatkunden/dhl-sendungsverfolgung.html?{query}"
_ANSWER = "/int-verfolgen/data/search"
# What the page itself does: DHL gives it a token, which goes with the question.
_AGAIN = """(async () => {
    const { verfolgenCsrfToken: token, initialWG: group } = await (await fetch("/int-verfolgen/data/config?domain=de&language=en")).json();
    const headers = { "verfolgen-CSRF-token": String(token), "verfolgen-wg": String(group ?? 0) };
    const answer = await fetch(%s, { headers });
    return { status: answer.status, body: await answer.text() };
})()"""
_PAGE_SECONDS = 45
_WAIT_SECONDS = 20

# What DHL writes, in English or in German. The first line that fits wins; anything else is a parcel on its way.
_STAGES = tuple(
    (re.compile(pattern, re.I), stage)
    for pattern, stage in (
        (r"will be .*(deliver|pick)|shortly|in kürze|wird .*(zugestellt|vorbereitet)", "in_transit"),
        (r"return(ed)? to (the )?sender|zurück an den absender|an den absender zurück|zurückgesandt", EXCEPTION),
        (r"(not|unable to) be delivered|delivery (was )?not possible|unsuccessful"
         r"|nicht (zugestellt|möglich)|erfolglos", FAILED),
        (r"(ready|available) for (pick-?up|collection)|can be (picked up|collected)|abholbereit|zur abholung bereit", READY),
        (r"loaded onto the delivery vehicle|out for delivery|in das zustellfahrzeug geladen|in zustellung", OUT_FOR_DELIVERY),
        (r"(cleared|released|completed).*customs|customs.*(cleared|released|completed)|verzollung.*abgeschlossen", "in_transit"),
        (r"\bcustoms\b|\bzoll\b|verzollung", "customs"),
        (r"electronically|instruction data|elektronisch", REGISTERED),
    )
)


def _stage(text: str) -> str:
    return next((stage for pattern, stage in _STAGES if pattern.search(text)), "in_transit")


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return " ".join(re.sub(r"<[^>]*>", "", value).split()) if isinstance(value, str) else ""


def _time(value: Any) -> str | None:
    try:
        when = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return value if when.tzinfo else None


def parse(answer: Any, number: str) -> dict[str, Any]:
    """DHL's answer, in the shape of the engine's. The recipient's name and address are left out."""
    found = [
        s for s in _dict(answer).get("sendungen") or [] if isinstance(s, dict) and number in (
            s.get("id"), _dict(s.get("sendungsinfo")).get("gesuchteSendungsnummer"),
            _dict(_dict(s.get("sendungsdetails")).get("sendungsnummern")).get("sendungsnummer"),
        )
    ]
    if len(found) != 1:
        raise EngineError("browser_answer")
    shipment, details = found[0], _dict(found[0].get("sendungsdetails"))
    course = _dict(details.get("sendungsverlauf"))
    events = [
        {"time": _time(e.get("datum")), "description": _text(e.get("status")), "location": _text(e.get("ort"))}
        for e in course.get("events") or [] if isinstance(e, dict) and _text(e.get("status"))
    ]
    if not events:
        if shipment.get("plzBenoetigt") is True:
            raise EngineError("browser_postcode")
        raise NotFound("not_found")
    for event in events:
        event["stage"] = _stage(event["description"])
    events.sort(key=lambda e: datetime.fromisoformat(e["time"]).timestamp() if e["time"] else 0, reverse=True)
    stage = events[0]["stage"]
    # DHL also calls "delivered" a parcel it handed over to customs.
    if details.get("istZugestellt") is True and stage != "customs":
        stage = events[0]["stage"] = RETURNED if details.get("ruecksendung") is True else DELIVERED
    window = _dict(details.get("zustellung"))
    expected = _text(window.get("zustellzeitfensterBis")) or _text(window.get("zustellzeitfensterVon"))
    return {
        "carrier": CARRIER,
        "result": {
            "current_stage": stage,
            "last_status_text": _text(course.get("status")) or events[0]["description"],
            "last_update": events[0]["time"],
            "expected_delivery": expected[:10] or None,
            "events": events,
        },
    }


async def _ask(session: ClientSession, method: str, address: str, /, **body: Any) -> dict[str, Any]:
    try:
        async with session.request(
            method, address, json=body or None, timeout=ClientTimeout(total=_PAGE_SECONDS + _WAIT_SECONDS)
        ) as response:
            data = _dict(await response.json(content_type=None))
    except (ClientError, TimeoutError, ValueError) as err:
        raise EngineError("browser_unreachable") from err
    if response.status >= 400 or data.get("error"):
        raise EngineError("browser_page")
    return data


async def track(session: ClientSession, browser_url: str, number: str, language: str) -> dict[str, Any]:
    """Open the page of this parcel. The reasons of a failure start with "browser_", to tell them from the engine's."""
    number = re.sub(r"[\s.-]", "", number).upper()
    page = _PAGE.format(language="de" if language.startswith("de") else "en", query=urlencode({"piececode": number}))
    tab = f"parcel-butler-{uuid4().hex}"
    await _ask(session, "POST", f"{browser_url}/sessions", id=tab, keepPage=True)
    try:
        opened = await _ask(
            session, "POST", f"{browser_url}/scrape", sessionId=tab, url=page, skipHttp=True, maxTier=3,
            maxTimeout=_PAGE_SECONDS * 1000, solveEmbeddedCaptchas=False, captureResponses=[_ANSWER],
            settleTimeout=_WAIT_SECONDS * 1000,
        )
        answers = [a for a in opened.get("capturedResponses") or [] if isinstance(a, dict)]
        if not answers:
            raise EngineError("browser_silent")
        if not (accepted := [a for a in answers if a.get("status") == 200]):
            raise EngineError("browser_refused")
        # The browser does not hand over a compressed answer. DHL has just accepted the page: it asks the same again.
        asked = _AGAIN % json.dumps(str(accepted[-1].get("url")))
        again = _dict((await _ask(
            session, "POST", f"{browser_url}/sessions/{tab}/eval", expression=asked, maxTimeout=_WAIT_SECONDS * 1000,
        )).get("value"))
    finally:
        with suppress(EngineError):
            await _ask(session, "DELETE", f"{browser_url}/sessions/{tab}")
    if again.get("status") != 200:
        raise EngineError("browser_refused")
    try:
        answer = json.loads(again.get("body") or "")
    except (TypeError, ValueError) as err:
        raise EngineError("browser_answer") from err
    return parse(answer, number)
