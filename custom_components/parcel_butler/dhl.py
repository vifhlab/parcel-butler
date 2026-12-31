"""DHL's own tracking page, opened in the browser app when DHL refuses the engine.

The page asks DHL about the parcel by itself, as for any visitor, and what it then shows is read: DHL is asked nothing
else. Nothing is solved or worked around: if DHL refuses the page too, the parcel stays without tracking.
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

from homeassistant.util import dt as dt_util

from .const import DELIVERED, EXCEPTION, FAILED, IN_TRANSIT, OUT_FOR_DELIVERY, READY, REGISTERED
from .engine import EngineError

CARRIER = "dhl"
_PAGE = "https://www.dhl.de/{language}/privatkunden/dhl-sendungsverfolgung.html?{query}"
_ANSWER = "/int-verfolgen/data/search"
_ZONE = dt_util.get_time_zone("Europe/Berlin")
# The history that the page shows. Its class names change, but each step has its date in a <time>. What goes with a date
# is the largest block around it without another date, and what follows until the next one.
# The largest group of neighbors is the history: the date at the top of the page is not in it. Nothing else of the page
# is handed over, as it can name the recipient. If no step can be read, the names of the elements tell how to do it.
_HISTORY = """(async () => {
    const number = %s, words = (text) => (text ?? "").replace(/\\s+/g, " ").trim();
    let times = [];
    for (let i = 0; i < 100 && !times.length; i++) {
        if (i) await new Promise((done) => setTimeout(done, 250));
        times = [...document.querySelectorAll("time")];
    }
    const others = (e) => e.querySelectorAll("time").length + (e.localName === "time" ? 1 : 0);
    const groups = new Map();
    for (const time of times) {
        let block = time;
        while (block.parentElement && block.parentElement !== document.body && others(block.parentElement) === 1)
            block = block.parentElement;
        const texts = [], walk = (e) => {
            for (const n of e.childNodes) {
                if (n === time || /^(script|style|svg)$/.test(n.localName)) continue;
                if (n.nodeType === 3) texts.push(words(n.data));
                else if (n.nodeType === 1)
                    n.children.length && !/^(p|a|span|b|strong)$/.test(n.localName) || n.contains(time) ? walk(n) : texts.push(words(n.textContent));
            }
        };
        walk(block);
        for (let next = block.nextElementSibling; next && !others(next); next = next.nextElementSibling)
            texts.push(words(next.textContent));
        const group = groups.get(block.parentElement) ?? [];
        groups.set(block.parentElement, group);
        group.push({ time: time.getAttribute("datetime") ?? "", shown: words(time.textContent), texts: texts.filter(Boolean).slice(0, 6) });
    }
    const steps = [...groups.values()].reduce((most, group) => group.length >= most.length ? group : most, []);
    const name = (e) => [e?.localName, ...(e?.classList ?? [])].join(".");
    return {
        same: document.body.innerText.replace(/[\\s.-]/g, "").toUpperCase().includes(number),
        title: document.title, dates: times.length, steps: steps.slice(0, 60),
        around: times.slice(0, 3).map((e) => [e.parentElement?.parentElement, e.parentElement, e].map(name).join("/")),
    };
})()"""
_PAGE_SECONDS = 45
_WAIT_SECONDS = 20
_READ_SECONDS = 35  # the page can still be loading: it is given 25 seconds to show a date

# What DHL writes, in English or in German. The first line that fits wins; anything else is a parcel on its way.
_STAGES = tuple(
    (re.compile(pattern, re.I), stage)
    for pattern, stage in (
        (r"will be .*(deliver|pick)|shortly|in kürze|wird .*(zugestellt|vorbereitet)", IN_TRANSIT),
        (r"return(ed)? to (the )?sender|zurück an den absender|an den absender zurück|zurückgesandt", EXCEPTION),
        (r"(not|unable to) be (delivered|found)|(not|unable to) deliver|not possible|unsuccessful"
         r"|nicht (zugestellt|gefunden|möglich)|erfolglos", FAILED),
        (r"(ready|available) for (pick-?up|collection)|can be (picked up|collected)|abholbereit|zur abholung bereit", READY),
        (r"loaded (on|in)to the delivery vehicle|out for delivery|in das zustellfahrzeug geladen|in zustellung", OUT_FOR_DELIVERY),
        (r"(cleared|released|completed).*customs|customs.*(cleared|released|completed)|verzollung.*abgeschlossen", IN_TRANSIT),
        (r"\bcustoms\b|\bzoll\b|verzollung", "customs"),
        (r"electronically|instruction data|elektronisch", REGISTERED),
        # Final, so only what cannot be read otherwise.
        (r"(shipment|parcel|item) (has been|was) (successfully )?delivered(?! (to|at) (the |a )?"
         r"(sender|retail|branch|post|parcel|packstation|dhl|delivery|carrier))"
         r"|^pick-?up from packstation|^abholung aus packstation|sendung wurde (erfolgreich )?zugestellt", DELIVERED),
    )
)


def _stage(text: str) -> str:
    return next((stage for pattern, stage in _STAGES if pattern.search(text)), IN_TRANSIT)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


_SHOWN = re.compile(r"(\d{1,2})([./])(\d{1,2})\2(\d{4})(?:\D{1,6}(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap]m)?)?", re.I)


def _month_first(shown: list[str]) -> bool | None:
    """With 12/28/2026, whether the month comes first in this page. None if nothing tells."""
    dates = [m for text in shown if (m := _SHOWN.search(text)) and m[2] == "/"]
    if any(int(m[3]) > 12 for m in dates):
        return True
    return False if any(int(m[1]) > 12 for m in dates) else None


def _time(machine: Any, shown: str, month_first: bool | None) -> str | None:
    """When, from what the page says for machines or shows. None if it is not sure."""
    when = None
    with suppress(TypeError, ValueError):
        when = datetime.fromisoformat(machine)
    if when is None and (seen := _SHOWN.search(shown)) and (seen[2] == "." or month_first is not None):
        day, month = int(seen[1]), int(seen[3])
        if seen[2] == "/" and month_first:
            day, month = month, day
        hour = int(seen[5] or 0)
        if half := (seen[7] or "").lower():
            hour = hour % 12 + (12 if half == "pm" else 0)
        with suppress(ValueError):
            when = datetime(int(seen[4]), month, day, hour, int(seen[6] or 0))
    if when is None:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=_ZONE)).isoformat()


def _kind(value: Any) -> str:
    """The type of an answer, such as text/html."""
    return found.group() if (found := re.match(r"[a-z]+/[a-z.+-]+", str(value).lower())) else "unknown type"


def _names(page: dict[str, Any]) -> str:
    """How the page is built, for the diagnostics: never what it shows, which can be personal."""
    names = re.sub(r"[^A-Za-z0-9_./ -]", "", " ".join(str(n) for n in page.get("around") or []))
    same = "same number" if page.get("same") is True else "no number"
    steps = page.get("steps") or [{}]
    written = re.sub(r"[^\W\d_]", "a", re.sub(r"\d", "0", str(_dict(steps[0]).get("shown") or "")))
    written = re.sub(r"[^a0/., -]", ".", written)[:40]
    dates = int(page.get("dates") or 0)
    # Without any date, the title tells a page of DHL that says no from one that did not load.
    title = "" if dates else re.sub(r"[^A-Za-z ]", "", str(page.get("title") or ""))[:60]
    return " ".join(f"{same}, {dates} dates {written} {names} {title}".split())[:300]


def parse(page: Any, failure: str = "browser_answer") -> dict[str, Any]:
    """The history that the page shows, in the shape of the engine's."""
    page = _dict(page)
    steps = [_dict(step) for step in page.get("steps") or []]
    month_first = _month_first([str(step.get("shown")) for step in steps])
    events = []
    for step in steps:
        texts = [t for t in step.get("texts") or [] if isinstance(t, str) and re.search(r"[^\W\d_]{2}", t)]
        if not texts:
            continue
        text = max(texts, key=len)
        place = next((t.strip(" ,;|") for t in texts if t != text), "")
        events.append({
            "time": _time(step.get("time"), str(step.get("shown")), month_first), "description": text, "location": place,
            "stage": _stage(text),
        })
    # Another parcel, or a page built otherwise: better nothing than something wrong.
    if page.get("same") is not True or not events or not any(e["time"] for e in events):
        raise EngineError(f"{failure}: {_names(page)}")
    events = sorted(
        (e for e in events if e["time"]), key=lambda e: datetime.fromisoformat(e["time"]).timestamp(), reverse=True
    )
    return {
        "carrier": CARRIER,
        "result": {
            "current_stage": events[0]["stage"], "last_status_text": events[0]["description"],
            "last_update": events[0]["time"], "events": events,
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
        accepted = [a for a in answers if a.get("status") == 200]
        if answers and not accepted:
            raise EngineError("browser_refused")
        # A check of DHL can also answer 200, with a page instead of data.
        if accepted and "json" not in (kind := _kind(_dict(accepted[-1].get("headers")).get("content-type"))):
            raise EngineError(f"browser_refused: {kind}")
        shown = await _ask(
            session, "POST", f"{browser_url}/sessions/{tab}/eval", expression=_HISTORY % json.dumps(number),
            maxTimeout=_READ_SECONDS * 1000,
        )
    finally:
        with suppress(EngineError):
            await _ask(session, "DELETE", f"{browser_url}/sessions/{tab}")
    # No answer heard yet does not mean none: the page may have been slow, and what it shows tells.
    return parse(shown.get("value"), "browser_answer" if accepted else "browser_silent")
