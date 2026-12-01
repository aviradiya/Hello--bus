"""Admin: onboard operators (each gets their own secret key) and record payouts.
Needs the admin X-Api-Key."""
import hashlib
import secrets

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from main import db, require_admin_key

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])


class OperatorIn(BaseModel):
    name_gu: str = Field(min_length=2, max_length=80)
    name_en: str = Field(min_length=2, max_length=80)
    phone: str | None = Field(default=None, pattern=r"^[6-9]\d{9}$")
    commission_pct: float = Field(default=10.0, ge=0, le=50)


@router.post("/operators")
def create_operator(o: OperatorIn):
    """Returns the operator's key ONCE. Only its hash is stored, so a lost key means rotate."""
    key = secrets.token_urlsafe(24)
    with db() as conn:
        row = conn.execute(
            "INSERT INTO operators (name_gu,name_en,phone,commission_pct,api_key_hash) VALUES (%s,%s,%s,%s,%s) RETURNING id",
            (o.name_gu, o.name_en, o.phone, o.commission_pct, hashlib.sha256(key.encode()).hexdigest())).fetchone()
    return {"operator_id": row["id"], "api_key": key}


@router.post("/operators/{op}/rotate-key")
def rotate_key(op: int):
    key = secrets.token_urlsafe(24)
    with db() as conn:
        row = conn.execute("UPDATE operators SET api_key_hash=%s WHERE id=%s RETURNING id",
                           (hashlib.sha256(key.encode()).hexdigest(), op)).fetchone()
    if not row:
        raise HTTPException(404, "operator not found")
    return {"operator_id": op, "api_key": key}


class PayoutIn(BaseModel):
    amount: int = Field(gt=0)
    note: str | None = None


@router.get("/operators")
def operator_balances():
    """Confirmed sales, commission, payouts so far, and what is still due to each operator."""
    with db() as conn:
        return conn.execute("""
          SELECT o.id, o.name_gu, o.name_en, o.commission_pct, o.active,
                 coalesce(s.sales,0) AS sales,
                 round(coalesce(s.sales,0) * o.commission_pct / 100)::int AS commission,
                 coalesce(p.paid,0) AS paid,
                 (coalesce(s.sales,0) - round(coalesce(s.sales,0) * o.commission_pct / 100)::int - coalesce(p.paid,0)) AS due
          FROM operators o
          LEFT JOIN (SELECT b.operator_id, sum(bk.amount)::int AS sales FROM bookings bk
                     JOIN trips t ON t.id = bk.trip_id JOIN buses b ON b.id = t.bus_id
                     WHERE bk.status = 'confirmed' GROUP BY b.operator_id) s ON s.operator_id = o.id
          LEFT JOIN (SELECT operator_id, sum(amount)::int AS paid FROM payouts GROUP BY operator_id) p ON p.operator_id = o.id
          ORDER BY o.id""").fetchall()


@router.post("/operators/{op}/payouts")
def record_payout(op: int, p: PayoutIn):
    with db() as conn:
        with conn.transaction():
            if not conn.execute("SELECT 1 FROM operators WHERE id=%s", (op,)).fetchone():
                raise HTTPException(404, "operator not found")
            row = conn.execute("INSERT INTO payouts (operator_id, amount, note) VALUES (%s,%s,%s) RETURNING id",
                               (op, p.amount, p.note)).fetchone()
    return {"payout_id": row["id"]}


class CancellationDecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class RefundCompletionIn(BaseModel):
    payment_reference: str = Field(min_length=4, max_length=100)
    note: str | None = Field(default=None, max_length=500)


@router.get("/customer-cancellations")
def list_customer_cancellations(status: str = "pending_review"):
    """Admin queue; defaults to requests awaiting a decision."""
    allowed = {"pending_review", "approved", "rejected"}
    if status not in allowed:
        raise HTTPException(422, "invalid cancellation request status")
    with db() as conn:
        return conn.execute(
            """SELECT cr.id AS request_id, cr.booking_id, cr.customer_phone, cr.reason,
                      cr.status, cr.requested_at, cr.reviewed_at, cr.review_note,
                      b.pnr, b.passenger_name, b.amount, b.seat_nos, b.status AS booking_status,
                      t.departs_at, cf.name_gu AS from_city_gu, ct.name_gu AS to_city_gu
               FROM customer_cancellation_requests cr
               JOIN bookings b ON b.id = cr.booking_id
               JOIN trips t ON t.id = b.trip_id
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               WHERE cr.status = %s
               ORDER BY cr.requested_at ASC LIMIT 200""",
            (status,),
        ).fetchall()


@router.post("/customer-cancellations/{request_id}/approve")
def approve_customer_cancellation(request_id: str, body: CancellationDecisionIn):
    """Approve cancellation and queue a manual refund; this endpoint never sends money."""
    import uuid
    try:
        rid = uuid.UUID(request_id)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "cancellation request not found")
    with db() as conn:
        with conn.transaction():
            req = conn.execute(
                """SELECT cr.id, cr.booking_id, cr.status, b.status AS booking_status,
                          b.amount, t.departs_at
                   FROM customer_cancellation_requests cr
                   JOIN bookings b ON b.id = cr.booking_id
                   JOIN trips t ON t.id = b.trip_id
                   WHERE cr.id = %s FOR UPDATE OF cr, b""",
                (rid,),
            ).fetchone()
            if not req:
                raise HTTPException(404, "cancellation request not found")
            if req["status"] != "pending_review" or req["booking_status"] != "confirmed":
                raise HTTPException(409, "request is no longer eligible for approval")
            if req["departs_at"] <= datetime.now(timezone.utc):
                raise HTTPException(409, "departure has passed; cancellation cannot be approved")
            hours = (req["departs_at"] - datetime.now(timezone.utc)).total_seconds() / 3600
            policy = conn.execute(
                """SELECT refund_pct FROM cancellation_policies
                   WHERE hours_before <= %s ORDER BY hours_before DESC LIMIT 1""",
                (max(hours, 0),),
            ).fetchone()
            pct = policy["refund_pct"] if policy else 0
            verified_payment = conn.execute(
                """SELECT coalesce(sum(amount),0) AS paid FROM payments
                   WHERE booking_id = %s AND status = 'verified'""",
                (req["booking_id"],),
            ).fetchone()["paid"]
            refundable_base = min(int(req["amount"]), int(verified_payment))
            refund_amount = refundable_base * pct // 100
            conn.execute(
                """UPDATE customer_cancellation_requests
                   SET status='approved', reviewed_at=now(), review_note=%s WHERE id=%s""",
                (body.note, rid),
            )
            conn.execute("UPDATE bookings SET status='cancelled' WHERE id=%s", (req["booking_id"],))
            conn.execute(
                """UPDATE trip_seats SET status='available', locked_until=NULL, booking_id=NULL
                   WHERE booking_id=%s""",
                (req["booking_id"],),
            )
            refund_status = "pending_manual" if refund_amount > 0 else "not_required"
            conn.execute(
                """INSERT INTO customer_refunds
                   (cancellation_request_id, booking_id, amount, status, admin_note)
                   VALUES (%s,%s,%s,%s,%s)""",
                (rid, req["booking_id"], refund_amount, refund_status, body.note),
            )
    return {
        "status": "approved",
        "booking_status": "cancelled",
        "refund_amount": refund_amount,
        "refund_status": refund_status,
        "message": "Cancellation approved. Any refund must be sent manually and then recorded.",
    }


@router.post("/customer-cancellations/{request_id}/reject")
def reject_customer_cancellation(request_id: str, body: CancellationDecisionIn):
    import uuid
    try:
        rid = uuid.UUID(request_id)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "cancellation request not found")
    with db() as conn:
        with conn.transaction():
            req = conn.execute(
                """SELECT id, status FROM customer_cancellation_requests
                   WHERE id=%s FOR UPDATE""",
                (rid,),
            ).fetchone()
            if not req:
                raise HTTPException(404, "cancellation request not found")
            if req["status"] != "pending_review":
                raise HTTPException(409, "request is no longer pending")
            conn.execute(
                """UPDATE customer_cancellation_requests
                   SET status='rejected', reviewed_at=now(), review_note=%s WHERE id=%s""",
                (body.note, rid),
            )
    return {"status": "rejected", "booking_unchanged": True}


@router.get("/customer-refunds")
def list_customer_refunds(status: str = "pending_manual"):
    if status not in {"pending_manual", "marked_refunded", "not_required"}:
        raise HTTPException(422, "invalid refund status")
    with db() as conn:
        return conn.execute(
            """SELECT r.id AS refund_id, r.booking_id, r.amount, r.status,
                      r.payment_reference, r.created_at, r.completed_at, r.admin_note,
                      cr.customer_phone, b.pnr
               FROM customer_refunds r
               JOIN customer_cancellation_requests cr ON cr.id = r.cancellation_request_id
               JOIN bookings b ON b.id = r.booking_id
               WHERE r.status=%s ORDER BY r.created_at ASC LIMIT 200""",
            (status,),
        ).fetchall()


@router.post("/customer-refunds/{refund_id}/mark-refunded")
def mark_customer_refund_completed(refund_id: str, body: RefundCompletionIn):
    """Record a refund already sent outside Hello Bus; does not initiate a transfer."""
    import uuid
    try:
        fid = uuid.UUID(refund_id)
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "refund record not found")
    with db() as conn:
        with conn.transaction():
            row = conn.execute(
                "SELECT id, status FROM customer_refunds WHERE id=%s FOR UPDATE",
                (fid,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "refund record not found")
            if row["status"] != "pending_manual":
                raise HTTPException(409, "refund is not awaiting manual completion")
            conn.execute(
                """UPDATE customer_refunds
                   SET status='marked_refunded', payment_reference=%s,
                       completed_at=now(), admin_note=%s WHERE id=%s""",
                (body.payment_reference, body.note, fid),
            )
    return {"status": "marked_refunded", "message": "Manual refund record updated; no money was transferred by this API."}
