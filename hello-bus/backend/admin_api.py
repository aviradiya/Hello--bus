"""Admin: onboard operators (each gets their own secret key) and record payouts.
Needs the admin X-Api-Key."""
import hashlib
import secrets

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
