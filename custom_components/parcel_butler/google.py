"""Gmail sign-in with the user's own Google key, instead of an app password.

Home Assistant receives Google's answer at its usual address, which only knows config flows: see `ParcelButlerFlow`.
"""

from __future__ import annotations

from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.config_entry_oauth2_flow import (
    MY_AUTH_CALLBACK_PATH,
    LocalOAuth2Implementation,
    async_get_redirect_uri,
)

from .const import DOMAIN
from .signin import SIGNED_OUT, SignInAuthError, SignInError, is_fresh, token_from

# Google offers nothing narrower over IMAP. Mailboxes are opened read-only.
SCOPE = "https://mail.google.com/"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def redirect_uri(hass: HomeAssistant) -> str:
    """The address to declare at Google."""
    try:
        return async_get_redirect_uri(hass)
    except RuntimeError:  # not asked from a browser
        return MY_AUTH_CALLBACK_PATH


class _Implementation(LocalOAuth2Implementation):
    """Home Assistant's own address builder, for one mailbox."""

    def __init__(self, hass: HomeAssistant, client_id: str, email: str) -> None:
        super().__init__(hass, DOMAIN, client_id, "", AUTHORIZE_URL, TOKEN_URL)
        self._email = email

    @property
    def redirect_uri(self) -> str:
        return redirect_uri(self.hass)

    @property
    def extra_authorize_data(self) -> dict[str, str]:
        # Without "consent", Google only gives a refresh token the first time.
        return {"scope": SCOPE, "access_type": "offline", "prompt": "consent", "login_hint": self._email}


async def authorize_url(hass: HomeAssistant, client_id: str, email: str, flow_id: str) -> str:
    """Google's sign-in page. Its answer goes to the config flow `flow_id`."""
    return await _Implementation(hass, client_id, email).async_generate_authorize_url(flow_id)


class Google:
    """Token exchanges, using the user's own key."""

    def __init__(self, session: ClientSession, client_id: str, client_secret: str) -> None:
        self._session = session
        self._key = {"client_id": client_id, "client_secret": client_secret}

    async def _post(self, **data: str) -> tuple[int, dict[str, Any]]:
        try:
            async with self._session.post(
                TOKEN_URL, data={**self._key, **data}, timeout=ClientTimeout(total=30)
            ) as response:
                body = await response.json(content_type=None)
                return response.status, body if isinstance(body, dict) else {}
        except (ClientError, TimeoutError, ValueError) as err:
            raise SignInError("google_unreachable") from err

    async def exchange(self, code: str, redirect: str) -> dict[str, Any]:
        """The token, from the code Google gave after the sign-in."""
        status, body = await self._post(grant_type="authorization_code", code=code, redirect_uri=redirect)
        if status == 200 and body.get("access_token") and body.get("refresh_token"):
            return token_from(body)
        raise SignInError("google_unreachable" if status >= 500 or status == 429 else "google_refused")

    async def refresh(self, token: dict[str, Any]) -> dict[str, Any]:
        """A valid token, renewed when it expires soon."""
        if is_fresh(token):
            return token
        old = token.get("refresh_token", "")
        status, body = await self._post(grant_type="refresh_token", refresh_token=old)
        if status == 200 and body.get("access_token"):
            return token_from(body, old)
        if body.get("error") in SIGNED_OUT:
            raise SignInAuthError("google_signed_out")
        raise SignInError("google_unreachable")
