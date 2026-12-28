"""Outlook sign-in with a device code: Microsoft no longer accepts passwords over IMAP."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import time
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

SCOPE = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


class MicrosoftError(Exception):
    """Sign-in failed. The text is the message key."""


class MicrosoftAuthError(MicrosoftError):
    """The authorization expired or was revoked: sign in again."""


@dataclass(frozen=True)
class Code:
    user_code: str
    url: str
    device_code: str
    interval: float
    expires_in: float


class Microsoft:
    """Token exchanges, using the user's own app registration."""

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
                raise MicrosoftError("microsoft_refused")
            return Code(
                body["user_code"], body["verification_uri"], body["device_code"],
                float(body.get("interval", 5)), float(body.get("expires_in", 900)),
            )
        except (ClientError, TimeoutError, KeyError, ValueError) as err:
            raise MicrosoftError("microsoft_unreachable") from err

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
                return _token(body, "")
            error = body.get("error")
            if error == "slow_down":
                interval += 5
            elif error == "authorization_declined":
                raise MicrosoftError("microsoft_declined")
            elif error == "expired_token":
                break
            elif error != "authorization_pending" and status < 500 and status != 429:
                raise MicrosoftError("microsoft_refused")
        raise MicrosoftError("microsoft_expired")

    async def refresh(self, token: dict[str, Any]) -> dict[str, Any]:
        """A valid token, renewed when it expires soon."""
        if token.get("expires_at", 0) > time.time() + 120:
            return token
        try:
            status, body = await self._post(
                "token", grant_type="refresh_token", refresh_token=token.get("refresh_token", ""), scope=SCOPE
            )
        except (ClientError, TimeoutError, ValueError) as err:
            raise MicrosoftError("microsoft_unreachable") from err
        if status == 200 and body.get("access_token"):
            return _token(body, token.get("refresh_token", ""))
        if body.get("error") in ("invalid_grant", "interaction_required", "unauthorized_client", "invalid_client"):
            raise MicrosoftAuthError("microsoft_signed_out")
        raise MicrosoftError("microsoft_unreachable")


def _token(body: dict[str, Any], old_refresh: str) -> dict[str, Any]:
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or old_refresh,
        "expires_at": time.time() + int(body.get("expires_in", 3600)),
    }
