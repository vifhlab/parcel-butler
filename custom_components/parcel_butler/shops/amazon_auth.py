"""Amazon sign-in: login, device registration and session cookie renewal.

Amazon has no public API for customers. This module signs in the way Amazon's
own mobile apps do: it registers a virtual device on the account once, and then
uses the refresh token of that device to obtain website cookies whenever needed.

The sign-in flow and its parameters are adapted from aioamazondevices
(https://github.com/chemelli74/aioamazondevices), Copyright 2024 Simone Chemelli
and contributors, licensed under the Apache License 2.0. This file comes from
ha-amazon-orders (https://github.com/LordHenry76/ha-amazon-orders), Copyright
2026 LordHenry76, under the MIT License, and was changed here. What tells Amazon's
latest pages apart comes from amazon-auth (https://github.com/alexdlaird/amazon-auth),
Copyright 2026 Alex Laird, under the MIT License. See NOTICE.md.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import uuid
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import aiohttp
from bs4 import BeautifulSoup, Tag
from yarl import URL

from . import ShopAuthError, ShopCaptchaError, ShopError, ShopPageError

_LOGGER = logging.getLogger(__name__)

# Sign-in is global: every account signs in on amazon.com, whatever its country.
SIGNIN_URL = "https://www.amazon.com"
API_URL = "https://api.amazon.com"

# Identity of the virtual device. The device type is the one of Amazon's Alexa
# app for iOS; APP_NAME is the name the device gets in the user's Amazon account.
APP_NAME = "Parcel Butler"
DEVICE_TYPE = "A2IVLV5VM2W81"
APP_VERSION = "2.2.663733.0"
APP_BUNDLE_ID = "com.amazon.echo"
APP_ID = "MAPiOSLib/6.0/ToHideRetailLink"
DEVICE_SOFTWARE_VERSION = "35602678"
CLIENT_OS = "18.5"
SDK_VERSION = "6.12.4"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36 Edg/152.0.0.0"
)
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)

_CLAIM_PATH = "/ax/claim"
MAX_SIGNIN_PAGES = 8
_ERROR_BOX_IDS = ("auth-error-message-box", "auth-warning-message-box")
_CAPTCHA_MARKERS = ("auth-captcha-image", "cvf-aamation-challenge-form")
_AUTH_CODE_PARAM = "openid.oa2.authorization_code"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


_AMAZON_HOST = re.compile(
    r"(?:[\w-]+\.)*amazon\.(?:com|ca|fr|de|it|es|nl|pl|se|ie|in|sg|ae|sa|co\.(?:uk|za)|com\.(?:be|tr|au|mx|br))"
)


def _client_id(serial: str) -> str:
    return f"{serial}#{DEVICE_TYPE}".encode().hex()


def _auth_code(url: str) -> str | None:
    """Return the authorization code Amazon appends to the landing URL."""
    values = parse_qs(urlsplit(url).query).get(_AUTH_CODE_PARAM)
    return values[0] if values else None


def _field(page: BeautifulSoup, name: str) -> Tag | None:
    """The field of this name that a person would fill in."""
    for element in page.find_all("input", {"name": name}):
        if element.get("type") != "hidden" and element.find_parent("form"):
            return element
    return None


def _form_of(element: Tag, page_url: str) -> tuple[str, str, dict[str, str]]:
    """Return method, target URL and hidden fields of the form that holds an element."""
    form = element.find_parent("form")
    fields = {
        str(i["name"]): str(i.get("value", ""))
        for i in form.find_all("input", {"type": "hidden"}) if i.get("name")
    }
    # Always POST: nothing that is typed must end up in an address.
    return "POST", urljoin(page_url, str(form.get("action") or "")), fields


def _is_hidden(element: Tag) -> bool:
    return any("aok-hidden" in (e.get("class") or []) for e in (element, *element.parents))


def _error_shown(page: BeautifulSoup) -> str:
    """What Amazon says is wrong, such as a password that is refused."""
    for box_id in _ERROR_BOX_IDS:
        box = page.find(id=box_id)
        if isinstance(box, Tag) and not _is_hidden(box) and (message := " ".join(box.get_text(" ").split())):
            return message
    return ""


def _describe(page: BeautifulSoup, page_url: str) -> str:
    """What identifies a page that we do not know, and nothing personal: no value, and no address in full."""
    title = " ".join(page.title.get_text().split()) if page.title else "?"
    forms = sorted({str(f.get("id") or f.get("name")) for f in page.find_all("form") if f.get("id") or f.get("name")})
    names = sorted({
        str(i["name"]) for i in page.find_all("input") if i.get("name") and i.get("type") not in ("hidden", "submit")
    })
    return f"{urlsplit(page_url).path} | {title[:80]} | {', '.join(forms[:6])} | {', '.join(names[:8])}"


def _failure(page: BeautifulSoup, page_url: str) -> ShopAuthError | ShopCaptchaError:
    """Explain why the sign-in cannot go on from this page."""
    html = str(page)
    if any(marker in html for marker in _CAPTCHA_MARKERS):
        return ShopCaptchaError("Amazon asked for a CAPTCHA during sign-in")
    if message := _error_shown(page):
        return ShopAuthError(message)
    about = _describe(page, page_url)
    _LOGGER.warning("Amazon showed a page that is not known during the sign-in: %s", about)
    return ShopPageError(about)


class AmazonAuth:
    """Signs in to Amazon and renews the website session."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        signin_url: str = SIGNIN_URL,
        api_url: str = API_URL,
    ) -> None:
        """Initialize.

        ``async_login`` needs a session with a real cookie jar, used for nothing
        else: Amazon's sign-in pages rely on cookies between one step and the next.
        The other methods send no cookies and work with any session.
        """
        self._session = session
        self._signin_url = signin_url.rstrip("/")
        self._api_url = api_url.rstrip("/")

    async def async_login(self, email: str, password: str, otp: str) -> str:
        """Sign in and register a device on the account. Return its refresh token.

        ``otp`` is the current code of the authenticator app. Raise
        ShopAuthError if Amazon refuses the credentials (its own message is
        the text of the error), ShopCaptchaError if it asks for a CAPTCHA.
        """
        if isinstance(self._session.cookie_jar, aiohttp.DummyCookieJar):
            raise TypeError("async_login needs a session with a real cookie jar")

        serial = uuid.uuid4().hex.upper()
        client_id = _client_id(serial)
        code_verifier = _b64url(secrets.token_bytes(32))
        code_challenge = _b64url(hashlib.sha256(code_verifier.encode()).digest())
        frc = self._set_app_cookies()

        page, url = await self._signin_request(
            "GET",
            f"{self._signin_url}/ap/signin",
            params={
                "openid.return_to": f"{self._signin_url}/ap/maplanding",
                "openid.oa2.code_challenge_method": "S256",
                "openid.assoc_handle": "amzn_dp_project_dee_ios",
                "openid.identity": "http://specs.openid.net/auth/2.0/identifier_select",
                "pageId": "amzn_dp_project_dee_ios",
                "accountStatusPolicy": "P1",
                "openid.claimed_id": "http://specs.openid.net/auth/2.0/identifier_select",
                "openid.mode": "checkid_setup",
                "openid.ns.oa2": "http://www.amazon.com/ap/ext/oauth/2",
                "openid.oa2.client_id": f"device:{client_id}",
                "language": "en-US",
                "openid.ns.pape": "http://specs.openid.net/extensions/pape/1.0",
                "openid.oa2.code_challenge": code_challenge,
                "openid.oa2.scope": "device_auth_access",
                "openid.ns": "http://specs.openid.net/auth/2.0",
                "openid.pape.max_auth_age": "0",
                "openid.oa2.response_type": "code",
            },
        )

        code = await self._async_pages(page, url, {"email": email, "password": password, "otpCode": otp})
        return await self._register_device(serial, client_id, code, code_verifier, frc)

    async def _async_pages(self, page: BeautifulSoup, url: str, answers: dict[str, str]) -> str:
        """Answer the pages of the sign-in, whichever Amazon shows. Return the authorization code.

        Amazon has several versions of them: one form or a page for each answer, sometimes after the offer of a
        passkey. Each answer is given once: sending a refused password again would count as another failed attempt.
        """
        email = answers["email"]
        declined = chosen = False
        for _ in range(MAX_SIGNIN_PAGES):
            if code := _auth_code(url):
                return code
            if _error_shown(page):
                break
            asked = next((n for n in ("email", "password", "otpCode") if n in answers and _field(page, n)), None)
            link = page.select_one("a[href*='selectedChallengeType=password']")
            devices = page.select("form input[name='otpDeviceContext']")
            app = next((d for d in devices if "TOTP" in str(d.get("value"))), None)
            if asked:
                method, target, fields = _form_of(_field(page, asked), url)
                form = _field(page, asked).find_parent("form")
                claim = urlsplit(target).path.startswith(_CLAIM_PATH)
                fields[asked] = answers.pop(asked)
                if asked == "email" and not claim and form.find("input", {"name": "password", "type": "password"}):
                    fields["password"] = answers.pop("password")
                elif asked == "password" and form.find("input", {"name": "email"}):
                    fields["email"] = email
                elif asked == "otpCode" and not claim:
                    fields |= {"mfaSubmit": "Submit", "rememberDevice": "false"}
                page, url = await self._signin_request(method, target, data=fields)
            elif link and "password" in answers and not declined:
                declined = True  # a passkey needs the user's own device
                page, url = await self._signin_request("GET", urljoin(url, str(link["href"])))
            elif app and "otpCode" in answers and not chosen:
                chosen = True  # among SMS and others, the authenticator app
                method, target, fields = _form_of(app, url)
                fields["otpDeviceContext"] = str(app["value"])
                page, url = await self._signin_request(method, target, data=fields)
            else:
                break
        if code := _auth_code(url):
            return code
        raise _failure(page, url)

    def _set_app_cookies(self) -> str:
        """Set the cookies Amazon's apps send while signing in. Return ``frc``."""
        frc = base64.b64encode(secrets.token_bytes(313)).decode().rstrip("=")
        map_md = {
            "device_user_dictionary": [],
            "device_registration_data": {"software_version": DEVICE_SOFTWARE_VERSION},
            "app_identifier": {"app_version": APP_VERSION, "bundle_id": APP_BUNDLE_ID},
        }
        self._session.cookie_jar.update_cookies(
            {
                "amzn-app-id": APP_ID,
                "frc": frc,
                "map-md": base64.b64encode(json.dumps(map_md).encode())
                .decode()
                .rstrip("="),
            },
            URL(self._signin_url),
        )
        return frc

    async def _signin_request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
    ) -> tuple[BeautifulSoup, str]:
        """Request a sign-in page. Return the parsed page and its final URL."""
        # The password goes where the page says: only to Amazon.
        host = urlsplit(url).netloc
        if host != urlsplit(self._signin_url).netloc and not (url.startswith("https://") and _AMAZON_HOST.fullmatch(host)):
            raise ShopError("Amazon's sign-in page leads to another site")
        try:
            async with self._session.request(
                method,
                url,
                params=params,
                data=data,
                headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US"},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                final_url = str(response.url)
                # The landing page that carries the authorization code does not
                # exist: Amazon answers 404 there, and that is expected.
                landed = _auth_code(final_url) is not None
                if response.status != 200 and not landed:
                    raise ShopError(
                        f"Amazon answered HTTP {response.status} during sign-in"
                    )
                text = await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ShopError(f"Cannot reach Amazon: {err!r}") from err
        return BeautifulSoup(text, "html.parser"), final_url

    async def _register_device(
        self, serial: str, client_id: str, code: str, code_verifier: str, frc: str
    ) -> str:
        body = {
            "requested_extensions": ["device_info", "customer_info"],
            "cookies": {"website_cookies": [], "domain": ".amazon.com"},
            "registration_data": {
                "domain": "Device",
                "app_version": APP_VERSION,
                "device_type": DEVICE_TYPE,
                "device_name": f"%FIRST_NAME%'s%DUPE_STRATEGY_1ST%{APP_NAME}",
                "os_version": CLIENT_OS,
                "device_serial": serial,
                "device_model": "iPhone",
                "app_name": APP_NAME,
                "software_version": DEVICE_SOFTWARE_VERSION,
            },
            "auth_data": {
                "use_global_authentication": "true",
                "client_id": client_id,
                "authorization_code": code,
                "code_verifier": code_verifier,
                "code_algorithm": "SHA-256",
                "client_domain": "DeviceLegacy",
            },
            "user_context_map": {"frc": frc},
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
