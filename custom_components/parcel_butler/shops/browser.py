"""Signing in at a carrier in the user's own browser, then renewing the access.

This is the usual OAuth 2.0 sign-in of an app (authorization code with PKCE). The last page belongs to the carrier, so
Home Assistant cannot be told by itself: the user copies its address. The password never comes here, and any check that
the carrier asks for is answered by the user.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import json
import secrets
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp

from . import ShopAuthError, ShopError

TIMEOUT = aiohttp.ClientTimeout(total=30)


@dataclass(frozen=True)
class Service:
    """The sign-in of a carrier."""

    name: str
    authorize: str
    token: str
    revoke: str
    client_id: str
    """The public identifier of the carrier's app or site. There is no secret."""
    ends_at: str
    """The address of the last page."""
    scope: str
    basic: bool = False
    """The identifier goes in a header, with an empty password."""
    more: dict[str, str] = field(default_factory=dict)


class SignIn:
    """One sign-in: the page to open, and what proves afterwards that we asked for it."""

    def __init__(self, service: Service, **more: str) -> None:
        self.service = service
        self.verifier = secrets.token_urlsafe(64)
        self._state = secrets.token_urlsafe(24)
        proof = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).rstrip(b"=").decode()
        self.url = f"{service.authorize}?" + urlencode({
            "response_type": "code", "client_id": service.client_id, "redirect_uri": service.ends_at,
            "scope": service.scope, "code_challenge": proof, "code_challenge_method": "S256", "state": self._state,
            "nonce": secrets.token_urlsafe(24), **service.more, **more,
        })

    def code_in(self, address: str) -> str | None:
        """The code in the address of the last page. None: another page, or the one of another sign-in."""
        try:
            at, end = urlsplit(address.strip()), urlsplit(self.service.ends_at)
            values = parse_qs(at.query)
        except ValueError:
            return None
        if (at.scheme, at.netloc, at.path.rstrip("/")) != (end.scheme, end.netloc, end.path) or values.get("state") != [self._state]:
            return None
        return (values.get("code") or [None])[0]


def claims_in(token: Any) -> dict[str, Any]:
    """What a token says of the account. Only to name it: nothing is allowed on this basis."""
    try:
        body = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}
    return claims if isinstance(claims, dict) else {}


async def _async_post(session: aiohttp.ClientSession, service: Service, url: str, body: dict[str, str]) -> tuple[int, Any]:
    headers = {"Accept": "application/json"}
    if service.basic:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{service.client_id}:".encode()).decode()
    else:
        body = {**body, "client_id": service.client_id}
    try:
        async with session.post(url, data=body, headers=headers, timeout=TIMEOUT) as response:
            try:
                return response.status, await response.json(content_type=None)
            except ValueError:
                return response.status, None
    except (aiohttp.ClientError, TimeoutError) as err:
        raise ShopError(f"{service.name} does not answer: {type(err).__name__}") from err


async def async_tokens(session: aiohttp.ClientSession, service: Service, body: dict[str, str]) -> dict[str, Any]:
    status, answer = await _async_post(session, service, service.token, body)
    if status == 200 and isinstance(answer, dict) and answer.get("access_token"):
        return answer
    said = str(answer.get("error") or "")[:40] if isinstance(answer, dict) else ""
    if said and (status in (400, 401) or (status == 403 and said == "invalid_grant")):
        raise ShopAuthError(f"{service.name} refuses the sign-in ({said})")
    raise ShopError(f"{service.name} answered HTTP {status} to the sign-in")


async def async_exchange(session: aiohttp.ClientSession, sign_in: SignIn, code: str) -> dict[str, Any]:
    """Turn a finished sign-in into an access. A code is only good once."""
    answer = await async_tokens(session, sign_in.service, {
        "grant_type": "authorization_code", "redirect_uri": sign_in.service.ends_at, "code": code,
        "code_verifier": sign_in.verifier,
    })
    if not answer.get("refresh_token"):
        raise ShopAuthError(f"{sign_in.service.name} gives no lasting access")
    return answer


async def async_renew(session: aiohttp.ClientSession, service: Service, token: str) -> dict[str, Any]:
    return await async_tokens(session, service, {
        "grant_type": "refresh_token", "refresh_token": token, "redirect_uri": service.ends_at,
    })


async def async_revoke(session: aiohttp.ClientSession, service: Service, token: str) -> None:
    status, _ = await _async_post(session, service, service.revoke, {"token": token, "token_type_hint": "refresh_token"})
    if status != 200:
        raise ShopError(f"{service.name} answered HTTP {status}")
