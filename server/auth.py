from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from typing import Optional

COOKIE_NAME = "aiclass_session"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days


@dataclass(frozen=True)
class AuthConfig:
    passcode: str
    session_secret: str
    is_railway: bool
    require_passcode: bool

    @property
    def fail_closed(self) -> bool:
        """Fail closed only when REQUIRE_PASSCODE=true and CLASS_PASSCODE is missing."""
        return self.require_passcode and not self.passcode

    @property
    def passcode_active(self) -> bool:
        return bool(self.passcode)

    @classmethod
    def from_env(cls) -> "AuthConfig":
        passcode = os.environ.get("CLASS_PASSCODE", "").strip()
        session_secret = os.environ.get("SESSION_SECRET", "").strip()
        is_railway = bool(
            os.environ.get("RAILWAY_ENVIRONMENT")
            or os.environ.get("RAILWAY_PROJECT_ID")
            or os.environ.get("RAILWAY_PUBLIC_DOMAIN")
        )
        force_req = os.environ.get("REQUIRE_PASSCODE", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        return cls(
            passcode=passcode,
            session_secret=session_secret,
            is_railway=is_railway,
            require_passcode=bool(passcode) or force_req,
        )


def _derive_key(passcode: str, session_secret: str) -> bytes:
    """Derive signing key from passcode + optional secret.

    Because the passcode is mixed into the key, rotating CLASS_PASSCODE in
    Railway automatically invalidates all previously issued session cookies.
    """
    material = f"ai-class-session-v1:{passcode}:{session_secret}".encode("utf-8")
    return hashlib.sha256(material).digest()


def verify_passcode(candidate: str, expected: str) -> bool:
    if not expected:
        return False
    return hmac.compare_digest(
        candidate.strip().encode("utf-8"),
        expected.strip().encode("utf-8"),
    )


def create_session_token(
    passcode: str,
    session_secret: str = "",
    ttl_seconds: int = SESSION_TTL_SECONDS,
    now: Optional[float] = None,
) -> str:
    current = int(time.time() if now is None else now)
    expires = current + ttl_seconds
    payload = f"v1.{expires}"
    key = _derive_key(passcode, session_secret)
    sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(
    token: Optional[str],
    passcode: str,
    session_secret: str = "",
    now: Optional[float] = None,
) -> bool:
    if not token or not passcode:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    version, expires_str, sig = parts
    if version != "v1":
        return False
    try:
        expires = int(expires_str)
    except ValueError:
        return False
    current = int(time.time() if now is None else now)
    if expires < current:
        return False
    payload = f"{version}.{expires_str}"
    key = _derive_key(passcode, session_secret)
    expected_sig = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_sig, sig)


def safe_next_path(raw_next: Optional[str]) -> str:
    """Validate post-login redirect target to prevent open redirects."""
    if not raw_next:
        return "/"
    candidate = raw_next.strip()
    if not candidate.startswith("/"):
        return "/"
    if candidate.startswith("//") or "\\" in candidate:
        return "/"
    if any(ord(ch) < 32 for ch in candidate):
        return "/"
    if candidate.startswith("/unlock") or candidate.startswith("/logout"):
        return "/"
    return candidate
