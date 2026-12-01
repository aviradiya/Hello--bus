"""UPI payments (GPay, PhonePe, Paytm, any UPI app) with manual verification.

Flow:
  1. POST /bookings/lock                  -> seats held 8 minutes
  2. GET  /bookings/{id}/pay-info         -> UPI link and amount; customer pays in their UPI app
  3. POST /bookings/{id}/submit-utr       -> customer types the 12-digit UPI reference; seats held 2 more hours
  4. admin checks the bank/UPI statement  -> POST /admin/payments/{id}/verify  (ticket issued)
                                             or /reject (seats released)
  5. GET  /bookings/{id}/status           -> the site polls this until confirmed

Money lands in the account behind UPI_VPA, so use a BUSINESS account's UPI ID, not a personal one.
Verification is by a person: nothing here proves that a UTR is real until the admin matches it
with the statement. A payment gateway (for example PhonePe Payment Gateway) would confirm
automatically and replace steps 3 and 4.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from main import db, require_admin_key, verify_booking_token

UPI_VPA = os.environ.get("UPI_VPA", "")
UPI_PAYEE = os.environ.get("UPI_PAYEE_NAME", "Hello Bus")
REVIEW_HOURS = 2           # how long seats stay held while an admin checks the payment
MAX_OPEN_SUBMISSIONS = 2   # per phone number, so nobody can hold many seats with fake UTRs

router = APIRouter()
admin_router = APIRouter(prefix="/admin/payments", dependencies=[Depends(require_admin_key)])


def _uid(value: str | uuid.UUID) -> str:
    try:
        # psycopg returns UUID objects for UUID columns; HTTP path params arrive as strings.
        return str(value if isinstance(value, uuid.UUID) else uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "booking not found")


def _held_seats(conn, booking_id: str):
    return conn.execute(
        "SELECT count(*) AS n, min(locked_until) AS until FROM trip_seats "
        "WHERE booking_id = %s AND status = 'locked' AND locked_until > now()", (booking_id,)).fetchone()


@router.get("/bookings/{booking_id}/pay-info")
def pay_info(booking_id: str, x_booking_token: str = Header(default="", alias="X-Booking-Token")):
    booking_id = _uid(booking_id)
    verify_booking_token(booking_id, x_booking_token)
    if not UPI_VPA:
        raise HTTPException(503, "payments are not set up yet")
    with db() as conn:
        b = conn.execute("SELECT status, amount, seat_nos FROM bookings WHERE id = %s", (booking_id,)).fetchone()
        if not b:
            raise HTTPException(404, "booking not found")
        if b["status"] != "pending":
            raise HTTPException(409, "booking is not waiting for payment")
        held = _held_seats(conn, booking_id)
        if held["n"] != len(b["seat_nos"]):
            raise HTTPException(409, "seat hold expired, please select seats again")
    ref = "HB" + booking_id.replace("-", "")[:10].upper()
    params = urlencode({"pa": UPI_VPA, "pn": UPI_PAYEE, "am": f"{b['amount']:.2f}", "cu": "INR",
                        "tn": "Hello Bus ticket " + ref, "tr": ref}, quote_via=quote)
    return {"upi_link": "upi://pay?" + params, "upi_id": UPI_VPA, "payee": UPI_PAYEE,
            "amount": b["amount"], "reference": ref, "hold_until": held["until"]}


class UtrIn(BaseModel):
    utr: str = Field(pattern=r"^\d{12}$")


@router.post("/bookings/{booking_id}/submit-utr")
def submit_utr(booking_id: str, body: UtrIn, x_booking_token: str = Header(default="", alias="X-Booking-Token")):
    booking_id = _uid(booking_id)
    verify_booking_token(booking_id, x_booking_token)
    until = datetime.now(timezone.utc) + timedelta(hours=REVIEW_HOURS)
    try:
        with db() as conn:
            with conn.transaction():
                b = conn.execute("SELECT status, amount, seat_nos, passenger_phone FROM bookings "
                                 "WHERE id = %s FOR UPDATE", (booking_id,)).fetchone()
                if not b:
                    raise HTTPException(404, "booking not found")
                if b["status"] != "pending":
                    raise HTTPException(409, "booking is not waiting for payment")
                if _held_seats(conn, booking_id)["n"] != len(b["seat_nos"]):
                    raise HTTPException(409, "seat hold expired, please select seats again")
                open_n = conn.execute("SELECT count(*) AS n FROM bookings WHERE passenger_phone = %s "
                                      "AND status = 'payment_submitted'", (b["passenger_phone"],)).fetchone()["n"]
                if open_n >= MAX_OPEN_SUBMISSIONS:
                    raise HTTPException(429, "too many payments waiting for verification")
                conn.execute("INSERT INTO payments (booking_id, utr, amount, status) VALUES (%s,%s,%s,'submitted')",
                             (booking_id, body.utr, b["amount"]))
                conn.execute("UPDATE trip_seats SET locked_until = %s WHERE booking_id = %s AND status = 'locked'",
                             (until, booking_id))
                conn.execute("UPDATE bookings SET status = 'payment_submitted' WHERE id = %s", (booking_id,))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "this UTR number was already used")
    return {"status": "payment_submitted", "review_until": until}


@router.get("/bookings/{booking_id}/status")
def booking_status(booking_id: str, x_booking_token: str = Header(default="", alias="X-Booking-Token")):
    booking_id = _uid(booking_id)
    verify_booking_token(booking_id, x_booking_token)
    with db() as conn:
        b = conn.execute("SELECT status, pnr, amount, seat_nos FROM bookings WHERE id = %s", (booking_id,)).fetchone()
    if not b:
        raise HTTPException(404, "booking not found")
    return b


# ---------- admin: check payments against the bank / UPI statement ----------

@admin_router.get("/pending")
def pending():
    with db() as conn:
        return conn.execute(
            """SELECT p.id, p.utr, p.amount, p.created_at, b.id AS booking_id, b.passenger_name, b.passenger_phone,
                      b.seat_nos, t.departs_at, cf.slug AS from_slug, ct.slug AS to_slug
               FROM payments p
               JOIN bookings b ON b.id = p.booking_id
               JOIN trips t ON t.id = b.trip_id
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               WHERE p.status = 'submitted' ORDER BY p.created_at""").fetchall()


@admin_router.post("/{payment_id}/verify")
def verify(payment_id: str):
    payment_id = _uid(payment_id)
    with db() as conn:
        with conn.transaction():
            p = conn.execute("SELECT booking_id, status FROM payments WHERE id = %s FOR UPDATE", (payment_id,)).fetchone()
            if not p or p["status"] != "submitted":
                raise HTTPException(404, "no payment waiting for verification")
            b = conn.execute("SELECT seat_nos FROM bookings WHERE id = %s FOR UPDATE", (p["booking_id"],)).fetchone()
            if _held_seats(conn, p["booking_id"])["n"] != len(b["seat_nos"]):
                raise HTTPException(409, "the seat hold expired. Refund the customer, then reject this payment")
            conn.execute("UPDATE payments SET status = 'verified', decided_at = now() WHERE id = %s", (payment_id,))
            conn.execute("UPDATE trip_seats SET status = 'booked', locked_until = NULL WHERE booking_id = %s",
                         (p["booking_id"],))
            row = conn.execute("UPDATE bookings SET status = 'confirmed', pnr = 'HB' || nextval('pnr_seq') "
                               "WHERE id = %s RETURNING pnr", (p["booking_id"],)).fetchone()
    # TODO: send SMS / WhatsApp ticket here.
    return {"pnr": row["pnr"]}


@admin_router.post("/{payment_id}/reject")
def reject(payment_id: str):
    payment_id = _uid(payment_id)
    with db() as conn:
        with conn.transaction():
            p = conn.execute("SELECT booking_id, status FROM payments WHERE id = %s FOR UPDATE", (payment_id,)).fetchone()
            if not p or p["status"] != "submitted":
                raise HTTPException(404, "no payment waiting for verification")
            conn.execute("UPDATE payments SET status = 'rejected', decided_at = now() WHERE id = %s", (payment_id,))
            conn.execute("UPDATE bookings SET status = 'expired' WHERE id = %s", (p["booking_id"],))
            conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                         "WHERE booking_id = %s", (p["booking_id"],))
    return {"ok": True}
