"""Admin: team accounts and login, operators and payouts, refunds, ticket lookup, audit log.

Every call needs X-Api-Key: an admin's session token (from POST /admin/login) or the master
ADMIN_API_KEY. Owner-only: the team, operators, payouts and the audit log. See auth.py.
"""
import hashlib
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from auth import audit, check_password, end_session, hash_password, new_session, require_owner
from main import TICKET_SQL, booking_uuid, db, require_admin_key
from money import balances

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])
login_router = APIRouter(prefix="/admin")      # no key needed: this is how you get one
MAX_FAILED_LOGINS, LOCK_MINUTES = 5, 15


# ---------- login ----------

class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


@login_router.post("/login")
def login(body: LoginIn):
    user = body.username.strip().lower()
    with db() as conn:
        with conn.transaction():
            failed = conn.execute("SELECT count(*) AS n FROM audit_log WHERE action = 'admin.login_failed' AND target = %s "
                                  "AND at > now() - make_interval(mins => %s)", (user, LOCK_MINUTES)).fetchone()["n"]
            if failed >= MAX_FAILED_LOGINS:
                raise HTTPException(429, "too many wrong passwords; try again in 15 minutes")
            a = conn.execute("SELECT id, name, role, password_hash, active FROM admins WHERE username = %s", (user,)).fetchone()
            ok = bool(a and a["active"] and check_password(body.password, a["password_hash"]))
            if ok:
                token = new_session(conn, "admin", admin_id=a["id"])
                audit(conn, {"type": "admin", "id": a["id"], "name": a["name"]}, "admin.login", user)
            else:
                audit(conn, {"type": "anonymous", "id": None, "name": None}, "admin.login_failed", user)
    if not ok:
        raise HTTPException(401, "wrong username or password")
    return {"token": token, "name": a["name"], "role": a["role"]}


@router.post("/logout")
def logout(x_api_key: str = Header(default="")):
    end_session(x_api_key)
    return {"ok": True}


@router.get("/me")
def me(actor: dict = Depends(require_admin_key)):
    return actor


# ---------- team (owner only) ----------

class AdminIn(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,40}$")
    name: str = Field(min_length=2, max_length=80)
    role: str = Field(pattern="^(owner|staff)$")
    password: str = Field(min_length=10, max_length=200)


class AdminChange(BaseModel):
    active: bool | None = None
    role: str | None = Field(default=None, pattern="^(owner|staff)$")
    password: str | None = Field(default=None, min_length=10, max_length=200)


class OwnPassword(BaseModel):
    old: str
    new: str = Field(min_length=10, max_length=200)


@router.get("/admins")
def list_admins(actor: dict = Depends(require_owner)):
    with db() as conn:
        return conn.execute("SELECT id, username, name, role, active, created_at FROM admins ORDER BY id").fetchall()


@router.post("/admins")
def add_admin(body: AdminIn, actor: dict = Depends(require_owner)):
    user = body.username.lower()
    with db() as conn:
        with conn.transaction():
            row = conn.execute("INSERT INTO admins (username, name, role, password_hash) VALUES (%s,%s,%s,%s) "
                               "ON CONFLICT (username) DO NOTHING RETURNING id",
                               (user, body.name, body.role, hash_password(body.password))).fetchone()
            if not row:
                raise HTTPException(409, "that username is taken")
            audit(conn, actor, "admin.create", user, role=body.role)
    return {"admin_id": row["id"]}


@router.post("/admins/{admin_id}")
def change_admin(admin_id: int, body: AdminChange, actor: dict = Depends(require_owner)):
    with db() as conn:
        with conn.transaction():
            a = conn.execute("SELECT username, role, active FROM admins WHERE id = %s FOR UPDATE", (admin_id,)).fetchone()
            if not a:
                raise HTTPException(404, "admin not found")
            losing_owner = a["role"] == "owner" and a["active"] and (body.active is False or body.role == "staff")
            if losing_owner and conn.execute("SELECT count(*) AS n FROM admins WHERE role = 'owner' AND active")\
                    .fetchone()["n"] <= 1:
                raise HTTPException(409, "keep at least one active owner")
            if body.active is not None:
                conn.execute("UPDATE admins SET active = %s WHERE id = %s", (body.active, admin_id))
            if body.role is not None:
                conn.execute("UPDATE admins SET role = %s WHERE id = %s", (body.role, admin_id))
            if body.password is not None:
                conn.execute("UPDATE admins SET password_hash = %s WHERE id = %s", (hash_password(body.password), admin_id))
            if body.active is False or body.password is not None:
                conn.execute("DELETE FROM sessions WHERE admin_id = %s", (admin_id,))    # log them out everywhere
            audit(conn, actor, "admin.change", a["username"], active=body.active, role=body.role,
                  password_reset=body.password is not None)
    return {"ok": True}


@router.post("/me/password")
def change_own_password(body: OwnPassword, actor: dict = Depends(require_admin_key)):
    if actor["type"] != "admin":
        raise HTTPException(409, "the master key has no password; change ADMIN_API_KEY instead")
    with db() as conn:
        with conn.transaction():
            a = conn.execute("SELECT password_hash FROM admins WHERE id = %s FOR UPDATE", (actor["id"],)).fetchone()
            if not check_password(body.old, a["password_hash"]):
                raise HTTPException(400, "current password is wrong")
            conn.execute("UPDATE admins SET password_hash = %s WHERE id = %s", (hash_password(body.new), actor["id"]))
            audit(conn, actor, "admin.password", actor.get("username"))
    return {"ok": True}


@router.get("/audit")
def audit_log(limit: int = 200, action: str | None = None, actor: dict = Depends(require_owner)):
    with db() as conn:
        return conn.execute("SELECT id, at, actor_type, actor_id, actor_name, action, target, details FROM audit_log "
                            "WHERE (%(a)s::text IS NULL OR action LIKE %(a)s || '%%') ORDER BY at DESC LIMIT %(n)s",
                            {"a": action, "n": max(1, min(limit, 1000))}).fetchall()


# ---------- operators and payouts (owner only) ----------

class OperatorIn(BaseModel):
    name_gu: str = Field(min_length=2, max_length=80)
    name_en: str = Field(min_length=2, max_length=80)
    phone: str | None = Field(default=None, pattern=r"^[6-9]\d{9}$")
    commission_pct: float = Field(default=10.0, ge=0, le=50)


@router.post("/operators")
def create_operator(o: OperatorIn, actor: dict = Depends(require_owner)):
    """Returns the operator's key ONCE. Only its hash is stored, so a lost key means rotate."""
    key = secrets.token_urlsafe(24)
    with db() as conn:
        with conn.transaction():
            row = conn.execute(
                "INSERT INTO operators (name_gu,name_en,phone,commission_pct,api_key_hash) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                (o.name_gu, o.name_en, o.phone, o.commission_pct, hashlib.sha256(key.encode()).hexdigest())).fetchone()
            audit(conn, actor, "operator.create", row["id"], name=o.name_en, commission_pct=o.commission_pct)
    return {"operator_id": row["id"], "api_key": key}


@router.post("/operators/{op}/rotate-key")
def rotate_key(op: int, actor: dict = Depends(require_owner)):
    key = secrets.token_urlsafe(24)
    with db() as conn:
        with conn.transaction():
            row = conn.execute("UPDATE operators SET api_key_hash=%s WHERE id=%s RETURNING id",
                               (hashlib.sha256(key.encode()).hexdigest(), op)).fetchone()
            if not row:
                raise HTTPException(404, "operator not found")
            audit(conn, actor, "operator.rotate_key", op)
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
def record_payout(op: int, p: PayoutIn, actor: dict = Depends(require_owner)):
    with db() as conn:
        with conn.transaction():
            if not conn.execute("SELECT 1 FROM operators WHERE id=%s", (op,)).fetchone():
                raise HTTPException(404, "operator not found")
            row = conn.execute("INSERT INTO payouts (operator_id, amount, note) VALUES (%s,%s,%s) RETURNING id",
                               (op, p.amount, p.note)).fetchone()
            audit(conn, actor, "payout.record", op, amount=p.amount, note=p.note)
    return {"payout_id": row["id"]}


# ---------- refunds (cancelled tickets; the money is sent back by hand) ----------

@router.get("/refunds")
def refunds_due():
    with db() as conn:
        return conn.execute(
            """SELECT b.id, b.pnr, b.passenger_name, b.passenger_phone, b.amount, b.refund_amount, b.cancelled_at,
                      (SELECT p.utr FROM payments p WHERE p.booking_id = b.id AND p.status = 'verified' LIMIT 1) AS utr,
                      (SELECT p.method FROM payments p WHERE p.booking_id = b.id AND p.status = 'verified' LIMIT 1) AS method
               FROM bookings b WHERE b.refund_status = 'due' ORDER BY b.cancelled_at""").fetchall()


@router.post("/refunds/{booking_id}/paid")
def refund_paid(booking_id: str, actor: dict = Depends(require_admin_key)):
    booking_id = booking_uuid(booking_id)
    with db() as conn:
        with conn.transaction():
            row = conn.execute("UPDATE bookings SET refund_status = 'paid', refunded_at = now() "
                               "WHERE id = %s AND refund_status = 'due' RETURNING pnr, refund_amount", (booking_id,)).fetchone()
            if not row:
                raise HTTPException(404, "no refund due for that booking")
            conn.execute("UPDATE payments SET status = 'refunded', decided_at = now() "
                         "WHERE booking_id = %s AND status = 'verified'", (booking_id,))
            audit(conn, actor, "refund.paid", row["pnr"] or booking_id, amount=row["refund_amount"])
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
