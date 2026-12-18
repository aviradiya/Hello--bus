"""Who is calling: admin accounts (and the master key), customers logged in by OTP, and the audit log.

Admins log in with a username and password and get a session token. They send it in the same
X-Api-Key header the master key uses, so every admin page and API works with either:
  - a session token: actions are logged under that admin's name;
  - ADMIN_API_KEY (the master key): for first setup and emergencies, logged as "master key".
Roles: 'owner' manages the team, operators and payouts and reads the audit log; 'staff' does the
daily work (payments, refunds, tickets, places).
Only hashes of passwords, session tokens and OTP codes are stored.
"""
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException

from main import db

ADMIN_SESSION_HOURS = 12
CUSTOMER_SESSION_DAYS = 30
PBKDF2_ROUNDS = 240_000

MASTER = {"type": "master_key", "id": None, "name": "master key", "role": "owner"}
SYSTEM = {"type": "system", "id": None, "name": "system", "role": None}


# ---------- passwords and tokens ----------

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, rounds, salt, digest = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(got, digest)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn, kind: str, *, admin_id: int | None = None, phone: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    life = timedelta(hours=ADMIN_SESSION_HOURS) if kind == "admin" else timedelta(days=CUSTOMER_SESSION_DAYS)
    conn.execute("DELETE FROM sessions WHERE expires_at < now()")
    conn.execute("INSERT INTO sessions (token_hash, kind, admin_id, phone, expires_at) VALUES (%s,%s,%s,%s,%s)",
                 (token_hash(token), kind, admin_id, phone, datetime.now(timezone.utc) + life))
    return token


def end_session(token: str):
    if token:
        with db() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (token_hash(token),))


# ---------- audit log ----------

def audit(conn, actor, action: str, target=None, **details):
    """Record who did what. `actor` is a dict from the auth helpers below (anything else counts as system)."""
    a = actor if isinstance(actor, dict) else SYSTEM
    conn.execute(
        "INSERT INTO audit_log (actor_type, actor_id, actor_name, action, target, details) VALUES (%s,%s,%s,%s,%s,%s)",
        (a.get("type"), None if a.get("id") is None else str(a["id"]), a.get("name"), action,
         None if target is None else str(target), json.dumps(details, default=str)))


# ---------- admins ----------

def admin_actor(given: str):
    """The admin behind this X-Api-Key value (a session token or the master key), or None."""
    if not given:
        return None
    master = os.environ.get("ADMIN_API_KEY", "")
    if master and secrets.compare_digest(given, master):
        return dict(MASTER)
    with db() as conn:
        row = conn.execute(
            """SELECT a.id, a.name, a.username, a.role FROM sessions s JOIN admins a ON a.id = s.admin_id
               WHERE s.token_hash = %s AND s.kind = 'admin' AND s.expires_at > now() AND a.active""",
            (token_hash(given),)).fetchone()
    if not row:
        return None
    return {"type": "admin", "id": row["id"], "name": row["name"], "username": row["username"], "role": row["role"]}


def require_admin_key(x_api_key: str = Header(default="")):
    """Any logged-in admin (owner or staff), or the master key. Returns the actor."""
    actor = admin_actor(x_api_key)
    if actor is None:
        raise HTTPException(401, "invalid api key")
    return actor


def require_owner(actor: dict = Depends(require_admin_key)):
    if actor.get("role") != "owner":
        raise HTTPException(403, "only an owner can do this")
    return actor


# ---------- customers (mobile number verified by OTP) ----------

def customer_phone(token: str):
    if not token:
        return None
    with db() as conn:
        row = conn.execute("SELECT phone FROM sessions WHERE token_hash = %s AND kind = 'customer' AND expires_at > now()",
                           (token_hash(token),)).fetchone()
    return row["phone"] if row else None


def require_customer(x_customer_token: str = Header(default="")):
    phone = customer_phone(x_customer_token)
    if not phone:
        raise HTTPException(401, "please verify your mobile number")
    return {"type": "customer", "id": phone, "name": phone, "role": None, "phone": phone}
