"""Outlook sign-in with a device code: Microsoft no longer accepts passwords over IMAP."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import time
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .signin import SIGNED_OUT, SignInAuthError, SignInError, is_fresh, token_from

SCOPE = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


@dataclass(frozen=True)
class Code:
    user_code: str
    url: str
    device_code: str
    interval: float
    expires_in: float


class Microsoft:
    """Token exchanges, using an app registration."""

    def __init__(self, session: ClientSession, client_id: str, tenant: str = "common") -> None:
        self._session = session
        self._client_id = client_id
        self._base = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0"

    async def _post(self, path: str, **data: str) -> tuple[int, dict[str, Any]]:
        async with self._session.post(
            f"{self._base}/{path}", data={"client_id": self._client_id, **data}, timeout=ClientTimeout(total=30)
        ) as response:
            body = await response.json(content_type=None)
            return response.status, body if isinstance(body, dict) else {}

    async def code(self) -> Code:
        try:
            status, body = await self._post("devicecode", scope=SCOPE)
            if status != 200:
                raise SignInError("microsoft_refused")
            return Code(
                body["user_code"], body["verification_uri"], body["device_code"],
                float(body.get("interval", 5)), float(body.get("expires_in", 900)),
            )
        except (ClientError, TimeoutError, KeyError, ValueError) as err:
            raise SignInError("microsoft_unreachable") from err

    async def wait(self, code: Code) -> dict[str, Any]:
        """Wait until the user has entered the code."""
        end, interval = time.monotonic() + code.expires_in, code.interval
        while time.monotonic() < end:
            await asyncio.sleep(interval)
            try:
                status, body = await self._post("token", grant_type=_GRANT, device_code=code.device_code)
            except (ClientError, TimeoutError, ValueError):
                continue
            if status == 200 and body.get("access_token"):
                return token_from(body)
            error = body.get("error")
            if error == "slow_down":
                interval += 5
            elif error == "authorization_declined":
                raise SignInError("microsoft_declined")
            elif error == "expired_token":
                break
            elif error != "authorization_pending" and status < 500 and status != 429:
                raise SignInError("microsoft_refused")
        raise SignInError("microsoft_expired")

    async def refresh(self, token: dict[str, Any]) -> dict[str, Any]:
        """A valid token, renewed when it expires soon."""
        if is_fresh(token):
            return token
        try:
            status, body = await self._post(
                "token", grant_type="refresh_token", refresh_token=token.get("refresh_token", ""), scope=SCOPE
            )
        except (ClientError, TimeoutError, ValueError) as err:
            raise SignInError("microsoft_unreachable") from err
        if status == 200 and body.get("access_token"):
            return token_from(body, token.get("refresh_token", ""))
        if body.get("error") in SIGNED_OUT:
            raise SignInAuthError("microsoft_signed_out")
        raise SignInError("microsoft_unreachable")
