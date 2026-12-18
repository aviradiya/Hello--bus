"""UPI payments (GPay, PhonePe, Paytm, any UPI app) with manual verification.

Flow:
  1. POST /bookings/lock                  -> seats held 8 minutes
  2. GET  /bookings/{id}/pay-info         -> UPI link and amount; customer pays in their UPI app
  3. POST /bookings/{id}/submit-utr       -> customer types the 12-digit UPI reference; seats held 2 more hours
  4. admin checks the bank/UPI statement  -> POST /admin/payments/{id}/verify  (ticket issued)
                                             or /reject (seats released)
  5. GET  /bookings/{id}/status           -> the site polls this until confirmed

If the 2 hours run out before the admin gets to it, the payment stays on the admin's list: verify
still issues the ticket if the same seats are free, otherwise the admin refunds the customer and
closes it with /reject?refunded=true.

Money lands in the account behind UPI_VPA, so use a BUSINESS account's UPI ID, not a personal one.
Verification is by a person: nothing here proves that a UTR is real until the admin matches it
with the statement. A payment gateway (for example PhonePe Payment Gateway) would confirm
automatically and replace steps 3 and 4.
"""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from main import TICKET_SQL, audit, booking_uuid as _uid, db, require_admin_key, send_ticket, trip_is_open

UPI_VPA = os.environ.get("UPI_VPA", "")
UPI_PAYEE = os.environ.get("UPI_PAYEE_NAME", "Hello Bus")
REVIEW_HOURS = 2           # how long seats stay held while an admin checks the payment
MAX_OPEN_SUBMISSIONS = 2   # per phone number, so nobody can hold many seats with fake UTRs

router = APIRouter()
admin_router = APIRouter(prefix="/admin/payments", dependencies=[Depends(require_admin_key)])


def _held_seats(conn, booking_id: str):
    return conn.execute(
        "SELECT count(*) AS n, min(locked_until) AS until FROM trip_seats "
        "WHERE booking_id = %s AND status = 'locked' AND locked_until > now()", (booking_id,)).fetchone()


@router.get("/bookings/{booking_id}/pay-info")
def pay_info(booking_id: str):
    booking_id = _uid(booking_id)
    import phonepe
    if not UPI_VPA and not phonepe.enabled():
        raise HTTPException(503, "payments are not set up yet")
    with db() as conn:
        b = conn.execute("SELECT status, amount, seat_nos, trip_id, from_place_id FROM bookings WHERE id = %s",
                         (booking_id,)).fetchone()
        if not b:
            raise HTTPException(404, "booking not found")
        if b["status"] != "pending":
            raise HTTPException(409, "booking is not waiting for payment")
        held = _held_seats(conn, booking_id)
        if held["n"] != len(b["seat_nos"]):
            raise HTTPException(409, "seat hold expired, please select seats again")
        if not trip_is_open(conn, b["trip_id"], b["from_place_id"]):
            raise HTTPException(409, "this bus is not taking bookings")
    ref = "HB" + booking_id.replace("-", "")[:10].upper()
    out = {"amount": b["amount"], "reference": ref, "hold_until": held["until"],
           "gateway": "phonepe" if phonepe.enabled() else None, "upi_link": None, "upi_id": None, "payee": UPI_PAYEE}
    if UPI_VPA:
        params = urlencode({"pa": UPI_VPA, "pn": UPI_PAYEE, "am": f"{b['amount']:.2f}", "cu": "INR",
                            "tn": "Hello Bus ticket " + ref, "tr": ref}, quote_via=quote)
        out.update(upi_link="upi://pay?" + params, upi_id=UPI_VPA)
    return out


class UtrIn(BaseModel):
    utr: str = Field(pattern=r"^\d{12}$")


@router.post("/bookings/{booking_id}/submit-utr")
def submit_utr(booking_id: str, body: UtrIn):
    booking_id = _uid(booking_id)
    if not UPI_VPA:
        raise HTTPException(409, "pay through the payment gateway")
    until = datetime.now(timezone.utc) + timedelta(hours=REVIEW_HOURS)
    try:
        with db() as conn:
            with conn.transaction():
                b = conn.execute("SELECT status, amount, seat_nos, passenger_phone, trip_id, from_place_id FROM bookings "
                                 "WHERE id = %s FOR UPDATE", (booking_id,)).fetchone()
                if not b:
                    raise HTTPException(404, "booking not found")
                if b["status"] != "pending":
                    raise HTTPException(409, "booking is not waiting for payment")
                if _held_seats(conn, booking_id)["n"] != len(b["seat_nos"]):
                    raise HTTPException(409, "seat hold expired, please select seats again")
                if not trip_is_open(conn, b["trip_id"], b["from_place_id"]):
                    raise HTTPException(409, "this bus is not taking bookings")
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
def booking_status(booking_id: str):
    """Status and ticket details. Whoever has the booking id made the booking (it is never shown to anyone else)."""
    booking_id = _uid(booking_id)
    with db() as conn:
        b = conn.execute(TICKET_SQL + " WHERE b.id = %s", (booking_id,)).fetchone()
    if not b:
        raise HTTPException(404, "booking not found")
    return b


@router.get("/tickets/{pnr}")
def find_ticket(pnr: str, phone: str):
    """Look up a ticket by its number and the passenger's mobile number (both must match)."""
    with db() as conn:
        b = conn.execute(TICKET_SQL + " WHERE b.pnr = %s AND b.passenger_phone = %s",
                         (pnr.strip().upper(), phone.strip())).fetchone()
    if not b:
        raise HTTPException(404, "ticket not found")
    return b


# ---------- admin: check payments against the bank / UPI statement ----------

@admin_router.get("/pending")
def pending():
    with db() as conn:
        return conn.execute(
            """SELECT p.id, p.utr, p.amount, p.created_at, b.id AS booking_id, b.passenger_name, b.passenger_phone,
                      b.seat_nos, t.departs_at, cf.slug AS from_slug, ct.slug AS to_slug,
                      NOT EXISTS (SELECT 1 FROM trip_seats s WHERE s.booking_id = b.id
                                  AND s.status = 'locked' AND s.locked_until > now()) AS hold_expired
               FROM payments p
               JOIN bookings b ON b.id = p.booking_id
               JOIN trips t ON t.id = b.trip_id
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               WHERE p.status = 'submitted' AND p.method = 'upi' ORDER BY p.created_at""").fetchall()


def confirm_booking(conn, booking_id) -> str:
    """Book the booking's seats and issue the ticket number. Call inside a transaction that has the
    booking row locked. Usually the seats are still held by this booking; if the hold ran out while
    the payment waited, the same seats are taken again when nobody else has them. Raises 409 otherwise."""
    b = conn.execute("SELECT seat_nos, trip_id, from_place_id FROM bookings WHERE id = %s FOR UPDATE",
                     (booking_id,)).fetchone()
    if not trip_is_open(conn, b["trip_id"], b["from_place_id"]):
        raise HTTPException(409, "the bus has left or was stopped. Refund the customer, then reject this payment")
    got = conn.execute(
        """UPDATE trip_seats SET status = 'booked', locked_until = NULL, booking_id = %(b)s
           WHERE trip_id = %(t)s AND seat_no = ANY(%(s)s)
             AND ((booking_id = %(b)s AND status = 'locked') OR status = 'available'
                  OR (status = 'locked' AND locked_until < now()))
           RETURNING seat_no""",
        {"b": booking_id, "t": b["trip_id"], "s": b["seat_nos"]}).fetchall()
    if len(got) != len(b["seat_nos"]):
        raise HTTPException(409, "the seat hold expired and the seats were sold. Refund the customer, then reject this payment")
    return conn.execute("UPDATE bookings SET status = 'confirmed', pnr = 'HB' || nextval('pnr_seq') "
                        "WHERE id = %s RETURNING pnr", (booking_id,)).fetchone()["pnr"]


@admin_router.post("/{payment_id}/verify")
def verify(payment_id: str, actor: dict = Depends(require_admin_key)):
    payment_id = _uid(payment_id)
    with db() as conn:
        with conn.transaction():
            p = conn.execute("SELECT booking_id, status, utr, amount FROM payments WHERE id = %s FOR UPDATE",
                             (payment_id,)).fetchone()
            if not p or p["status"] != "submitted":
                raise HTTPException(404, "no payment waiting for verification")
            pnr = confirm_booking(conn, p["booking_id"])
            conn.execute("UPDATE payments SET status = 'verified', decided_at = now() WHERE id = %s", (payment_id,))
            audit(conn, actor, "payment.verify", pnr, utr=p["utr"], amount=p["amount"])
    send_ticket(p["booking_id"])
    return {"pnr": pnr}


@admin_router.post("/{payment_id}/reject")
def reject(payment_id: str, refunded: bool = False, actor: dict = Depends(require_admin_key)):
    """Close a payment that cannot be confirmed. refunded=true records that the money came in and
    was sent back; otherwise it is recorded as not received."""
    payment_id = _uid(payment_id)
    with db() as conn:
        with conn.transaction():
            p = conn.execute("SELECT booking_id, status, utr, amount FROM payments WHERE id = %s FOR UPDATE",
                             (payment_id,)).fetchone()
            if not p or p["status"] != "submitted":
                raise HTTPException(404, "no payment waiting for verification")
            conn.execute("UPDATE payments SET status = %s, decided_at = now() WHERE id = %s",
                         ("refunded" if refunded else "rejected", payment_id))
            conn.execute("UPDATE bookings SET status = 'expired' WHERE id = %s", (p["booking_id"],))
            conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                         "WHERE booking_id = %s AND status = 'locked'", (p["booking_id"],))
            audit(conn, actor, "payment.refunded" if refunded else "payment.reject", p["utr"],
                  amount=p["amount"], booking=str(p["booking_id"]))
    return {"ok": True}
