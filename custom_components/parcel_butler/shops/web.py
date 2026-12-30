"""Asking the service of a carrier, and reading an answer that may lack anything."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import aiohttp

from . import ShopError
from .browser import TIMEOUT


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[dict[str, Any]]:
    """The entries of a list that say something."""
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def as_text(value: Any) -> str:
    return " ".join(str(value).split()) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""


def from_epoch(value: Any) -> datetime | None:
    """A time counted in seconds or in milliseconds. Outside of our century, it is something else."""
    try:
        seconds = float(value) if not isinstance(value, bool) else 0
    except (TypeError, ValueError):
        return None
    if seconds > 1e11:
        seconds /= 1000
    return datetime.fromtimestamp(seconds, UTC) if 1.4e9 <= seconds <= 4.1e9 else None


def from_iso(value: Any) -> datetime | None:
    try:
        when = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return when if when is None or when.tzinfo else when.replace(tzinfo=UTC)


async def async_json(
    session: aiohttp.ClientSession, name: str, method: str, url: str, headers: dict[str, str], **more: Any
) -> tuple[int, Any, Mapping[str, str]]:
    """The status, the data if there are any, and the headers of an answer. No redirection is followed: the access of the
    user only goes to this address."""
    try:
        async with session.request(
            method, url, headers={"Accept": "application/json", **headers}, timeout=TIMEOUT, allow_redirects=False, **more
        ) as response:
            try:
                data = await response.json(content_type=None)
            except ValueError:
                data = None
            return response.status, data, response.headers
    except (aiohttp.ClientError, TimeoutError) as err:
        raise ShopError(f"{name} does not answer: {type(err).__name__}") from err
