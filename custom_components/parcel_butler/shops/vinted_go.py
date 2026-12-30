"""Vinted Go: the parcels that an account receives.

The addresses and the sign-in come from ha-vinted-go (https://github.com/ha-parcel-integrations/ha-vinted-go), Copyright
2026 ha-vinted-go contributors, MIT License. See NOTICE.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import aiohttp

from ..const import DELIVERED, REGISTERED
from ..parcels import article_mark
from . import NAMES, VINTED_GO, ShopAuthError, ShopError, ShopParcel, check_fields

API = "https://carrier.vintedgo.com/members"
TIMEOUT = aiohttp.ClientTimeout(total=30)
CARRIER = "vinted-go"


def token_in(text: str) -> str:
    """The token of the link received by mail, or the token itself."""
    text = text.strip()
    if "token=" not in text:
        return text
    return (parse_qs(urlsplit(text).query).get("token") or [text.split("token=", 1)[1].split("&", 1)[0]])[0]


def parcel_from(shipment: dict[str, Any]) -> ShopParcel | None:
    """A parcel to receive. Those the user sent are left out."""
    number = shipment.get("tracking_code")
    if shipment.get("contact_type") != "recipient" or not isinstance(number, str) or not number:
        return None
    # Finished without being delivered (lost, sent back...): the carrier's own page says what happened.
    done = shipment.get("status_group") == "completed"
    delivered = shipment.get("resolution") == "delivered"
    return ShopParcel(
        key=number, shop=NAMES[VINTED_GO], number=number.upper(), carrier=CARRIER, done=done or delivered,
        contents=str(shipment.get("content_title") or "")[:160],
        ended=str(shipment.get("last_tracking_event_at") or "") if done or delivered else "",
        stage=DELIVERED if delivered else None if done else REGISTERED,
    )


class VintedGo:
    """An account at Vinted Go. Its refresh token changes: `keep` saves the new one."""

    def __init__(self, data: Mapping[str, Any], keep: Callable[[str], None] | None = None) -> None:
        self.token: str = data.get("token", "")
        self._keep = keep
        self._session_token = ""
        self.unknown: set[str] = set()

    async def _async_request(
        self, session: aiohttp.ClientSession, method: str, path: str, body: dict[str, str] | None = None
    ) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {self._session_token}"} if body is None else {}
        try:
            async with session.request(method, API + path, json=body, headers=headers, timeout=TIMEOUT) as response:
                try:
                    return response.status, await response.json(content_type=None)
                except ValueError:
                    return response.status, None
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ShopError(f"Vinted Go does not answer: {type(err).__name__}") from err

    async def async_send_link(self, session: aiohttp.ClientSession, email: str) -> None:
        """Have Vinted Go send the sign-in link."""
        status, _ = await self._async_request(session, "POST", "/registrations", {"email": email})
        if status != 200:
            raise ShopError(f"Vinted Go answered HTTP {status}")

    async def async_sign_in(self, session: aiohttp.ClientSession, link: str) -> str:
        """Use the link received by mail. Returns the token to keep."""
        await self._async_tokens(session, "/registrations/confirm", {"token": token_in(link)})
        return self.token

    async def _async_tokens(self, session: aiohttp.ClientSession, path: str, body: dict[str, str]) -> None:
        status, answer = await self._async_request(session, "POST", path, body)
        if status in (400, 401, 403, 404, 422):
            raise ShopAuthError(f"Vinted Go refuses the sign-in (HTTP {status})")
        if status != 200 or not isinstance(answer, dict) or not (answer.get("session_token") and answer.get("refresh_token")):
            raise ShopError(f"Vinted Go answered HTTP {status} to the sign-in")
        self._session_token, changed = answer["session_token"], answer["refresh_token"] != self.token
        self.token = answer["refresh_token"]
        if changed and self._keep:
            self._keep(self.token)

    async def async_read(self, session: aiohttp.ClientSession, done: set[str], now: datetime) -> list[ShopParcel]:
        """The parcels to receive, without those in `done`."""
        for _ in range(2):
            if not self._session_token:
                await self._async_tokens(session, "/sessions/refresh", {"refresh_token": self.token})
            status, answer = await self._async_request(session, "GET", "/shipments")
            if status != 401:
                break
            self._session_token = ""
        else:
            raise ShopAuthError("Vinted Go refuses a renewed session")
        if status != 200 or not isinstance(answer, list):
            raise ShopError(f"Vinted Go answered HTTP {status}")
        listed = [shipment for shipment in answer if isinstance(shipment, dict)]
        check_fields(NAMES[VINTED_GO], listed, "tracking_code", "contact_type")
        found = [p for shipment in listed if (p := parcel_from(shipment))]
        moving = [article_mark(p.contents) for p in found if not p.done]
        return [
            replace(p, alone=moving.count(article_mark(p.contents)) == (0 if p.done else 1))
            for p in found if p.key not in done
        ]

    async def async_sign_out(self, session: aiohttp.ClientSession) -> None:
        await self._async_request(session, "DELETE", "/sessions", {"refresh_token": self.token})
