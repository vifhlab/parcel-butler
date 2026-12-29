"""Outlook sign-in with a device code: Microsoft no longer accepts passwords over IMAP."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import re
import time
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .signin import SIGNED_OUT, SignInAuthError, SignInError, is_fresh, token_from

_LOGGER = logging.getLogger(__name__)

SCOPE = "https://outlook.office.com/IMAP.AccessAsUser.All offline_access"
# Subjects and senders, without the content: enough to get the address of a mail, which IMAP does not give.
LINK_SCOPE = "https://graph.microsoft.com/Mail.ReadBasic offline_access"
# Each has its own code: Microsoft refuses both in one, at least for personal accounts.
_MESSAGES = "https://graph.microsoft.com/v1.0/me/messages"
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

    async def code(self, scope: str = SCOPE) -> Code:
        try:
            status, body = await self._post("devicecode", scope=scope)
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
                _LOGGER.warning("Microsoft refused the sign-in: %s", _reason(body))
                raise SignInError("microsoft_refused")
        raise SignInError("microsoft_expired")

    async def refresh(self, token: dict[str, Any]) -> dict[str, Any]:
        """A valid token, renewed when it expires soon."""
        return token if is_fresh(token) else await self._renew(token.get("refresh_token", ""), SCOPE)

    async def with_links(self, token: dict[str, Any]) -> dict[str, Any]:
        """The token of the mailbox, from a sign-in that allowed the links: its renewals are good for both."""
        return await self._renew(token["refresh_token"], SCOPE)

    async def link_token(self, token: dict[str, Any]) -> dict[str, Any]:
        """A token to ask for the address of a mail. SignInAuthError if the user has not allowed it."""
        return await self._renew(token.get("refresh_token", ""), LINK_SCOPE)

    async def link(self, token: dict[str, Any], message_id: str) -> str:
        """The address of a mail in Outlook on the web, empty if it is no longer there."""
        wanted = message_id.replace("'", "''")
        try:
            async with self._session.get(
                _MESSAGES, params={"$filter": f"internetMessageId eq '{wanted}'", "$select": "webLink"},
                headers={"Authorization": f"Bearer {token['access_token']}"}, timeout=ClientTimeout(total=30),
            ) as response:
                if response.status != 200:
                    raise SignInError(f"microsoft_graph_{response.status}")
                found = (await response.json(content_type=None))["value"]
                url = found[0]["webLink"] if found else ""
        except (ClientError, TimeoutError, KeyError, TypeError, ValueError) as err:
            raise SignInError("microsoft_unreachable") from err
        return url if url.startswith("https://outlook.") else ""

    async def _renew(self, refresh_token: str, scope: str) -> dict[str, Any]:
        try:
            status, body = await self._post(
                "token", grant_type="refresh_token", refresh_token=refresh_token, scope=scope
            )
        except (ClientError, TimeoutError, ValueError) as err:
            raise SignInError("microsoft_unreachable") from err
        if status == 200 and body.get("access_token"):
            return token_from(body, refresh_token)
        _LOGGER.debug("Microsoft did not renew the access: %s", _reason(body))
        if body.get("error") in SIGNED_OUT:
            raise SignInAuthError("microsoft_signed_out")
        raise SignInError("microsoft_unreachable")


def _reason(body: dict[str, Any]) -> str:
    """The error and its number, without the rest of the text, which may name the account."""
    number = re.search(r"AADSTS\d+", str(body.get("error_description", "")))
    return f"{body.get('error', '')} {number[0] if number else ''}".strip()
