"""Online payment through PhonePe (see phonepe.py): the ticket is issued as soon as PhonePe confirms.

  POST /bookings/{id}/phonepe/start   -> creates a PhonePe order and returns the page to send the customer to
  POST /bookings/{id}/phonepe/check   -> asks PhonePe how the order ended (the site calls it on return)
  POST /webhooks/phonepe              -> PhonePe tells us the same by itself (set this URL on the dashboard)

Both check and webhook end in settle(), which is safe to run more than once for the same order.
If money arrives after the seats were lost (the hold ran out and someone else booked them, or the
trip was stopped), the money is refunded through PhonePe at once; if that fails it goes on the
admin's refund list.
"""
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request

import phonepe
from main import audit, booking_uuid, db, send_ticket, trip_is_open

router = APIRouter()
HOLD_MINUTES = 20          # seats stay held this long once the customer goes to PhonePe's page
GATEWAY = {"type": "gateway", "id": "phonepe", "name": "PhonePe", "role": None}


def _site_url() -> str:
    return os.environ.get("SITE_URL", "http://localhost:8080").rstrip("/")


@router.post("/bookings/{booking_id}/phonepe/start")
def start(booking_id: str):
    if not phonepe.enabled():
        raise HTTPException(503, "online payment is not set up")
    booking_id = booking_uuid(booking_id)
    until = datetime.now(timezone.utc) + timedelta(minutes=HOLD_MINUTES)
    moid = "HB" + booking_id.replace("-", "")[:16].upper() + secrets.token_hex(4).upper()   # unique per attempt
    with db() as conn:
        with conn.transaction():
            b = conn.execute("SELECT status, amount, seat_nos, trip_id, from_place_id FROM bookings WHERE id = %s FOR UPDATE",
                             (booking_id,)).fetchone()
            if not b:
                raise HTTPException(404, "booking not found")
            if b["status"] != "pending":
                raise HTTPException(409, "booking is not waiting for payment")
            held = conn.execute("SELECT count(*) AS n FROM trip_seats WHERE booking_id = %s AND status = 'locked' "
                                "AND locked_until > now()", (booking_id,)).fetchone()["n"]
            if held != len(b["seat_nos"]):
                raise HTTPException(409, "seat hold expired, please select seats again")
            if not trip_is_open(conn, b["trip_id"], b["from_place_id"]):
                raise HTTPException(409, "this bus is not taking bookings")
            conn.execute("UPDATE trip_seats SET locked_until = greatest(locked_until, %s) "
                         "WHERE booking_id = %s AND status = 'locked'", (until, booking_id))
            conn.execute("INSERT INTO payments (booking_id, method, amount, status, merchant_order_id) "
                         "VALUES (%s,'phonepe',%s,'started',%s)", (booking_id, b["amount"], moid))
    try:
        r = phonepe.create_payment(moid, b["amount"] * 100, f"{_site_url()}/index.html?paid={booking_id}",
                                   HOLD_MINUTES * 60, note=f"Hello Bus ticket {moid}")
    except phonepe.GatewayError as e:
        with db() as conn:
            conn.execute("UPDATE payments SET status = 'failed', decided_at = now() WHERE merchant_order_id = %s", (moid,))
        print("phonepe start failed:", e, flush=True)
        raise HTTPException(502, "could not reach the payment gateway, please try again")
    with db() as conn:
        conn.execute("UPDATE payments SET gateway_order_id = %s WHERE merchant_order_id = %s", (r.get("orderId"), moid))
    return {"redirect_url": r["redirectUrl"], "merchant_order_id": moid}


@router.post("/bookings/{booking_id}/phonepe/check")
def check(booking_id: str):
    """Ask PhonePe about this booking's open orders and settle them. Returns the booking status."""
    booking_id = booking_uuid(booking_id)
    with db() as conn:
        open_orders = conn.execute("SELECT merchant_order_id FROM payments WHERE booking_id = %s AND method = 'phonepe' "
                                   "AND status = 'started'", (booking_id,)).fetchall()
    for o in open_orders:
        try:
            s = phonepe.order_status(o["merchant_order_id"])
        except phonepe.GatewayError as e:
            print("phonepe status failed:", e, flush=True)
            continue
        settle(o["merchant_order_id"], s.get("state"), s.get("amount"), _txn(s), source="status check")
    with db() as conn:
        b = conn.execute("SELECT status, pnr FROM bookings WHERE id = %s", (booking_id,)).fetchone()
        waiting = conn.execute("SELECT 1 FROM payments WHERE booking_id = %s AND status = 'started'", (booking_id,)).fetchone()
    if not b:
        raise HTTPException(404, "booking not found")
    return {"status": b["status"], "pnr": b["pnr"], "payment_pending": bool(waiting)}


@router.post("/webhooks/phonepe")
async def webhook(request: Request):
    if not phonepe.callback_is_valid(request.headers.get("authorization", "")):
        raise HTTPException(401, "invalid callback")
    body = json.loads(await request.body())
    kind, p = body.get("type") or "", body.get("payload") or {}
    if kind in ("CHECKOUT_ORDER_COMPLETED", "CHECKOUT_ORDER_FAILED", "PG_ORDER_COMPLETED", "PG_ORDER_FAILED"):
        settle(p.get("merchantOrderId"), p.get("state"), p.get("amount"), _txn(p), source="webhook")
    elif kind.startswith("PG_REFUND_"):
        with db() as conn:
            audit(conn, GATEWAY, "refund." + kind[len("PG_REFUND_"):].lower(), p.get("originalMerchantOrderId"),
                  refund_id=p.get("merchantRefundId"), state=p.get("state"), amount_paise=p.get("amount"))
    return {"ok": True}


def _txn(p: dict):
    d = p.get("paymentDetails") or []
    return d[-1].get("transactionId") if d else None


def settle(moid: str, state: str, amount_paise, txn_id, source: str):
    """Apply PhonePe's answer for one order. Does nothing if the order was already settled."""
    if not moid or state not in ("COMPLETED", "FAILED"):
        return
    refund_needed, booking_id = None, None
    with db() as conn:
        with conn.transaction():
            p = conn.execute("SELECT id, booking_id, amount, status FROM payments WHERE merchant_order_id = %s FOR UPDATE",
                             (moid,)).fetchone()
            if not p or p["status"] != "started":
                return
            booking_id = p["booking_id"]
            if state == "FAILED":
                conn.execute("UPDATE payments SET status = 'failed', decided_at = now() WHERE id = %s", (p["id"],))
                return
            conn.execute("UPDATE payments SET status = 'verified', decided_at = now(), utr = %s WHERE id = %s",
                         (txn_id, p["id"]))
            if amount_paise != p["amount"] * 100:
                refund_needed = "amount does not match the ticket"
            else:
                b = conn.execute("SELECT status FROM bookings WHERE id = %s FOR UPDATE", (booking_id,)).fetchone()
                if b["status"] == "confirmed":
                    refund_needed = "booking was already paid"         # paid twice: give the second one back
                else:
                    from payments_api import confirm_booking
                    try:
                        with conn.transaction():                       # savepoint: a 409 leaves the payment row
                            pnr = confirm_booking(conn, booking_id)
                        audit(conn, GATEWAY, "payment.verify", pnr, merchant_order_id=moid, txn=txn_id, via=source)
                    except HTTPException as e:
                        refund_needed = e.detail
            if refund_needed:
                audit(conn, GATEWAY, "payment.late", moid, reason=refund_needed, amount=p["amount"])
    if refund_needed:
        _refund_whole(moid, booking_id, p["amount"], refund_needed)
    else:
        send_ticket(booking_id)


def _refund_whole(moid: str, booking_id, amount: int, reason: str):
    """Money came in but no ticket could be issued: send it all back."""
    try:
        r = phonepe.refund("R" + moid, moid, amount * 100)
        with db() as conn:
            conn.execute("UPDATE payments SET status = 'refunded', refund_ref = %s WHERE merchant_order_id = %s",
                         (r.get("refundId") or "R" + moid, moid))
            audit(conn, GATEWAY, "refund.sent", moid, amount=amount, reason=reason)
    except phonepe.GatewayError as e:
        print("phonepe refund failed:", e, flush=True)
        with db() as conn:     # an admin must send it by hand
            conn.execute("UPDATE bookings SET refund_amount = coalesce(refund_amount, 0) + %s, refund_status = 'due' "
                         "WHERE id = %s", (amount, booking_id))
            audit(conn, GATEWAY, "refund.failed", moid, amount=amount, reason=reason, error=str(e)[:200])


def refund_if_paid_online(booking_id: str, refund: int):
    """After a cancellation: if the ticket was paid through PhonePe, ask PhonePe to send the refund.
    Returns 'paid' when PhonePe accepted it, None when it stays on the admin's list."""
    with db() as conn:
        p = conn.execute("SELECT merchant_order_id FROM payments WHERE booking_id = %s AND method = 'phonepe' "
                         "AND status = 'verified' ORDER BY decided_at DESC LIMIT 1", (booking_id,)).fetchone()
    if not p or not phonepe.enabled():
        return None
    moid = p["merchant_order_id"]
    try:
        r = phonepe.refund("C" + moid, moid, refund * 100)
    except phonepe.GatewayError as e:
        print("phonepe refund failed:", e, flush=True)
        with db() as conn:
            audit(conn, GATEWAY, "refund.failed", moid, amount=refund, error=str(e)[:200])
        return None
    with db() as conn:
        with conn.transaction():
            conn.execute("UPDATE bookings SET refund_status = 'paid', refunded_at = now() WHERE id = %s", (booking_id,))
            conn.execute("UPDATE payments SET status = 'refunded', refund_ref = %s WHERE merchant_order_id = %s",
                         (r.get("refundId") or "C" + moid, moid))
            audit(conn, GATEWAY, "refund.sent", moid, amount=refund)
    return "paid"


def sweep():
    """Run every minute: orders nobody came back for (the customer closed the page) are asked about
    once PhonePe's own expiry has passed, so a late payment still gets its ticket or its refund."""
    if not phonepe.enabled():
        return
    with db() as conn:
        rows = conn.execute("SELECT merchant_order_id FROM payments WHERE method = 'phonepe' AND status = 'started' "
                            "AND created_at < now() - make_interval(mins => %s) ORDER BY created_at LIMIT 20",
                            (HOLD_MINUTES + 1,)).fetchall()
    for r in rows:
        try:
            s = phonepe.order_status(r["merchant_order_id"])
        except phonepe.GatewayError as e:
            print("phonepe sweep failed:", e, flush=True)
            continue
        settle(r["merchant_order_id"], s.get("state"), s.get("amount"), _txn(s), source="sweep")
