"""Diagnostics to attach to a bug report: no number, address or mail subject."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_BROWSER, CONF_KEEP_UNCONFIRMED, CONF_SHOW_UNNUMBERED
from .manager import UNAVAILABLE, ParcelButlerEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ParcelButlerEntry) -> dict[str, Any]:
    manager = entry.runtime_data
    return {
        "version": manager.version,
        "browser": entry.options.get(CONF_BROWSER, False),
        "show_unnumbered": entry.options.get(CONF_SHOW_UNNUMBERED, False),
        "keep_unconfirmed": entry.options.get(CONF_KEEP_UNCONFIRMED, False),
        "engine_ok": manager.engine_ok,
        "carriers": len(manager.carriers),
        "mailboxes": [
            {
                "provider": b.subentry.data.get("provider"), "error": b.error, "found": b.found,
                "links_allowed": None if b.link_token is None else bool(b.link_token),
                "last_scan": b.last_scan.isoformat() if b.last_scan else None,
            }
            for b in manager.mailboxes.values()
        ],
        "parcels": [
            {
                "carrier": p.carrier, "stage": p.stage, "needs": p.needs, "error": p.error,
                "reason": p.reason if p.error in UNAVAILABLE else "", "failures": p.failures,
                "events": len(p.events), "from_mail": bool(p.mailbox), "next_check": p.next_check,
            }
            for p in manager.parcels.values()
        ],
    }
