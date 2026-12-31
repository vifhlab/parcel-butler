"""Constants."""

from __future__ import annotations

from urllib.parse import quote

DOMAIN = "parcel_butler"
MANUFACTURER = "vifhlab"
PANEL_URL = "parcel-butler"
SUBENTRY_MAILBOX = "mailbox"
SUBENTRY_SHOP = "shop"
SUBENTRY_CARRIER = "carrier"
SUBENTRY_NOTIFICATION = "notification"
ACCOUNTS = (SUBENTRY_SHOP, SUBENTRY_CARRIER)

CONF_ENGINE_URL = "engine_url"
CONF_ENGINE_TOKEN = "engine_token"
CONF_POSTCODE = "postcode"
CONF_KEEP_DAYS = "keep_days"
CONF_LOOKBACK_DAYS = "lookback_days"
CONF_SCAN_MINUTES = "scan_minutes"
CONF_SHOW_UNNUMBERED = "show_unnumbered"
CONF_KEEP_UNCONFIRMED = "keep_unconfirmed"
CONF_SHOW_ORDERED = "show_ordered"
CONF_GIFT_MODE = "gift_mode"
CONF_GIFT_HIDE_SHOP = "gift_hide_shop"  # only counts with the gift mode
CONF_LOG_IGNORED = "log_ignored"
CONF_SHARE_MAILS = "share_mails"

CONF_PROVIDER = "provider"
CONF_FOLDERS = "folders"
CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"  # Gmail mailboxes signed in with Google, up to 0.1.0-beta.17
CONF_TENANT = "tenant"
CONF_TOKEN = "token"
CONF_SHOP = "shop"
CONF_SITE = "site"
CONF_ACCOUNT = "account"  # names an account at a carrier: a phone number or a mail address

# Parcel Butler's own app registration at Microsoft, shared by everyone: an identifier, not a secret.
# A mailbox added with the user's own registration keeps it.
MICROSOFT_CLIENT_ID = "46d60b60-1479-43fb-a1f3-f0026da30a3e"

DEFAULT_KEEP_DAYS = 5
DEFAULT_KEEP_UNCONFIRMED = True
DEFAULT_SHOW_UNNUMBERED = True
DEFAULT_SHOW_ORDERED = True
DEFAULT_GIFT_MODE = False
DEFAULT_GIFT_HIDE_SHOP = False
DEFAULT_LOG_IGNORED = True
DEFAULT_SHARE_MAILS = False
UNSET_LOG_IGNORED = False  # added before 0.5.0-beta.8: nobody was asked
MAX_IGNORED_MAILS = 500
DEFAULT_LOOKBACK_DAYS = 14
DEFAULT_SCAN_MINUTES = 10

# The app that the user installs. The Supervisor derives the prefix from the repository's address.
ENGINE_REPOSITORY = "https://github.com/vifhlab/parcel-butler"
ENGINE_REPOSITORY_SLUG = "7bb59d6c"
ENGINE_APP_SLUG = f"{ENGINE_REPOSITORY_SLUG}_parcel_engine"
CONF_ENGINE_APP = "engine_app"
# The version this integration was made for: the user is asked to update an older app.
# Its first three numbers are the engine's own, a fourth one counts our changes to the app.
ENGINE_VERSION = "0.1941.0.3"
CONF_POSTAL_UNION = "postal_union"
ENGINE_PORT = 8080
ISSUES_URL = f"{ENGINE_REPOSITORY}/issues"
SHOP_LINKS_PORT = 8081  # our own addition to the app: what the links of shops lead to

# The optional app with a real browser, for carriers that refuse anything else.
CONF_BROWSER = "browser"  # up to 0.5.0-beta.5, a setting: the app being there is what counts since
BROWSER_APP_SLUG = f"{ENGINE_REPOSITORY_SLUG}_parcel_browser"
BROWSER_VERSION = "2.0.1.1"
BROWSER_PORT = 8191
APP_NAMES = {"engine": "Parcel Engine", "browser": "Parcel Browser"}
APP_SLUGS = {"engine": ENGINE_APP_SLUG, "browser": BROWSER_APP_SLUG}
# The page of an app in the user's own Home Assistant, which offers to add our repository if it does not know it.
APP_PAGES = {
    key: f"https://my.home-assistant.io/redirect/supervisor_addon/?addon={slug}&repository_url={quote(ENGINE_REPOSITORY, safe='')}"
    for key, slug in APP_SLUGS.items()
}
# Carriers that never answer without a browser, and that this one is enough for, according to the engine's documentation.
BROWSER_CARRIERS = frozenset({
    "mondial-relay", "dpd-fr", "azul-cargo", "costco-logistics", "fm-transportes", "globalpost", "kolay-gelsin", "loggi",
    "mandae", "ocasa", "posta-moldovei", "stallion-express", "toyou", "trendyol-express", "western-bid", "zoom-ve",
})

EVENT_PARCEL = f"{DOMAIN}_event"
EVENT_TYPES = [
    "ordered",
    "added",
    "number_missing",
    "status_changed",
    "out_for_delivery",
    "ready_for_pickup",
    "action_needed",
    "delivered",
    "problem",
]

# The notifications, in the order of the form, and those that are on unless the user says otherwise.
CONF_TARGETS = "targets"
CONF_EVENTS = "events"
CONF_PHONES_ONLY = "phones_only"  # the services that are told are groups of phones
CONF_REMINDER = "reminder"  # before the last day to collect a parcel
DEFAULT_EVENTS = ("out_for_delivery", "ready_for_pickup", "action_needed", "problem", "delivered", "number_missing")
NOTICE_ORDER = (*DEFAULT_EVENTS, "ordered", "added", "status_changed")
DEFAULT_REMINDER = True

# Stages of a parcel: the engine's own, plus "shipped" for a parcel known from a mail only, and "ordered" for one that has not left.
PENDING = "pending"
ORDERED = "ordered"
SHIPPED = "shipped"
REGISTERED = "registered"
IN_TRANSIT = "in_transit"
OUT_FOR_DELIVERY = "out_for_delivery"
READY = "ready_for_pickup"
DELIVERED = "delivered"
RETURNED = "returned"
FAILED = "failed_attempt"
EXCEPTION = "exception"
FINAL = frozenset({DELIVERED, RETURNED})
PROBLEMS = frozenset({FAILED, EXCEPTION, RETURNED})  # customs are a step like another for a parcel from abroad

# Progress: a mail never moves a parcel backwards.
RANK = {
    PENDING: 0,
    ORDERED: 0.5,
    REGISTERED: 1,
    SHIPPED: 2,
    "accepted": 2,
    IN_TRANSIT: 3,
    "customs": 3,
    EXCEPTION: 3,
    FAILED: 4,
    OUT_FOR_DELIVERY: 4,
    READY: 5,
    DELIVERED: 6,
    RETURNED: 6,
}

# The engine names this carrier after a shop too, which is misleading on the parcels of all the other shops.
CARRIER_NAMES = {"aliexpress": "Cainiao"}
