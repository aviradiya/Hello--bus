"""Provider-independent primitives for customer OTP challenges.

No SMS is sent from this module. Routes must call a configured provider adapter
before telling a customer that a code was sent.
"""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

OTP_LENGTH = 6
OTP_TTL_SECONDS = 300
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5


def _pepper() -> bytes:
    value = os.environ.get("OTP_PEPPER", "")
    if len(value) < 32:
        raise RuntimeError("OTP_PEPPER must be configured with at least 32 characters")
    return value.encode("utf-8")


def generate_otp() -> str:
    """Generate a cryptographically random six-digit code, preserving leading zeroes."""
    return f"{secrets.randbelow(10 ** OTP_LENGTH):0{OTP_LENGTH}d}"


def digest_otp(phone: str, otp: str, challenge_id: str) -> str:
    """Return an HMAC-SHA256 digest bound to the phone and challenge."""
    if not phone or not challenge_id or len(otp) != OTP_LENGTH or not otp.isdigit():
        raise ValueError("invalid OTP challenge input")
    message = f"hello-bus-otp:v1:{phone}:{challenge_id}:{otp}".encode("utf-8")
    return hmac.new(_pepper(), message, hashlib.sha256).hexdigest()


def verify_otp_digest(phone: str, otp: str, challenge_id: str, expected_digest: str) -> bool:
    """Constant-time digest comparison; caller enforces expiry and attempt limits."""
    try:
        actual = digest_otp(phone, otp, challenge_id)
    except (ValueError, RuntimeError):
        return False
    return secrets.compare_digest(actual, expected_digest)


def challenge_times(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Return (expires_at, resend_after) using UTC-aware timestamps."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return (
        current + timedelta(seconds=OTP_TTL_SECONDS),
        current + timedelta(seconds=OTP_RESEND_COOLDOWN_SECONDS),
    )
