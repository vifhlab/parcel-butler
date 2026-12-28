"""What the Microsoft and Google sign-ins share."""

from __future__ import annotations

import time
from typing import Any


class SignInError(Exception):
    """Sign-in failed. The text is the message key."""


class SignInAuthError(SignInError):
    """The authorization expired or was revoked: sign in again."""


SIGNED_OUT = ("invalid_grant", "interaction_required", "unauthorized_client", "invalid_client")
"""Answers to a renewal that only a new sign-in solves."""


def is_fresh(token: dict[str, Any]) -> bool:
    return token.get("expires_at", 0) > time.time() + 120


def token_from(body: dict[str, Any], old_refresh: str = "") -> dict[str, Any]:
    return {
        "access_token": body["access_token"],
        "refresh_token": body.get("refresh_token") or old_refresh,
        "expires_at": time.time() + int(body.get("expires_in", 3600)),
    }
