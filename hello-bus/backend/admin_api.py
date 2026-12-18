"""Admin: onboard operators (each gets their own secret key) and record payouts.
Needs the admin X-Api-Key."""
import hashlib
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from main import TICKET_SQL, booking_uuid, db, require_admin_key
from money import balances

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
    """Sales, commission, payouts so far, and what is still due to each operator (see money.py)."""
    with db() as conn:
        return balances(conn)


@router.post("/operators/{op}/payouts")
def record_payout(op: int, p: PayoutIn):
    with db() as conn:
        with conn.transaction():
            if not conn.execute("SELECT 1 FROM operators WHERE id=%s", (op,)).fetchone():
                raise HTTPException(404, "operator not found")
            row = conn.execute("INSERT INTO payouts (operator_id, amount, note) VALUES (%s,%s,%s) RETURNING id",
                               (op, p.amount, p.note)).fetchone()
    return {"payout_id": row["id"]}


# ---------- refunds (cancelled tickets; the money is sent back by hand) ----------

@router.get("/refunds")
def refunds_due():
    with db() as conn:
        return conn.execute(
            """SELECT b.id, b.pnr, b.passenger_name, b.passenger_phone, b.amount, b.refund_amount, b.cancelled_at,
                      (SELECT p.utr FROM payments p WHERE p.booking_id = b.id AND p.status = 'verified' LIMIT 1) AS utr
               FROM bookings b WHERE b.refund_status = 'due' ORDER BY b.cancelled_at""").fetchall()


@router.post("/refunds/{booking_id}/paid")
def refund_paid(booking_id: str):
    booking_id = booking_uuid(booking_id)
    with db() as conn:
        with conn.transaction():
            row = conn.execute("UPDATE bookings SET refund_status = 'paid', refunded_at = now() "
                               "WHERE id = %s AND refund_status = 'due' RETURNING id", (booking_id,)).fetchone()
            if not row:
                raise HTTPException(404, "no refund due for that booking")
            conn.execute("UPDATE payments SET status = 'refunded', decided_at = now() "
                         "WHERE booking_id = %s AND status = 'verified'", (booking_id,))
    return {"ok": True}


@router.get("/tickets/{pnr}")
def find_ticket(pnr: str):
    """Find a ticket by number, for a passenger who calls to cancel."""
    with db() as conn:
        row = conn.execute(TICKET_SQL.replace("SELECT b.id,", "SELECT b.id, b.passenger_phone,", 1) +
                           " WHERE b.pnr = %s", (pnr.strip().upper(),)).fetchone()
    if not row:
        raise HTTPException(404, "ticket not found")
    return row
