"""Diagnostics to attach to a bug report: no number, address or mail subject."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_BROWSER, CONF_KEEP_UNCONFIRMED, CONF_SHOP, CONF_SHOW_UNNUMBERED, CONF_SITE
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
        "shops": [
            {
                "shop": a.subentry.data[CONF_SHOP], "site": a.subentry.data.get(CONF_SITE), "error": a.error,
                "found": a.found, "unknown_states": sorted(a.client.unknown),
                "last_scan": a.last_scan.isoformat() if a.last_scan else None,
            }
            for a in manager.accounts.values()
        ],
        "parcels": [
            {
                "carrier": p.carrier, "stage": p.stage, "needs": p.needs, "error": p.error,
                "reason": p.reason if p.error in UNAVAILABLE else "", "failures": p.failures,
                "events": len(p.events), "from_mail": bool(p.mailbox), "from_shop": bool(p.shipment),
                "followed": p.followed, "next_check": p.next_check,
            }
            for p in manager.parcels.values()
        ],
    }
