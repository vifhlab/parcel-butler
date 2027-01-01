"""The notifications: who is told, of what, and when.

A parcel may show and go again, or change its state several times, while mails are read: other mails, an account or its
carrier then know better. So nothing is sent at once: a step waits until everything has been asked, then is only sent if
it is still true.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta
import logging
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util, slugify

from .const import (
    CONF_EVENTS,
    CONF_PHONES_ONLY,
    CONF_REMINDER,
    CONF_TARGETS,
    DELIVERED,
    DOMAIN,
    EVENT_TYPES,
    FINAL,
    ORDERED,
    PANEL_URL,
    PROBLEMS,
    READY,
)
from .notice_texts import TEXTS
from .parcels import Parcel
from .photos import image_type
from .times import parse_time

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

CALM = timedelta(minutes=2)  # without any news of the parcel, once everything was asked
PATIENCE = timedelta(minutes=30)  # then it is told as it is known, for example when the engine does not answer
OLD_DELIVERY = timedelta(days=2)  # found later than this, a delivery is no news
OLD_STEP = timedelta(days=2)  # nor is one more step of the same stage
REMIND_FROM, REMIND_UNTIL = 9, 21  # the hours of the day for a reminder

# Told together when several are true. The others only count when none of these does.
URGENT = ("action_needed", "problem", "ready_for_pickup", "out_for_delivery", "delivered", "number_missing")

PHONE, ENTITY, SERVICE = "phone", "entity", "service"
SCREEN = "screen:"  # Home Assistant itself
NOTIFY = "notify"
MOBILE_APP = "mobile_app"
# Not someone to tell: "whichever service comes first", and what the other targets here already do.
_GENERAL = {"notify", "send_message", "persistent_notification"}


# --- Who can be told ---


@callback
def _entity_of(hass: HomeAssistant, entry_id: str) -> str:
    """The notify entity of a phone."""
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry_id)
    return next((e.entity_id for e in entities if e.domain == NOTIFY and not e.disabled_by), "")


@callback
def _name_of(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The name that the app gives to its phone, whatever the user called it in Home Assistant."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    return next((d.name for d in devices if d.name), entry.title)


@callback
def _phones(hass: HomeAssistant) -> dict[str, tuple[str, str]]:
    """The phones with the app of Home Assistant: their name, and their action, which changes with this name.

    Their notify entity, since Home Assistant 2026.5, only takes a title and a message: with it, a notification neither
    opens the page nor replaces the former one. It is used when there is no action: then this one is empty.
    """
    entries = hass.config_entries.async_loaded_entries(MOBILE_APP)
    # The action has the name of the phone. With two phones of the same name, nothing tells whose it is.
    actions = {e.entry_id: slugify(f"{MOBILE_APP}_{_name_of(hass, e)}") for e in entries}
    shared = Counter(actions.values())
    found = {}
    for entry in entries:
        service = actions[entry.entry_id]
        if shared[service] > 1 or not hass.services.has_service(NOTIFY, service):
            if not _entity_of(hass, entry.entry_id):
                continue
            service = ""
        found[f"{PHONE}:{entry.entry_id}"] = (entry.title, service)
    return found


@callback
def targets(hass: HomeAssistant) -> dict[str, str]:
    """All that can be told, with its name: phones first."""
    phones = _phones(hass)
    taken = {service for _, service in phones.values()} | _GENERAL
    entities = {
        f"{ENTITY}:{e.id}": state.name for e in er.async_get(hass).entities.values()
        if e.domain == NOTIFY and e.platform != MOBILE_APP and (state := hass.states.get(e.entity_id))
    }
    services = {
        f"{SERVICE}:{name}": name.replace("_", " ").capitalize()
        for name in hass.services.async_services_for_domain(NOTIFY) if name not in taken
    }
    others = sorted({**entities, **services}.items(), key=lambda item: item[1].casefold())
    return {**dict(sorted(((k, name) for k, (name, _) in phones.items()), key=lambda item: item[1].casefold())), **dict(others)}


@callback
def _known(hass: HomeAssistant, target: str) -> bool:
    kind, _, key = target.partition(":")
    if kind == ENTITY:
        return er.async_get(hass).async_get(key) is not None  # it may be out of reach for now
    if kind == SERVICE:
        return hass.services.has_service(NOTIFY, key)
    return target == SCREEN or target in _phones(hass)


@callback
def _phones_of(hass: HomeAssistant, entity_id: str) -> list[str]:
    """The phones of a group of notify entities, when it has nothing else."""
    state = hass.states.get(entity_id)
    members = state.attributes.get(ATTR_ENTITY_ID) if state else None
    if not isinstance(members, (list, tuple)):
        return []
    registry, phones = er.async_get(hass), _phones(hass)
    found = [f"{PHONE}:{e.config_entry_id}" if (e := registry.async_get(m)) else "" for m in members]
    return found if all(target in phones for target in found) else []


def _picture(parcel: str, content: bytes | None) -> dict[str, Any]:
    """The photo of the delivery, for a phone. The app signs in to get it, so nobody else can, and it knows two formats."""
    kind = image_type(content) if content else ""
    if kind not in ("image/jpeg", "image/png"):
        return {}
    # An iPhone takes any picture for a JPEG one, and shows an error in its place when it is not.
    return {
        "image": f"/api/{DOMAIN}/photo/{parcel}",
        **({"attachment": {"content-type": "png"}} if kind == "image/png" else {}),
    }


def _for_phones(hass: HomeAssistant, tag: str, picture: dict[str, Any] | None = None) -> dict[str, Any]:
    """What opens the page, and replaces the former notification with the same tag. `picture`: see `_picture`.

    Android gets a link to the app. With a mere path, the app opens apart from the recent apps, and seems to close as
    soon as another one opens: https://github.com/home-assistant/android/issues/7997. The name of the home is for those
    who have several in the app, which asks for one when it does not know the name.
    """
    page = f"/{PANEL_URL}"
    home = f"?server={quote(hass.config.location_name, safe='')}" if hass.config.location_name else ""
    return {
        "tag": tag, "group": DOMAIN,
        "clickAction": f"deep-link://homeassistant://navigate{page}{home}", "channel": "Parcel Butler",  # Android
        "url": page,  # iOS
        **(picture or {}),
    }


async def _async_send_to_entity(hass: HomeAssistant, entity_id: str, title: str, message: str) -> None:
    from homeassistant.components.notify import NotifyEntityFeature  # noqa: PLC0415

    state = hass.states.get(entity_id)
    titled = state is not None and state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & NotifyEntityFeature.TITLE
    data = {"title": title, "message": message} if titled else {"message": f"{title}: {message}"}
    await hass.services.async_call(NOTIFY, "send_message", {ATTR_ENTITY_ID: entity_id, **data}, blocking=True)


def _plain(text: str) -> str:
    """Home Assistant shows a notification as Markdown: nothing that a mail or a carrier says may become a link or an image."""
    return re.sub(r"([\\`*_\[\]<>!|~])", r"\\\1", text)


async def _async_send(
    hass: HomeAssistant, target: str, title: str, message: str, tag: str, phones_only: bool = False,
    picture: dict[str, Any] | None = None,
) -> None:
    """`tag`: a notification replaces the former one with the same, where this is possible.

    `phones_only`: the user says that a service only reaches phones, as a group does not tell its members. Only then does
    it get what opens the page: another service in the group could refuse what it does not know.
    """
    kind, _, key = target.partition(":")
    if target == SCREEN:
        persistent_notification.async_create(hass, _plain(message), title, tag)
    elif kind == ENTITY:
        found = er.async_get(hass).async_get(key)
        if found is None:
            raise HomeAssistantError("This notification entity no longer exists")
        if not (phones := _phones_of(hass, found.entity_id)):
            await _async_send_to_entity(hass, found.entity_id, title, message)
            return
        # Not through the group, which only takes a title and a message. One that fails does not stop the others.
        results = await asyncio.gather(*(_async_send(hass, p, title, message, tag, picture=picture) for p in phones), return_exceptions=True)
        for error in results:
            if isinstance(error, BaseException):
                raise error
    elif kind == SERVICE:
        more = {"data": _for_phones(hass, tag, picture)} if phones_only or key.startswith(f"{MOBILE_APP}_") else {}
        await hass.services.async_call(NOTIFY, key, {"title": title, "message": message, **more}, blocking=True)
    else:
        phone = _phones(hass).get(target)
        if phone is None:
            raise HomeAssistantError("This phone no longer exists")
        if not phone[1]:
            await _async_send_to_entity(hass, _entity_of(hass, key), title, message)
            return
        data = {"title": title, "message": message, "data": _for_phones(hass, tag, picture)}
        await hass.services.async_call(NOTIFY, phone[1], data, blocking=True)


# --- What it says ---


def _texts(hass: HomeAssistant) -> dict[str, str]:
    return TEXTS.get(hass.config.language.split("-")[0], TEXTS["en"])


def _day(texts: dict[str, str], day: date) -> str:
    away = (day - dt_util.now().date()).days
    if away in (0, 1):
        return texts["tomorrow" if away else "today"]
    return texts["date"].format(day=day.day, month=texts["months"].split()[day.month - 1])


def _hours(data: dict[str, Any]) -> tuple[str, str] | None:
    """The window of the delivery, when its hours are known. Midnight only says that they are not."""
    found = []
    for value in (data["expected_from"], data["expected_until"]):
        moment = parse_time(value) if value and len(value) > 10 else None
        if moment is None:
            return None
        found.append(dt_util.as_local(moment) if moment.tzinfo else moment)
    start, end = found
    if bool(start.tzinfo) != bool(end.tzinfo) or start.date() != end.date() or start >= end or f"{start:%H:%M}" == "00:00":
        return None
    return f"{start:%H:%M}", f"{end:%H:%M}"


def _last_day(texts: dict[str, str], data: dict[str, Any]) -> str:
    day = dt_util.parse_date((data["pickup_until"] or "")[:10])
    return texts["last_day"].format(day=_day(texts, day)) if day and day >= dt_util.now().date() else ""


def _sentence(text: str) -> str:
    return text if not text or text[-1] in ".!?…" else f"{text}."


def _ended(text: str) -> str:
    """Without the full stop at the very end, which a notification does not need."""
    return text[:-1] if text.endswith(".") and not text.endswith("..") else text


def wording(texts: dict[str, str], kind: str, data: dict[str, Any]) -> str:
    """What to say of a step. `data`: the parcel as it may be shown, without what the gift mode hides."""
    said = [texts.get(kind, "")]
    if kind == "status_changed":
        said = [_sentence(data["status"]) or said[0]]
    elif kind == "action_needed":
        said = [texts[data["action"]]]
    elif kind == "problem":
        said = [texts[data["stage"] if data["stage"] in PROBLEMS else "asked"]]
    elif kind == "delivered" and data["collected"]:
        said = [texts["collected"]]
    elif kind == "out_for_delivery" and (hours := _hours(data)):
        said.append(texts["window"].format(start=hours[0], end=hours[1]))
    if kind in ("ready_for_pickup", "reminder"):
        said += [_last_day(texts, data), _sentence(data["pickup_point"])]
    if kind in ("ordered", "added", "status_changed") and data["expected_day"]:
        day = date.fromisoformat(data["expected_day"])
        if day >= dt_util.now().date():
            said.append(texts["expected"].format(day=_day(texts, day)))
    return " ".join(filter(None, said))


# --- When ---


class Notices:
    """The steps that wait to be told."""

    def __init__(self, manager: Manager, subentries: Iterable[ConfigSubentry]) -> None:
        self.manager = manager
        self.hass = manager.hass
        self.subentries = {s.subentry_id: s for s in subentries}
        self.waiting: dict[str, dict[str, Any]] = {}
        """By parcel: its steps, and when the first and the last one came."""
        self._sending = False
        self._asked: datetime | None = None
        """When a parcel just found was last still to be asked to its carrier."""

    def load(self, data: dict[str, Any]) -> None:
        self.waiting = dict(data) if self.subentries else {}

    @callback
    def note(self, kind: str, parcel: Parcel) -> None:
        """A step was announced to the automations: maybe to tell, a little later."""
        if not self.subentries:
            return
        now = dt_util.utcnow().isoformat()
        entry = self.waiting.setdefault(parcel.id, {"kinds": [], "since": now})
        entry["last"] = now
        if kind not in entry["kinds"]:
            entry["kinds"].append(kind)

    @callback
    def drop(self, parcel: Parcel) -> None:
        """What the user just did in Home Assistant is no news."""
        self.waiting.pop(parcel.id, None)
        parcel.step = ""

    def _note_steps(self, now: datetime) -> bool:
        """A carrier may give several steps of one stage, such as "in transit": they are told too, but are no event.

        Returns whether anything is to be saved.
        """
        if self.manager.busy:
            return False
        sources = (*self.manager.mailboxes.values(), *self.manager.accounts.values())
        changed = False
        for parcel in self.manager.shown:
            if parcel.quiet or any(parcel.id in source.held for source in sources):
                continue  # not sure yet
            step, _ = self.manager.latest_step(parcel, now)
            if step <= parcel.step:
                continue
            first, parcel.step, changed = not parcel.step, step, True
            if first or self.manager.kind(parcel) != "status_changed" or now - datetime.fromisoformat(step) > OLD_STEP:
                continue
            self.note("status_changed", parcel)
            self.waiting[parcel.id]["step"] = True
        return changed

    def _still(self, kind: str, parcel: Parcel) -> bool:
        """Is this step still where the parcel is?"""
        if kind == "action_needed":
            return not parcel.final and bool(parcel.facts.get("action"))
        if kind == "number_missing":
            return not parcel.number and not parcel.final and parcel.stage != ORDERED
        if kind == "added":
            return not parcel.final
        if kind == "problem" and parcel.needs not in ("", "number"):
            return not parcel.final
        if kind != self.manager.kind(parcel):
            return False
        now = dt_util.utcnow()
        if kind == "out_for_delivery":
            day = self.manager.expected_day(parcel)
            return day is not None and day >= dt_util.as_local(now).date()
        if parcel.stage in FINAL:
            when = parse_time(parcel.delivered if parcel.stage == DELIVERED else parcel.updated)
            return when is None or now - dt_util.as_utc(when) <= OLD_DELIVERY
        return True

    def _to_ask(self, parcel: Parcel, now: datetime) -> bool:
        """Its carrier is about to be asked, or is being asked."""
        asked = bool(parcel.number) and not (parcel.final or parcel.needs or parcel.followed)
        return asked and (parcel.next_check or "") <= now.isoformat()

    def _settled(self, parcel: Parcel, entry: dict[str, Any], now: datetime) -> bool:
        """Nothing that is being read or asked can change it any more."""
        if now - datetime.fromisoformat(entry["since"]) >= PATIENCE:
            return True
        if {"number_missing", "delivered"} & {*entry["kinds"]} and self.manager.awaits_account(parcel):
            return False  # it is about to give the number, or the photo
        if self.manager.busy or self._to_ask(parcel, now) or (self._asked and now - self._asked < CALM):
            return False
        return now - datetime.fromisoformat(entry["last"]) >= CALM

    def _phones_only(self, target: str) -> bool:
        """Did the user say so, in any notification that has this target?"""
        return any(s.data.get(CONF_PHONES_ONLY) and target in s.data[CONF_TARGETS] for s in self.subentries.values())

    def _wanted(self) -> dict[str, tuple[set[str], bool]]:
        """By target: its steps, and whether it wants the reminder. The same phone may be in two notifications."""
        found: dict[str, tuple[set[str], bool]] = {}
        for subentry in self.subentries.values():
            for target in subentry.data[CONF_TARGETS]:
                kinds, reminder = found.get(target, (set(), False))
                found[target] = kinds | set(subentry.data[CONF_EVENTS]), reminder or subentry.data[CONF_REMINDER]
        return found

    async def async_tick(self, now: datetime) -> None:
        """Every minute: tell what is settled."""
        if self._sending or not self.subentries or not self.hass.is_running:
            return
        self._sending = True
        try:
            await self._async_tick(dt_util.as_utc(now))
        finally:
            self._sending = False

    async def _async_tick(self, now: datetime) -> None:
        self._check_targets()
        # One parcel just found may turn out to be another one, or to be over: all of them are waited for.
        if any(p.checked is None and self._to_ask(p, now) for p in self.manager.parcels.values()):
            self._asked = now
        wanted = self._wanted()
        stepped = self._note_steps(now)
        messages, changed = self._news(wanted, now)
        changed = changed or stepped
        if any(reminder for _, reminder in wanted.values()):
            for parcel in self._to_remind(now):
                parcel.reminded, changed = parcel.pickup_until or "", True
                messages += [(target, parcel, ["reminder"], "") for target, (_, reminder) in wanted.items() if reminder]
        if changed:
            self.manager.async_save_soon()
        await self._async_send_all(messages)

    def _news(
        self, wanted: dict[str, tuple[set[str], bool]], now: datetime
    ) -> tuple[list[tuple[str, Parcel, list[str], str]], bool]:
        """What is settled, for each target that wants it, and whether anything is to be saved.

        The last text is the one of the latest step, when it is what there is to tell.
        """
        messages: list[tuple[str, Parcel, list[str], str]] = []
        changed = False
        for key, entry in list(self.waiting.items()):
            parcel = self.manager.parcels.get(key)
            if parcel and not self._settled(parcel, entry, now):
                continue
            del self.waiting[key]
            changed = True
            if parcel is None or not self.manager.is_shown(parcel):
                continue  # it was not a parcel on its way after all
            true = [kind for kind in EVENT_TYPES if kind in entry["kinds"] and self._still(kind, parcel)]
            state = "|".join([*true, parcel.stage, parcel.needs, str(parcel.facts.get("action") or "")])
            if "status_changed" in true:
                # Two steps may have the same words, for example in two sorting centres.
                state += f"|{self.manager.history(parcel)[1]}" + (f"|{parcel.step}" if entry.get("step") else "")
            if not true or state == parcel.notified:
                continue
            parcel.notified, parcel.notified_day = state, dt_util.as_local(now).date().isoformat()
            step = self.manager.latest_step(parcel, now)[1] if entry.get("step") else ""
            for target, (kinds, _) in wanted.items():
                mine = [k for k in true if k in kinds]
                if mine := [k for k in URGENT if k in mine] or mine[:1]:
                    messages.append((target, parcel, mine, step))
        return messages, changed

    async def _async_send_all(self, messages: list[tuple[str, Parcel, list[str], str]]) -> None:
        texts = _texts(self.hass)
        # Worded before anything is sent, as sending takes time.
        ready = []
        for target, parcel, kinds, step in messages:
            data = self.manager.summary(parcel)
            data["status"] = step or data["status"]
            message = _ended(" ".join(wording(texts, k, data) for k in kinds))
            photo = await self.manager.async_photo(parcel) if "delivered" in kinds else None
            ready.append((target, data["display_name"] or "Parcel Butler", message, parcel.id, _picture(parcel.id, photo)))
        for target, title, message, key, picture in ready:
            try:
                await _async_send(self.hass, target, title, message, f"{DOMAIN}_{key}", self._phones_only(target), picture)
            except Exception as err:  # one phone out of reach must not stop the others
                _LOGGER.warning("A notification could not be sent to %s: %s", target, type(err).__name__)
                _LOGGER.debug("The notification failed", exc_info=True)

    def _to_remind(self, now: datetime) -> list[Parcel]:
        """The parcels that go back if nobody collects them today or tomorrow."""
        local = dt_util.as_local(now)
        if not REMIND_FROM <= local.hour < REMIND_UNTIL or self.manager.busy:
            return []
        today, found = local.date(), []
        for parcel in self.manager.shown:
            last = dt_util.parse_date((parcel.pickup_until or "")[:10])
            if parcel.stage != READY or last is None or parcel.reminded == parcel.pickup_until or parcel.id in self.waiting:
                continue
            left = (last - today).days
            # Told today already that it is there: the last day is soon enough.
            if left == 0 or (left == 1 and parcel.notified_day != today.isoformat()):
                found.append(parcel)
        return found

    @callback
    def _check_targets(self) -> None:
        """A phone that was removed would leave the user without news, and without a word."""
        for key, subentry in self.subentries.items():
            issue = f"notification_{key}"
            if all(_known(self.hass, target) for target in subentry.data[CONF_TARGETS]):
                ir.async_delete_issue(self.hass, DOMAIN, issue)
            elif self.waiting:  # something to tell
                ir.async_create_issue(
                    self.hass, DOMAIN, issue, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key="notification_target", translation_placeholders={"notification": subentry.title},
                )

    async def async_test(self, subentry: ConfigSubentry) -> None:
        """Now, and to all the targets of a notification."""
        failed = False
        for target in subentry.data[CONF_TARGETS]:
            try:
                await _async_send(self.hass, target, "Parcel Butler", _ended(_texts(self.hass)["test"]), f"{DOMAIN}_test", self._phones_only(target))
            except Exception as err:
                _LOGGER.warning("A test could not be sent to %s: %s", target, type(err).__name__)
                _LOGGER.debug("The test failed", exc_info=True)
                failed = True
        if failed:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="notification_failed")
