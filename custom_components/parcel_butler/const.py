"""Constants."""

from __future__ import annotations

DOMAIN = "parcel_butler"
SUBENTRY_MAILBOX = "mailbox"

CONF_ENGINE_URL = "engine_url"
CONF_ENGINE_TOKEN = "engine_token"
CONF_POSTCODE = "postcode"
CONF_KEEP_DAYS = "keep_days"
CONF_LOOKBACK_DAYS = "lookback_days"
CONF_SCAN_MINUTES = "scan_minutes"

CONF_PROVIDER = "provider"
CONF_FOLDERS = "folders"
CONF_CLIENT_ID = "client_id"
CONF_TENANT = "tenant"
CONF_TOKEN = "token"

DEFAULT_KEEP_DAYS = 3
DEFAULT_LOOKBACK_DAYS = 14
DEFAULT_SCAN_MINUTES = 10

ENGINE_SLUG_SUFFIX = "parcel_engine"
ENGINE_PORT = 8080

EVENT_PARCEL = f"{DOMAIN}_event"
EVENT_TYPES = [
    "added",
    "number_missing",
    "status_changed",
    "out_for_delivery",
    "ready_for_pickup",
    "delivered",
    "problem",
]

# Stages of a parcel: the engine's own, plus "shipped" for a parcel known from a mail only.
PENDING = "pending"
SHIPPED = "shipped"
REGISTERED = "registered"
OUT_FOR_DELIVERY = "out_for_delivery"
READY = "ready_for_pickup"
DELIVERED = "delivered"
RETURNED = "returned"
FAILED = "failed_attempt"
EXCEPTION = "exception"
FINAL = frozenset({DELIVERED, RETURNED})
PROBLEMS = frozenset({FAILED, EXCEPTION, "customs", RETURNED})

# Progress: a mail never moves a parcel backwards.
RANK = {
    PENDING: 0,
    REGISTERED: 1,
    SHIPPED: 2,
    "accepted": 2,
    "in_transit": 3,
    "customs": 3,
    EXCEPTION: 3,
    FAILED: 4,
    OUT_FOR_DELIVERY: 4,
    READY: 5,
    DELIVERED: 6,
    RETURNED: 6,
}
