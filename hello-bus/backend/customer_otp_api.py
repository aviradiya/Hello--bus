"""Customer OTP request/verify API.

SMS is disabled until a real provider adapter is configured. No code is returned
from this API. Successful verification creates a short-lived opaque session token.
"""
import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from main import db
from otp_service import (
    OTP_MAX_ATTEMPTS, OTP_TTL_SECONDS, challenge_times,
    digest_otp, generate_otp, verify_otp_digest,
)
from sms_provider import SmsDeliveryError, deliver_otp

router = APIRouter(prefix="/customer/otp")
SESSION_TTL_SECONDS = 12 * 60 * 60
PHONE_HOURLY_LIMIT = 3
PHONE_DAILY_LIMIT = 5
IP_HOURLY_LIMIT = 10


def get_sms_provider():
    """Return None until a reviewed, configured provider adapter is installed."""
    return None


def _pepper() -> bytes:
    value = os.environ.get("OTP_PEPPER", "")
    if len(value) < 32:
        raise HTTPException(503, "OTP service is not configured")
    return value.encode("utf-8")


def _ip_digest(request: Request) -> str:
    # Do not trust X-Forwarded-For here. Configure trusted proxy handling separately.
    ip = request.client.host if request.client else "unknown"
    return hashlib.sha256(_pepper() + ip.encode("utf-8")).hexdigest()


class OtpRequestIn(BaseModel):
    phone: str = Field(pattern=r"^[6-9]\d{9}$")
    purpose: str = Field(default="booking", pattern=r"^(booking|account|cancellation)$")


class OtpVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    phone: str = Field(pattern=r"^[6-9]\d{9}$")
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/request", status_code=202)
def request_otp(body: OtpRequestIn, request: Request):
    pepper = _pepper()
    ip_hash = _ip_digest(request)
    provider = get_sms_provider()
    if provider is None:
        raise HTTPException(503, "SMS service is not configured yet")

    challenge_id = uuid.uuid4()
    code = generate_otp()
    expires_at, resend_after = challenge_times()
    digest = digest_otp(body.phone, code, str(challenge_id))
    try:
        with db() as conn:
            with conn.transaction():
                # Serialize requests for this phone so parallel calls cannot bypass limits.
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                             ("otp:" + body.phone,))
                counts = conn.execute(
                    """SELECT
                         count(*) FILTER (WHERE requested_at > now() - interval '1 hour') AS hour_n,
                         count(*) FILTER (WHERE requested_at > now() - interval '24 hours') AS day_n,
                         max(requested_at) AS last_at
                       FROM customer_otp_request_events WHERE phone = %s""",
                    (body.phone,),
                ).fetchone()
                ip_count = conn.execute(
                    "SELECT count(*) AS n FROM customer_otp_request_events "
                    "WHERE ip_hash = %s AND requested_at > now() - interval '1 hour'",
                    (ip_hash,),
                ).fetchone()["n"]
                if counts["last_at"] and counts["last_at"] + timedelta(seconds=60) > datetime.now(timezone.utc):
                    raise HTTPException(429, "please wait before requesting another OTP")
                if counts["hour_n"] >= PHONE_HOURLY_LIMIT or counts["day_n"] >= PHONE_DAILY_LIMIT or ip_count >= IP_HOURLY_LIMIT:
                    raise HTTPException(429, "OTP request limit reached")
                # Delivery occurs before a challenge is persisted. A failed send leaves no usable challenge.
                deliver_otp(provider, phone=body.phone, code=code, purpose=body.purpose)
                conn.execute(
                    """INSERT INTO customer_otp_challenges
                       (id, phone, otp_digest, purpose, expires_at, resend_after, max_attempts)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (challenge_id, body.phone, digest, body.purpose, expires_at, resend_after, OTP_MAX_ATTEMPTS),
                )
                conn.execute(
                    "INSERT INTO customer_otp_request_events (phone, ip_hash) VALUES (%s,%s)",
                    (body.phone, ip_hash),
                )
    except SmsDeliveryError:
        raise HTTPException(503, "OTP delivery failed; please try again later")
    return {"challenge_id": str(challenge_id), "expires_in_seconds": OTP_TTL_SECONDS,
            "resend_after_seconds": 60}


@router.post("/verify")
def verify_otp(body: OtpVerifyIn):
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    with db() as conn:
        with conn.transaction():
            challenge = conn.execute(
                """SELECT id, phone, otp_digest, expires_at, attempts_used, max_attempts,
                          verified_at, consumed_at
                   FROM customer_otp_challenges WHERE id = %s FOR UPDATE""",
                (body.challenge_id,),
            ).fetchone()
            if (not challenge or challenge["phone"] != body.phone or challenge["verified_at"]
                    or challenge["consumed_at"] or challenge["expires_at"] <= now
                    or challenge["attempts_used"] >= challenge["max_attempts"]):
                raise HTTPException(400, "OTP is invalid or expired")
            valid = verify_otp_digest(body.phone, body.code, str(body.challenge_id), challenge["otp_digest"])
            if not valid:
                attempts = challenge["attempts_used"] + 1
                conn.execute(
                    """UPDATE customer_otp_challenges
                       SET attempts_used = %s,
                           consumed_at = CASE WHEN %s >= max_attempts THEN now() ELSE consumed_at END
                       WHERE id = %s""",
                    (attempts, attempts, body.challenge_id),
                )
            else:
                conn.execute(
                    "UPDATE customer_otp_challenges SET verified_at = now(), consumed_at = now() WHERE id = %s",
                    (body.challenge_id,),
                )
                conn.execute(
                    "INSERT INTO customer_sessions (phone, token_hash, expires_at) VALUES (%s,%s,%s)",
                    (body.phone, token_hash, now + timedelta(seconds=SESSION_TTL_SECONDS)),
                )
    if not valid:
        raise HTTPException(400, "OTP is invalid or expired")
    return {"verified": True, "customer_session": token, "expires_in_seconds": SESSION_TTL_SECONDS}


def require_customer_session(authorization: str = "") -> str:
    """Validate a bearer customer session and return its verified phone number."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "customer session required")
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db() as conn:
        row = conn.execute(
            """SELECT phone FROM customer_sessions
               WHERE token_hash = %s AND revoked_at IS NULL AND expires_at > now()""",
            (token_hash,),
        ).fetchone()
    if not row:
        raise HTTPException(401, "customer session expired or invalid")
    return row["phone"]


@router.get("/me")
def customer_me(authorization: str = Header(default="", alias="Authorization")):
    phone = require_customer_session(authorization)
    return {"verified": True, "phone": phone}


@router.get("/bookings")
def customer_bookings(authorization: str = Header(default="", alias="Authorization")):
    """Return only bookings belonging to the phone verified in this session."""
    phone = require_customer_session(authorization)
    with db() as conn:
        rows = conn.execute(
            """SELECT b.id, b.pnr, b.passenger_name, b.status, b.amount, b.seat_nos,
                      b.created_at, t.departs_at, cf.name_gu AS from_city_gu,
                      ct.name_gu AS to_city_gu
               FROM bookings b
               JOIN trips t ON t.id = b.trip_id
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               WHERE b.passenger_phone = %s
               ORDER BY b.created_at DESC LIMIT 100""",
            (phone,),
        ).fetchall()
    return {"bookings": rows}


@router.post("/logout")
def customer_logout(authorization: str = Header(default="", alias="Authorization")):
    """Revoke the current session; the opaque token is never stored in plaintext."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "customer session required")
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with db() as conn:
        cur = conn.execute(
            "UPDATE customer_sessions SET revoked_at = now() "
            "WHERE token_hash = %s AND revoked_at IS NULL AND expires_at > now()",
            (token_hash,),
        )
    if cur.rowcount != 1:
        raise HTTPException(401, "customer session expired or invalid")
    return {"logged_out": True}


class CancellationRequestIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


@router.post("/bookings/{booking_id}/cancellation-request", status_code=202)
def request_customer_cancellation(
    booking_id: uuid.UUID,
    body: CancellationRequestIn,
    authorization: str = Header(default="", alias="Authorization"),
):
    """Record a cancellation request; never cancel or refund money automatically."""
    phone = require_customer_session(authorization)
    with db() as conn:
        with conn.transaction():
            booking = conn.execute(
                """SELECT b.id, b.status, b.passenger_phone, b.amount, t.departs_at
                   FROM bookings b JOIN trips t ON t.id = b.trip_id
                   WHERE b.id = %s FOR UPDATE OF b""",
                (booking_id,),
            ).fetchone()
            if not booking:
                raise HTTPException(404, "booking not found")
            if booking["passenger_phone"] != phone:
                raise HTTPException(403, "booking does not belong to this verified phone")
            if booking["status"] != "confirmed":
                raise HTTPException(409, "only confirmed bookings can be requested for cancellation")
            if booking["departs_at"] <= datetime.now(timezone.utc):
                raise HTTPException(409, "departure has already passed")
            existing = conn.execute(
                """SELECT id FROM customer_cancellation_requests
                   WHERE booking_id = %s AND status = 'pending_review'""",
                (booking_id,),
            ).fetchone()
            if existing:
                raise HTTPException(409, "a cancellation request is already under review")
            hours = (booking["departs_at"] - datetime.now(timezone.utc)).total_seconds() / 3600
            policy = conn.execute(
                """SELECT refund_pct FROM cancellation_policies
                   WHERE hours_before <= %s ORDER BY hours_before DESC LIMIT 1""",
                (max(hours, 0),),
            ).fetchone()
            refund_pct = policy["refund_pct"] if policy else 0
            refund_preview = booking["amount"] * refund_pct // 100
            row = conn.execute(
                """INSERT INTO customer_cancellation_requests
                   (booking_id, customer_phone, reason)
                   VALUES (%s,%s,%s) RETURNING id, status, requested_at""",
                (booking_id, phone, body.reason),
            ).fetchone()
    return {
        "request_id": str(row["id"]),
        "status": row["status"],
        "requested_at": row["requested_at"],
        "refund_preview_amount": refund_preview,
        "refund_preview_pct": refund_pct,
        "message": "Request received; ticket remains confirmed until reviewed",
    }
