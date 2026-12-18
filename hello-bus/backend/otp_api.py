"""Customer login by mobile OTP, and what a logged-in customer can do: see all their tickets and
cancel one themselves.

  POST /auth/otp/send     {phone}         -> code sent by SMS/WhatsApp (notify.py)
  POST /auth/otp/verify   {phone, code}   -> {token}; the site sends it as X-Customer-Token
  POST /auth/logout
  GET  /me/bookings
  POST /me/bookings/{id}/cancel

Limits: a code lasts 5 minutes and allows 5 tries; at most 3 codes per number per 15 minutes,
30 seconds apart. With DEMO_MODE=1 the code is also returned in the reply, for local testing only.
"""
import hashlib
import hmac
import os
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

import notify
from auth import end_session, new_session, require_customer
from main import DEMO_MODE, TICKET_SQL, cancel_booking, db, refund_for

router = APIRouter()
CODE_MINUTES, MAX_TRIES, MAX_SENDS, SEND_WINDOW_MIN, RESEND_GAP_S = 5, 5, 3, 15, 30
PHONE = r"^[6-9]\d{9}$"


def _code_hash(phone: str, code: str) -> str:
    pepper = os.environ.get("OTP_SECRET") or os.environ.get("ADMIN_API_KEY", "")
    return hmac.new(pepper.encode(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


class PhoneIn(BaseModel):
    phone: str = Field(pattern=PHONE)


class CodeIn(BaseModel):
    phone: str = Field(pattern=PHONE)
    code: str = Field(pattern=r"^\d{6}$")


@router.post("/auth/otp/send")
def send_code(body: PhoneIn):
    with db() as conn:
        recent = conn.execute(
            "SELECT count(*) AS n, max(created_at) > now() - make_interval(secs => %s) AS too_soon FROM otp_codes "
            "WHERE phone = %s AND created_at > now() - make_interval(mins => %s)",
            (RESEND_GAP_S, body.phone, SEND_WINDOW_MIN)).fetchone()
        if recent["too_soon"]:
            raise HTTPException(429, "wait 30 seconds before asking for another code")
        if recent["n"] >= MAX_SENDS:
            raise HTTPException(429, "too many codes; try again in 15 minutes")
        code = f"{secrets.randbelow(1_000_000):06d}"
        conn.execute("UPDATE otp_codes SET used = TRUE WHERE phone = %s AND NOT used", (body.phone,))
        conn.execute("INSERT INTO otp_codes (phone, code_hash, expires_at) VALUES (%s,%s, now() + make_interval(mins => %s))",
                     (body.phone, _code_hash(body.phone, code), CODE_MINUTES))
    if not notify.send_otp(body.phone, code):
        raise HTTPException(502, "could not send the code, please try again")
    out = {"sent": True, "expires_in": CODE_MINUTES * 60}
    if DEMO_MODE:
        out["dev_code"] = code     # testing only
    return out


@router.post("/auth/otp/verify")
def verify_code(body: CodeIn):
    with db() as conn:
        with conn.transaction():
            row = conn.execute("SELECT id, code_hash, attempts FROM otp_codes WHERE phone = %s AND NOT used "
                               "AND expires_at > now() ORDER BY created_at DESC LIMIT 1 FOR UPDATE", (body.phone,)).fetchone()
            if not row or row["attempts"] >= MAX_TRIES:
                raise HTTPException(400, "code expired, ask for a new one")
            if not hmac.compare_digest(row["code_hash"], _code_hash(body.phone, body.code)):
                conn.execute("UPDATE otp_codes SET attempts = attempts + 1 WHERE id = %s", (row["id"],))
                ok = False
            else:
                conn.execute("UPDATE otp_codes SET used = TRUE WHERE id = %s", (row["id"],))
                token = new_session(conn, "customer", phone=body.phone)
                ok = True
    if not ok:       # outside the transaction, so the failed try is counted
        raise HTTPException(400, "wrong code")
    return {"token": token, "phone": body.phone}


@router.post("/auth/logout")
def logout(x_customer_token: str = Header(default="")):
    end_session(x_customer_token)
    return {"ok": True}


@router.get("/me/bookings")
def my_bookings(who: dict = Depends(require_customer)):
    with db() as conn:
        rows = conn.execute(TICKET_SQL + " WHERE b.passenger_phone = %s AND b.status <> 'expired' "
                                         "ORDER BY b.created_at DESC LIMIT 50", (who["phone"],)).fetchall()
        for r in rows:
            r["refund_if_cancelled"] = refund_for(conn, r["amount"], r["departs_at"])[1] if r["status"] == "confirmed" else None
    return rows


@router.post("/me/bookings/{booking_id}/cancel")
def cancel_mine(booking_id: str, who: dict = Depends(require_customer)):
    return cancel_booking(booking_id, who, phone=who["phone"])
