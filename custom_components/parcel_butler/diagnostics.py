"""Diagnostics to attach to a bug report: no number, address or mail subject, and only the names of well-known shops."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import (
    CONF_ENGINE_APP,
    CONF_EVENTS,
    CONF_FOLDERS,
    CONF_GIFT_HIDE_SHOP,
    CONF_GIFT_MODE,
    CONF_KEEP_DAYS,
    CONF_KEEP_UNCONFIRMED,
    CONF_LOG_IGNORED,
    CONF_LOOKBACK_DAYS,
    CONF_PHONES_ONLY,
    CONF_POSTAL_UNION,
    CONF_POSTCODE,
    CONF_REMINDER,
    CONF_SCAN_MINUTES,
    CONF_SHARE_MAILS,
    CONF_SHOP,
    CONF_SHOW_ORDERED,
    CONF_SHOW_UNNUMBERED,
    CONF_SITE,
    CONF_TARGETS,
    CONF_TOKEN,
    DEFAULT_GIFT_HIDE_SHOP,
    DEFAULT_GIFT_MODE,
    DEFAULT_KEEP_DAYS,
    DEFAULT_KEEP_UNCONFIRMED,
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SCAN_MINUTES,
    DEFAULT_SHARE_MAILS,
    DEFAULT_SHOW_ORDERED,
    DEFAULT_SHOW_UNNUMBERED,
    DOMAIN,
    UNSET_LOG_IGNORED,
)
from .health import Health
from .ignored import ignored_mails
from .mail.senders import listed_name, public_name
from .manager import UNAVAILABLE, ParcelButlerEntry


def _failing(health: Health | None) -> dict[str, Any] | None:
    """Since when a source could not be read, and why."""
    return health.dump() if health and health.failures else None


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ParcelButlerEntry) -> dict[str, Any]:
    options = entry.options
    about = {
        "version": str((await async_get_integration(hass, DOMAIN)).version),
        "state": entry.state.value,
        "engine_app": bool(entry.data.get(CONF_ENGINE_APP)),  # or else one that the user runs
        "scan_minutes": options.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES),
        "keep_days": options.get(CONF_KEEP_DAYS, DEFAULT_KEEP_DAYS),
        "lookback_days": options.get(CONF_LOOKBACK_DAYS, DEFAULT_LOOKBACK_DAYS),
        "postal_union": options.get(CONF_POSTAL_UNION, True),
        "postcode_set": bool(options.get(CONF_POSTCODE)),
        "show_ordered": options.get(CONF_SHOW_ORDERED, DEFAULT_SHOW_ORDERED),
        "show_unnumbered": options.get(CONF_SHOW_UNNUMBERED, DEFAULT_SHOW_UNNUMBERED),
        "keep_unconfirmed": options.get(CONF_KEEP_UNCONFIRMED, DEFAULT_KEEP_UNCONFIRMED),
        "gift_mode": options.get(CONF_GIFT_MODE, DEFAULT_GIFT_MODE),
        "gift_hide_shop": options.get(CONF_GIFT_HIDE_SHOP, DEFAULT_GIFT_HIDE_SHOP),
        "share_mails": options.get(CONF_SHARE_MAILS, DEFAULT_SHARE_MAILS),
        "log_ignored": options.get(CONF_LOG_IGNORED, UNSET_LOG_IGNORED),
        "ignored_mails_count": len(await ignored_mails(hass).async_list()),  # their list is another file, as it is personal
    }
    if entry.state is not ConfigEntryState.LOADED:
        return about  # turned off, or could not start: nothing else is known
    manager = entry.runtime_data
    shown = {p.id for p in manager.shown}
    return {
        **about,
        "apps": manager.app_versions,
        "missing_apps": manager.missing_apps,
        "browser_ready": bool(manager.browser_url),
        "engine_ok": manager.engine_ok,
        "engine_error": manager.engine_error,
        "reading": manager.busy,
        "carriers": len(manager.carriers),
        "shop_links": {"read_by_app": await manager.engine.reads_links(), **manager.links},
        "failing_carriers": {
            key.removeprefix("carrier_"): _failing(health) for key, health in manager.health.items()
            if health.failures and key.startswith("carrier_")
        },
        "mailboxes": [
            {
                "provider": b.subentry.data.get("provider"), "error": b.error, "found": b.found,
                "sign_in": "token" if CONF_TOKEN in b.subentry.data else "password",
                "folders": len(b.subentry.data.get(CONF_FOLDERS) or ["INBOX"]),  # their names may be personal
                "read_again_waiting": b.again,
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
                "next_read_minutes": max(0, round((a.next_read - time.monotonic()) / 60)) if a.next_read else None,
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
                "shown": p.id in shown,
                "handed_over_to": p.more.get("local_carrier"), "told": sorted(p.more),
                "link_to_ask_again": bool(p.shop_link),
                "followed": p.followed, "next_check": p.next_check,
            }
            for p in manager.parcels.values()
        ],
    }
