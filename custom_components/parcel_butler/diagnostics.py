"""Diagnostics to attach to a bug report: no number, address or mail subject, and only the names of well-known shops."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    CONF_EVENTS,
    CONF_GIFT_HIDE_SHOP,
    CONF_GIFT_MODE,
    CONF_KEEP_UNCONFIRMED,
    CONF_PHONES_ONLY,
    CONF_REMINDER,
    CONF_SHOP,
    CONF_SHOW_ORDERED,
    CONF_SHOW_UNNUMBERED,
    CONF_SITE,
    CONF_TARGETS,
    DEFAULT_GIFT_HIDE_SHOP,
    DEFAULT_GIFT_MODE,
    DEFAULT_KEEP_UNCONFIRMED,
    DEFAULT_SHOW_ORDERED,
    DEFAULT_SHOW_UNNUMBERED,
)
from .health import Health
from .mail.senders import listed_name, public_name
from .manager import UNAVAILABLE, ParcelButlerEntry


def _failing(health: Health | None) -> dict[str, Any] | None:
    """Since when a source could not be read, and why."""
    return health.dump() if health and health.failures else None


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ParcelButlerEntry) -> dict[str, Any]:
    manager = entry.runtime_data
    return {
        "version": manager.version,
        "apps": manager.app_versions,
        "missing_apps": manager.missing_apps,
        "show_ordered": entry.options.get(CONF_SHOW_ORDERED, DEFAULT_SHOW_ORDERED),
        "show_unnumbered": entry.options.get(CONF_SHOW_UNNUMBERED, DEFAULT_SHOW_UNNUMBERED),
        "keep_unconfirmed": entry.options.get(CONF_KEEP_UNCONFIRMED, DEFAULT_KEEP_UNCONFIRMED),
        "gift_mode": entry.options.get(CONF_GIFT_MODE, DEFAULT_GIFT_MODE),
        "gift_hide_shop": entry.options.get(CONF_GIFT_HIDE_SHOP, DEFAULT_GIFT_HIDE_SHOP),
        "engine_ok": manager.engine_ok,
        "carriers": len(manager.carriers),
        "shop_links": {"read_by_app": await manager.engine.reads_links(), **manager.links},
        "failing_carriers": {
            key.removeprefix("carrier_"): _failing(health) for key, health in manager.health.items()
            if health.failures and key.startswith("carrier_")
        },
        "mailboxes": [
            {
                "provider": b.subentry.data.get("provider"), "error": b.error, "found": b.found,
                "links_allowed": None if b.link_token is None else bool(b.link_token),
                "last_scan": b.last_scan.isoformat() if b.last_scan else None,
                "failing": _failing(manager.health.get(b.subentry.subentry_id)),
            }
            for b in manager.mailboxes.values()
        ],
        "shops": [
            {
                "shop": a.subentry.data[CONF_SHOP], "site": a.subentry.data.get(CONF_SITE), "error": a.error,
                "found": a.found, "unknown_states": sorted(a.client.unknown),
                "last_scan": a.last_scan.isoformat() if a.last_scan else None,
                "failing": _failing(manager.health.get(a.subentry.subentry_id)),
            }
            for a in manager.accounts.values()
        ],
        "notifications": [
            {
                "targets": [t.partition(":")[0] for t in s.data[CONF_TARGETS]],  # a phone may have the name of a person
                "events": s.data[CONF_EVENTS], "reminder": s.data[CONF_REMINDER],
                "phones_only": s.data.get(CONF_PHONES_ONLY, False),
            }
            for s in manager.notices.subentries.values()
        ],
        "notifications_waiting": len(manager.notices.waiting),
        "parcels": [
            {
                "shop": public_name(listed_name(p.shop)), "number_found": bool(p.number), "order_found": bool(p.order), "contents_found": bool(p.contents),
                "carrier": p.carrier, "stage": p.stage, "needs": p.needs, "error": p.error,
                "reason": p.reason if p.error in UNAVAILABLE else "", "failures": p.failures,
                "events": len(p.events), "shop_events": len(p.told_events), "from_mail": bool(p.mailbox), "from_shop": bool(p.shipment),
                "handed_over_to": p.more.get("local_carrier"), "told": sorted(p.more),
                "link_to_ask_again": bool(p.shop_link),
                "followed": p.followed, "next_check": p.next_check,
            }
            for p in manager.parcels.values()
        ],
    }
