"""What the answer of the engine says beside the stage: another carrier that finishes the way, duties, what is asked of the
recipient, opening hours. Nothing here depends on Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from .const import DELIVERED, FINAL, PENDING, RANK, READY, REGISTERED

ACTIONS = ("duties", "tax_id", "documents", "address", "appointment")
_ASKED = {"address": "address_problem", "appointment": "appointment_needed"}
_LOCAL_FIRST = (
    "expected_delivery", "expected_delivery_from", "pickup_point", "pickup_deadline", "pickup_hours", "import_charges",
    "waiting_reason", "delivery_note", "signature_required",
)


def _when(value: Any) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def _minute(event: dict[str, Any]) -> datetime | None:
    moment = _when(event.get("time"))
    return moment and moment.replace(second=0, microsecond=0)


def _latest(result: dict[str, Any]) -> datetime | None:
    times = [_when(result.get("last_update")), *(_when(e.get("time")) for e in result.get("events") or [])]
    return max(filter(None, times), default=None)


def _local_leads(first: dict[str, Any], local: dict[str, Any]) -> bool:
    """Does the carrier that finishes the way know better where the parcel is? Not as long as it is only announced there."""
    here, there = first.get("current_stage"), local.get("current_stage")
    if there in (None, PENDING, REGISTERED):
        return False
    if here in (None, PENDING, REGISTERED):
        return True
    before, after = _latest(first), _latest(local)
    return after >= before if before and after else RANK.get(there, 0) >= RANK.get(here, 0)


def combine(data: dict[str, Any]) -> dict[str, Any]:
    """One result, from the carrier of the number and from the one it hands the parcel over to, that the engine also asked.

    Only an answer that the engine bound to the number that the first carrier gives counts.
    """
    first, handoff = data.get("result") or {}, data.get("handoff") or {}
    local = handoff.get("result")
    if not handoff.get("confirmed") or not local:
        return first
    result = {**first, "local_carrier": handoff.get("carrier") or "", "local_number": handoff.get("number") or ""}
    if data.get("source") == handoff.get("carrier"):
        return result  # the first one had no history: this is already its answer
    if _local_leads(first, local):
        for key in ("current_stage", "last_status_text", "last_update", "return_state"):
            result[key] = local.get(key)
    for key in _LOCAL_FIRST:
        if local.get(key):
            result[key] = local[key]
    if local.get("expected_delivery"):
        result.pop("expected_delivery_withdrawn", None)
        result["expected_delivery_from"] = local.get("expected_delivery_from")
    # A forwarder often copies the scans of the next carrier.
    theirs = local.get("events") or []
    known = {_minute(e) for e in theirs} - {None}
    result["events"] = [*theirs, *(e for e in first.get("events") or [] if _minute(e) not in known)]
    return result


def _charges(value: Any) -> dict[str, Any]:
    """What importing the parcel costs, in one amount: the price online when it can still be paid there."""
    if not isinstance(value, dict) or not value.get("currency"):
        return {}
    fee = value.get("carrier_fee_online", value.get("carrier_fee"))
    parts = [part for part in (value.get("customs"), fee) if isinstance(part, (int, float)) and part > 0]
    if not parts:
        return {}
    url = str(value.get("payment_url") or "")
    paid = value.get("paid")
    return {
        "amount": round(sum(parts), 2), "currency": str(value["currency"])[:3].upper(),
        "paid": paid if isinstance(paid, bool) else None, "url": url if url.startswith("https://") and not paid else "",
    }


def details(result: dict[str, Any]) -> dict[str, Any]:
    """What else is to know about a parcel, all replaced at each answer. What is empty is left out."""
    stage, events = result.get("current_stage"), [e for e in result.get("events") or [] if isinstance(e, dict)]
    dated = [(moment, e) for e in events if (moment := _when(e.get("time")))]
    last = max((moment for moment, _ in dated), default=None)
    # A later step means that the carrier moved on: only the latest ones still ask for something.
    latest = [e for moment, e in dated if moment == last] or events[:1]
    charges = _charges(result.get("import_charges"))
    action = ""
    if stage not in FINAL:
        asked = {e.get("recipient_action") for e in latest}
        asked |= {name for name, key in _ASKED.items() if any(e.get(key) for e in latest)}
        if charges.get("paid") is False:
            asked.add("duties")
        action = next((a for a in ACTIONS if a in asked), "")
    states = [result.get("return_state"), *(e.get("return_state") for e in latest)]
    note = result.get("delivery_note") if stage == DELIVERED else result.get("waiting_reason")
    found = {
        "local_carrier": result.get("local_carrier"), "local_number": result.get("local_number"), "charges": charges,
        "action": action, "returning": stage not in FINAL and "under_way" in states, "note": str(note or "")[:300],
        "signature": stage not in FINAL and result.get("signature_required") is True,
        "hours": result.get("pickup_hours") if stage == READY and isinstance(result.get("pickup_hours"), dict) else None,
    }
    return {key: value for key, value in found.items() if value}


def opening(hours: Any, today: date) -> list[dict[str, Any]]:
    """The openings of a pickup point for the next seven days, without those that its carrier says nothing about.

    A week told is only sure for the seven days that follow.
    """
    if not isinstance(hours, dict):
        return []
    read, week, days = _when(hours.get("read_at")), hours.get("week") or [], hours.get("days") or {}
    found = []
    for day in (today + timedelta(days=n) for n in range(7)):
        slots = days.get(day.isoformat())
        if slots is None and read and len(week) == 7 and 0 <= (day - read.date()).days < 7:
            slots = week[day.weekday()]
        if isinstance(slots, list):
            found.append({"day": day.isoformat(), "hours": [f"{s[0]} - {s[1]}" for s in slots if len(s) == 2]})
    return found
