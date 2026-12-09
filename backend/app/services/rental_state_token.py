"""Authenticated, purpose-specific and short-lived owner preview tokens."""

from datetime import date, datetime, timezone
from hashlib import sha256
import hmac
import json
from zoneinfo import ZoneInfo

import jwt

from app.core import security


BUSINESS_ZONE = ZoneInfo("Africa/Johannesburg")
TOKEN_LIFETIME = 30 * 60
_PURPOSE = "room-rental:vacancy-preparation:v1"
_VERSION = 1


def business_date(now: datetime) -> date:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(BUSINESS_ZONE).date()


def snapshot_bytes(values) -> bytes:
    return json.dumps(values, default=str, separators=(",", ":"), sort_keys=True).encode("utf-8")


class RentalStateSigner:
    def __init__(self, *, purpose: str = _PURPOSE) -> None:
        secret = security._get_jwt_secret().encode("utf-8")
        self._purpose = purpose
        self._signing_key = hmac.digest(secret, (purpose + ":sign").encode(), "sha256")
        self._state_key = hmac.digest(secret, (purpose + ":state").encode(), "sha256")

    def _fingerprint(self, facts) -> str:
        return hmac.new(self._state_key, snapshot_bytes(facts), sha256).hexdigest()

    def issue(self, facts, now: datetime) -> str:
        issued = int(now.timestamp())
        return jwt.encode(
            {"v": _VERSION, "aud": self._purpose, "iat": issued, "exp": issued + TOKEN_LIFETIME,
             "state": self._fingerprint(facts)},
            self._signing_key,
            algorithm="HS256",
        )

    def conflict(self, token: str, facts, now: datetime) -> str | None:
        try:
            claims = jwt.decode(
                token, self._signing_key, algorithms=["HS256"], audience=self._purpose,
                options={"require": ["exp", "iat", "v", "state"], "verify_exp": False, "verify_iat": False},
            )
        except (jwt.InvalidTokenError, UnicodeError):
            return "stale_rental_state"
        issued, expiry = claims["iat"], claims["exp"]
        fingerprint = claims["state"]
        if (
            type(issued) is not int or type(expiry) is not int or issued > int(now.timestamp())
            or expiry != issued + TOKEN_LIFETIME or claims["v"] != _VERSION
            or not isinstance(fingerprint, str) or not fingerprint.isascii() or len(fingerprint) != 64
        ):
            return "stale_rental_state"
        if now.timestamp() >= expiry:
            return "expired_preview"
        if not hmac.compare_digest(fingerprint, self._fingerprint(facts)):
            return "stale_rental_state"
        return None
