"""Amazon sign-in: login, device registration and session cookie renewal.

Amazon has no public API for customers. This module signs in the way Amazon's
own mobile apps do: it registers a virtual device on the account once, and then
uses the refresh token of that device to obtain website cookies whenever needed.

The sign-in flow and its parameters are adapted from aioamazondevices
(https://github.com/chemelli74/aioamazondevices), Copyright 2024 Simone Chemelli
and contributors, licensed under the Apache License 2.0. This file comes from
ha-amazon-orders (https://github.com/LordHenry76/ha-amazon-orders), Copyright
2026 LordHenry76, under the MIT License, and was changed here. See NOTICE.md.

The user signs in on Amazon's own pages, in their own browser: the password never
comes here, and any check that Amazon asks for is answered by the user.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid

import aiohttp

from . import ShopAuthError, ShopError

# Sign-in is global: every account signs in on amazon.com, whatever its country.
SIGNIN_URL = "https://www.amazon.com"
API_URL = "https://api.amazon.com"

# Identity of the virtual device. The device type is the one of Amazon's Alexa
# app for iOS; APP_NAME is the name the device gets in the user's Amazon account.
APP_NAME = "Parcel Butler"
DEVICE_TYPE = "A2IVLV5VM2W81"
APP_VERSION = "2.2.663733.0"
APP_BUNDLE_ID = "com.amazon.echo"
DEVICE_SOFTWARE_VERSION = "35602678"
CLIENT_OS = "18.5"
SDK_VERSION = "6.12.4"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36 Edg/152.0.0.0"
)
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

_AUTH_CODE_PARAM = "openid.oa2.authorization_code"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class SignIn:
    """One sign-in: the page to open in a browser, and what proves afterwards that we asked for it."""

    def __init__(self, language: str) -> None:
        """`language`: the one of the pages, such as "fr-FR"."""
        self.serial = uuid.uuid4().hex.upper()
        self.client_id = f"{self.serial}#{DEVICE_TYPE}".encode().hex()
        self.verifier = _b64url(secrets.token_bytes(32))
        self.url = f"{SIGNIN_URL}/ap/signin?" + urlencode({
            "openid.return_to": f"{SIGNIN_URL}/ap/maplanding",
            "openid.oa2.code_challenge_method": "S256",
            "openid.assoc_handle": "amzn_dp_project_dee_ios",
            "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
            "pageId": "amzn_dp_project_dee_ios",
            "accountStatusPolicy": "P1",
            "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
            "openid.mode": "checkid_setup",
            "openid.ns.oa2": "http://www.amazon.com/ap/ext/oauth/2",
            "openid.oa2.client_id": f"device:{self.client_id}",
            "language": language,
            "openid.ns.pape": "http://specs.openid.net/extensions/pape/1.0",
            "openid.oa2.code_challenge": _b64url(hashlib.sha256(self.verifier.encode()).digest()),
            "openid.oa2.scope": "device_auth_access",
            "openid.ns": "http://specs.openid.net/auth/2.0",
            "openid.pape.max_auth_age": "0",
            "openid.oa2.response_type": "code",
        })


def code_in(address: str) -> str | None:
    """The code in the address of the page where Amazon's sign-in ends. That page does not exist, which is expected."""
    try:
        values = parse_qs(urlsplit(address.strip()).query).get(_AUTH_CODE_PARAM)
    except ValueError:
        return None
    return values[0] if values else None


class AmazonAuth:
    """Turns a sign-in into an access, and renews the website session."""

    def __init__(self, session: aiohttp.ClientSession, *, api_url: str = API_URL) -> None:
        """No cookie is needed: any session does."""
        self._session = session
        self._api_url = api_url

    async def async_register(self, sign_in: SignIn, code: str) -> str:
        """Register a device on the account, with the code of a finished sign-in. Return its refresh token."""
        body = {
            "requested_extensions": ["device_info", "customer_info"],
            "cookies": {"website_cookies": [], "domain": ".amazon.com"},
            "registration_data": {
                "domain": "Device",
                "app_version": APP_VERSION,
                "device_type": DEVICE_TYPE,
                "device_name": f"%FIRST_NAME%'s%DUPE_STRATEGY_1ST%{APP_NAME}",
                "os_version": CLIENT_OS,
                "device_serial": sign_in.serial,
                "device_model": "iPhone",
                "app_name": APP_NAME,
                "software_version": DEVICE_SOFTWARE_VERSION,
            },
            "auth_data": {
                "use_global_authentication": "true",
                "client_id": sign_in.client_id,
                "authorization_code": code,
                "code_verifier": sign_in.verifier,
                "code_algorithm": "SHA-256",
                "client_domain": "DeviceLegacy",
            },
            "user_context_map": {"frc": base64.b64encode(secrets.token_bytes(313)).decode().rstrip("=")},
            "requested_token_type": [
                "bearer",
                "mac_dms",
                "website_cookies",
                "store_authentication_cookie",
            ],
        }
        status, payload = await self._api_request("/auth/register", json_body=body)
        if status != 200:
            raise ShopAuthError(
                f"Amazon refused to register the device: {_api_error(payload, status)}"
            )
        try:
            return str(payload["response"]["success"]["tokens"]["bearer"]["refresh_token"])
        except (KeyError, TypeError, AttributeError) as err:
            raise ShopAuthError(
                "The device registration answer has an unexpected format"
            ) from err

    async def async_get_cookies(self, refresh_token: str, site: str) -> dict[str, str]:
        """Exchange the refresh token for website cookies of a site.

        ``site`` is the Amazon domain of the user, e.g. ``amazon.it``. Raise
        ShopAuthError if the refresh token is no longer accepted.
        """
        payload = await self._token_request(
            refresh_token, "auth_cookies", domain=f"www.{site}"
        )
        try:
            by_domain = payload["response"]["tokens"]["cookies"]
            cookies = {
                cookie["Name"]: str(cookie["Value"]).replace('"', "")
                for domain_cookies in by_domain.values()
                for cookie in domain_cookies
            }
        except (KeyError, TypeError, AttributeError) as err:
            raise ShopAuthError(
                "The cookie exchange answer has an unexpected format"
            ) from err
        if not cookies:
            raise ShopAuthError("Amazon returned no cookies for this site")
        return cookies

    async def async_get_access_token(self, refresh_token: str, site: str) -> str:
        """Exchange the refresh token for a short-lived access token."""
        payload = await self._token_request(
            refresh_token, "access_token", domain=f"www.{site}"
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise ShopAuthError("Amazon returned no access token")
        return token

    async def async_deregister(self, refresh_token: str, site: str) -> None:
        """Remove the registered device from the user's Amazon account.

        Not verified against Amazon yet.
        """
        access_token = await self.async_get_access_token(refresh_token, site)
        status, payload = await self._api_request(
            "/auth/deregister",
            json_body={"deregister_all_existing_accounts": False},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if status != 200:
            raise ShopAuthError(
                f"Amazon refused to remove the device: {_api_error(payload, status)}"
            )

    async def _token_request(
        self, refresh_token: str, token_type: str, *, domain: str
    ) -> dict[str, Any]:
        status, payload = await self._api_request(
            "/auth/token",
            form={
                "app_name": APP_NAME,
                "app_version": APP_VERSION,
                "di.sdk.version": SDK_VERSION,
                "source_token": refresh_token,
                "package_name": APP_BUNDLE_ID,
                "di.hw.version": "iPhone",
                "platform": "iOS",
                "requested_token_type": token_type,
                "source_token_type": "refresh_token",
                "di.os.name": "iOS",
                "di.os.version": CLIENT_OS,
                "current_version": SDK_VERSION,
                "previous_version": SDK_VERSION,
                "domain": domain,
            },
        )
        if status in (400, 401, 403):
            raise ShopAuthError(
                f"Amazon refused the stored session: {_api_error(payload, status)}"
            )
        if status != 200:
            raise ShopError(
                f"Amazon answered HTTP {status} to the token request"
            )
        return payload

    async def _api_request(
        self,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        form: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """POST to Amazon's authentication API. Return status and JSON body."""
        try:
            async with self._session.post(
                f"{self._api_url}{path}",
                json=json_body,
                data=form,
                headers={"User-Agent": USER_AGENT, **(headers or {})},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                status = response.status
                text = await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ShopError(f"Cannot reach Amazon: {err!r}") from err
        try:
            payload = json.loads(text)
        except ValueError:
            payload = {}
        return status, payload if isinstance(payload, dict) else {}


def _api_error(payload: dict[str, Any], status: int) -> str:
    """Return Amazon's own description of an API error, without identifiers."""
    response = payload.get("response")
    error = response.get("error") if isinstance(response, dict) else None
    if isinstance(error, dict) and (error.get("code") or error.get("message")):
        return f"{error.get('code')}: {error.get('message')} (HTTP {status})"
    for key in ("error_description", "error"):
        if isinstance(payload.get(key), str):
            return f"{payload[key]} (HTTP {status})"
    return f"HTTP {status}"
