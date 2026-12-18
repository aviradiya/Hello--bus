"""Hello Bus API (FastAPI + PostgreSQL via psycopg 3).

Run:  uvicorn main:app --reload
Env:  DATABASE_URL, ADMIN_API_KEY, UPI_VPA, UPI_PAYEE_NAME, CORS_ORIGINS, REQUIRE_OTP,
      SMS_PROVIDER and WHATSAPP_* (notify.py), PHONEPE_* and SITE_URL (phonepe.py); DEMO_MODE=1 only for testing
"""
import hashlib
from contextlib import asynccontextmanager
import os
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/hellobus")
DEMO_MODE = os.environ.get("DEMO_MODE", "") == "1"   # lets the site confirm bookings without a payment
LOCK_MINUTES = 8
# 1 = a customer must verify their mobile number by OTP before holding seats (turn on once SMS works).
REQUIRE_OTP = os.environ.get("REQUIRE_OTP", "") == "1"
MAX_PENDING_HOLDS = 3   # seat holds one phone number can have open at once (no OTP yet, so this is a soft limit)

def _expiry_loop():
    """Every minute, free seats whose hold ran out and close payments nobody verified."""
    import time
    while True:
        try:
            release_expired_locks()
        except Exception as e:  # keep the job alive; the next minute retries
            print("expiry job failed:", e)
        try:
            import gateway
            gateway.sweep()
        except Exception as e:
            print("gateway sweep failed:", e)
        time.sleep(60)


@asynccontextmanager
async def lifespan(_app):
    import threading
    threading.Thread(target=_expiry_loop, daemon=True).start()
    import notify
    if REQUIRE_OTP and not notify.is_real() and not DEMO_MODE:
        print("WARNING: REQUIRE_OTP=1 but SMS_PROVIDER is 'console': OTP codes only appear in this log, "
              "customers will not receive them. Set SMS_PROVIDER=whatsapp (see notify.py) or turn REQUIRE_OTP off.", flush=True)
    yield


app = FastAPI(title="Hello Bus API", lifespan=lifespan)
# CORS_ORIGINS is a comma-separated list, e.g. https://hellobus.in. Defaults to the local sites only;
# set it to the real site address in production.
CORS_ORIGINS = [o.strip() for o in os.environ.get(
    "CORS_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080,http://localhost:5500,http://127.0.0.1:5500").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS,
                   allow_methods=["GET", "POST", "PUT", "PATCH"], allow_headers=["Content-Type", "X-Api-Key", "X-Customer-Token"])


def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


# Admin accounts, customer sessions and the audit log (auth.py uses db() above).
from auth import (admin_actor, audit, customer_phone, require_admin_key,  # noqa: E402,F401
                  require_customer, require_owner)


def operator_id_for_key(given: str):
    """The operator whose secret key this is (keys are stored as sha256), or None."""
    if not given:
        return None
    h = hashlib.sha256(given.encode()).hexdigest()
    with db() as conn:
        row = conn.execute("SELECT id FROM operators WHERE api_key_hash = %s AND active", (h,)).fetchone()
    return row["id"] if row else None


def require_operator_key(x_api_key: str = Header(default=""), op: int | None = None):
    """Each operator has their own key. If the URL names an operator ({op}), it must be the key's owner."""
    oid = operator_id_for_key(x_api_key)
    if oid is None or (op is not None and op != oid):
        raise HTTPException(401, "invalid api key")
    return oid


def booking_uuid(value: str | uuid.UUID) -> str:
    """A booking or payment id as text; anything that is not a UUID is simply 'not found'."""
    try:
        # psycopg returns UUID objects for UUID columns; HTTP path params arrive as strings.
        return str(value if isinstance(value, uuid.UUID) else uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(404, "booking not found")


def trip_is_open(conn, trip_id: int, from_place_id: int | None = None) -> bool:
    """True while the trip still runs, its operator is active, and the bus has not yet left the
    passenger's boarding point (the first stop, or from_place_id for a village booking)."""
    row = conn.execute(
        """SELECT t.status = 'scheduled' AND o.active
                  AND t.departs_at + make_interval(mins => coalesce(fs.offset_min, 0)) > now() AS open
           FROM trips t JOIN buses b ON b.id = t.bus_id JOIN operators o ON o.id = b.operator_id
           LEFT JOIN trip_stops fs ON fs.trip_id = t.id AND fs.place_id = %s
           WHERE t.id = %s""", (from_place_id, trip_id)).fetchone()
    return bool(row and row["open"])


# Everything a ticket shows. For a village-to-village booking the times and places are the stops'.
TICKET_SQL = """
  SELECT b.id, b.status, b.pnr, b.amount, b.seat_nos, b.passenger_name, b.created_at,
         b.refund_amount, b.refund_status,
         coalesce(t.departs_at + make_interval(mins => fs.offset_min), t.departs_at) AS departs_at,
         coalesce(t.departs_at + make_interval(mins => ts.offset_min), t.arrives_at) AS arrives_at,
         bus.bus_type, o.name_gu AS operator_gu, o.name_en AS operator_en,
         coalesce(fp.name_gu, cf.name_gu) AS from_gu, coalesce(fp.name_en, cf.name_en) AS from_en,
         coalesce(tp.name_gu, ct.name_gu) AS to_gu, coalesce(tp.name_en, ct.name_en) AS to_en,
         coalesce(bp.name_gu, fp.name_gu) AS board_gu, coalesce(bp.name_en, fp.name_en) AS board_en,
         coalesce(dp.name_gu, tp.name_gu) AS drop_gu, coalesce(dp.name_en, tp.name_en) AS drop_en
  FROM bookings b
  JOIN trips t ON t.id = b.trip_id
  JOIN routes r ON r.id = t.route_id
  JOIN cities cf ON cf.id = r.from_city_id
  JOIN cities ct ON ct.id = r.to_city_id
  JOIN buses bus ON bus.id = t.bus_id
  JOIN operators o ON o.id = bus.operator_id
  LEFT JOIN places fp ON fp.id = b.from_place_id
  LEFT JOIN places tp ON tp.id = b.to_place_id
  LEFT JOIN trip_stops fs ON fs.trip_id = b.trip_id AND fs.place_id = b.from_place_id
  LEFT JOIN trip_stops ts ON ts.trip_id = b.trip_id AND ts.place_id = b.to_place_id
  LEFT JOIN boarding_points bp ON bp.id = b.board_point_id
  LEFT JOIN boarding_points dp ON dp.id = b.drop_point_id
"""


# ---------- what the site should offer ----------

@app.get("/config")
def site_config():
    import notify
    import phonepe
    return {"otp_required": REQUIRE_OTP, "otp_available": True, "sms_real": notify.is_real(), "channel": notify.channel(),
            "gateway": "phonepe" if phonepe.enabled() else None,
            "manual_upi": bool(os.environ.get("UPI_VPA")), "demo": DEMO_MODE}


# ---------- search ----------

@app.get("/cities")
def cities():
    with db() as conn:
        return conn.execute("SELECT slug, name_gu, name_en FROM cities ORDER BY id").fetchall()


@app.get("/search")
def search(from_city: str, to_city: str, on: date):
    """Trips for a route on a date (Asia/Kolkata), with seats still available."""
    sql = """
      SELECT t.id AS trip_id, o.name_gu AS operator_gu, o.name_en AS operator_en,
             b.bus_type, b.layout, t.departs_at, t.arrives_at, t.base_fare,
             count(s.*) FILTER (
               WHERE s.status = 'available' OR (s.status = 'locked' AND s.locked_until < now())
             ) AS seats_left
      FROM trips t
      JOIN routes r ON r.id = t.route_id
      JOIN cities cf ON cf.id = r.from_city_id AND cf.slug = %(f)s
      JOIN cities ct ON ct.id = r.to_city_id AND ct.slug = %(t)s
      JOIN buses b ON b.id = t.bus_id
      JOIN operators o ON o.id = b.operator_id AND o.active
      JOIN trip_seats s ON s.trip_id = t.id
      WHERE t.status = 'scheduled'
        AND (t.departs_at AT TIME ZONE 'Asia/Kolkata')::date = %(d)s
        AND t.departs_at > now()
      GROUP BY t.id, o.id, b.id
      ORDER BY t.departs_at
    """
    with db() as conn:
        return conn.execute(sql, {"f": from_city, "t": to_city, "d": on}).fetchall()


@app.get("/trips/{trip_id}/seats")
def seats(trip_id: int):
    with db() as conn:
        rows = conn.execute(
            """SELECT seat_no, price,
                      CASE WHEN status = 'locked' AND locked_until < now() THEN 'available'
                           ELSE status END AS status
               FROM trip_seats WHERE trip_id = %s ORDER BY length(seat_no), seat_no""",
            (trip_id,),
        ).fetchall()
        points = conn.execute(
            """SELECT p.id, p.name_gu, p.name_en, c.slug AS city
               FROM boarding_points p JOIN cities c ON c.id = p.city_id
               WHERE p.city_id IN (SELECT from_city_id FROM routes r JOIN trips t ON t.route_id = r.id WHERE t.id = %(t)s
                                   UNION SELECT to_city_id FROM routes r JOIN trips t ON t.route_id = r.id WHERE t.id = %(t)s)""",
            {"t": trip_id},
        ).fetchall()
    if not rows:
        raise HTTPException(404, "trip not found")
    return {"seats": rows, "points": points}


# ---------- booking: lock seats ----------

class LockRequest(BaseModel):
    trip_id: int
    seat_nos: list[str] = Field(min_length=1, max_length=6)
    passenger_name: str = Field(min_length=2, max_length=80)
    passenger_phone: str = Field(pattern=r"^[6-9]\d{9}$")
    board_point_id: int | None = None
    drop_point_id: int | None = None
    from_place_id: int | None = None   # stop-wise booking (village to village)
    to_place_id: int | None = None


@app.post("/bookings/lock")
def lock_seats(req: LockRequest, x_customer_token: str = Header(default="")):
    """Atomically lock seats. If any seat is taken, nothing is locked (409)."""
    if REQUIRE_OTP and customer_phone(x_customer_token) != req.passenger_phone:
        raise HTTPException(401, "please verify your mobile number")
    until = datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)
    if (req.from_place_id is None) != (req.to_place_id is None):
        raise HTTPException(422, "give both from_place_id and to_place_id")
    with db() as conn:
        with conn.transaction():
            trip = conn.execute("SELECT route_id FROM trips WHERE id = %s", (req.trip_id,)).fetchone()
            if not trip:
                raise HTTPException(404, "trip not found")
            if not trip_is_open(conn, req.trip_id, req.from_place_id):
                raise HTTPException(409, "this bus is not taking bookings")
            open_holds = conn.execute(
                "SELECT count(*) AS n FROM bookings WHERE passenger_phone = %s AND status = 'pending' "
                "AND created_at > now() - make_interval(mins => %s)", (req.passenger_phone, LOCK_MINUTES)).fetchone()["n"]
            if open_holds >= MAX_PENDING_HOLDS:
                raise HTTPException(429, "too many seat holds for this phone number")
            for pid, end, kinds in ((req.board_point_id, "from_city_id", "('board','both')"),
                                    (req.drop_point_id, "to_city_id", "('drop','both')")):
                if pid is not None and not conn.execute(
                        f"""SELECT 1 FROM boarding_points p JOIN routes r ON r.{end} = p.city_id
                            WHERE p.id = %s AND r.id = %s AND p.kind IN {kinds}""",
                        (pid, trip["route_id"])).fetchone():
                    raise HTTPException(422, "boarding or dropping point is not on this route")
            seg_fare = None
            if req.from_place_id is not None:
                # The seat stays held for the whole trip; only the price follows the stops.
                seg = conn.execute(
                    """SELECT sf.fare FROM stop_fares sf
                       JOIN trip_stops a ON a.trip_id = sf.trip_id AND a.place_id = sf.from_place_id
                       JOIN trip_stops z ON z.trip_id = sf.trip_id AND z.place_id = sf.to_place_id
                       WHERE sf.trip_id = %s AND sf.from_place_id = %s AND sf.to_place_id = %s
                         AND a.can_board AND z.can_drop AND a.stop_order < z.stop_order""",
                    (req.trip_id, req.from_place_id, req.to_place_id)).fetchone()
                if not seg:
                    raise HTTPException(422, "this bus does not run between those stops")
                seg_fare = seg["fare"]
            booking = conn.execute(
                """INSERT INTO bookings (trip_id, passenger_name, passenger_phone,
                                         board_point_id, drop_point_id, from_place_id, to_place_id, amount)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,0) RETURNING id""",
                (req.trip_id, req.passenger_name, req.passenger_phone,
                 req.board_point_id, req.drop_point_id, req.from_place_id, req.to_place_id),
            ).fetchone()
            locked = conn.execute(
                """UPDATE trip_seats
                   SET status = 'locked', locked_until = %(u)s, booking_id = %(b)s
                   WHERE trip_id = %(t)s AND seat_no = ANY(%(s)s)
                     AND (status = 'available' OR (status = 'locked' AND locked_until < now()))
                   RETURNING seat_no, price""",
                {"u": until, "b": booking["id"], "t": req.trip_id, "s": req.seat_nos},
            ).fetchall()
            if len(locked) != len(set(req.seat_nos)):
                # Raising inside conn.transaction() rolls back the booking row and any partial locks.
                raise HTTPException(409, "one or more seats are no longer available")
            amount = seg_fare * len(locked) if seg_fare is not None else sum(r["price"] for r in locked)
            conn.execute("UPDATE bookings SET amount = %s, seat_nos = %s WHERE id = %s",
                         (amount, sorted(r["seat_no"] for r in locked), booking["id"]))
    return {"booking_id": booking["id"], "amount": amount, "lock_expires_at": until}


@app.post("/bookings/{booking_id}/demo-confirm")
def demo_confirm(booking_id: str):
    """Testing only (DEMO_MODE=1): confirms a locked booking with no payment.
    Real bookings use the UPI flow in payments_api.py."""
    if not DEMO_MODE:
        raise HTTPException(404, "not found")
    booking_id = booking_uuid(booking_id)
    with db() as conn:
        with conn.transaction():
            b = conn.execute("SELECT status, amount, seat_nos, trip_id, from_place_id FROM bookings "
                             "WHERE id = %s FOR UPDATE", (booking_id,)).fetchone()
            if not b or b["status"] != "pending":
                raise HTTPException(409, "booking is not waiting for payment")
            if not trip_is_open(conn, b["trip_id"], b["from_place_id"]):
                raise HTTPException(409, "this bus is not taking bookings")
            held = conn.execute(
                "SELECT count(*) AS n FROM trip_seats WHERE booking_id = %s AND status = 'locked' AND locked_until > now()",
                (booking_id,)).fetchone()["n"]
            if held != len(b["seat_nos"]):
                raise HTTPException(409, "seat lock expired, please select seats again")
            conn.execute("UPDATE trip_seats SET status = 'booked', locked_until = NULL WHERE booking_id = %s",
                         (booking_id,))
            row = conn.execute(
                "UPDATE bookings SET status = 'confirmed', pnr = 'HB' || nextval('pnr_seq') WHERE id = %s RETURNING pnr",
                (booking_id,)).fetchone()
    send_ticket(booking_id)
    return {"pnr": row["pnr"], "amount": b["amount"], "seats": b["seat_nos"]}


def send_ticket(booking_id):
    """SMS/WhatsApp the confirmed ticket to the passenger (see notify.py)."""
    import notify
    with db() as conn:
        t = conn.execute(TICKET_SQL.replace("SELECT b.id,", "SELECT b.id, b.passenger_phone,", 1) + " WHERE b.id = %s",
                         (str(booking_id),)).fetchone()
    if t and t["pnr"]:
        notify.send_ticket(t)


# ---------- cancellation ----------

def refund_for(conn, amount: int, departs_at) -> tuple[int, int]:
    """(refund %, refund rupees) if the booking were cancelled now."""
    hours = (departs_at - datetime.now(timezone.utc)).total_seconds() / 3600
    pct = conn.execute("SELECT refund_pct FROM cancellation_policies WHERE hours_before <= %s "
                       "ORDER BY hours_before DESC LIMIT 1", (max(hours, 0),)).fetchone()["refund_pct"]
    return pct, amount * pct // 100


def cancel_booking(booking_id: str, actor: dict, *, operator_id: int | None = None, phone: str | None = None):
    """Cancel a confirmed booking. operator_id / phone, when given, must own it. Records the refund due,
    tells the passenger, and for a PhonePe payment asks PhonePe to send the refund."""
    booking_id = booking_uuid(booking_id)
    with db() as conn:
        with conn.transaction():
            row = conn.execute(
                """SELECT b.status, b.amount, b.pnr, b.passenger_phone, t.departs_at, bus.operator_id
                   FROM bookings b
                   JOIN trips t ON t.id = b.trip_id
                   JOIN buses bus ON bus.id = t.bus_id
                   WHERE b.id = %s FOR UPDATE OF b""",
                (booking_id,),
            ).fetchone()
            if not row or (phone is not None and row["passenger_phone"] != phone):
                raise HTTPException(404, "booking not found")
            if operator_id is not None and row["operator_id"] != operator_id:
                raise HTTPException(403, "booking belongs to another operator")
            if row["status"] != "confirmed":
                raise HTTPException(409, "only confirmed bookings can be cancelled")
            if phone is not None and row["departs_at"] <= datetime.now(timezone.utc):
                raise HTTPException(409, "the bus has already left")
            pct, refund = refund_for(conn, row["amount"], row["departs_at"])
            # 'due' puts the refund on the admin's list until it is paid (gateway.py pays PhonePe ones itself).
            conn.execute("UPDATE bookings SET status = 'cancelled', cancelled_at = now(), refund_amount = %s, "
                         "refund_status = %s WHERE id = %s",
                         (refund, "due" if refund > 0 else None, booking_id))
            conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                         "WHERE booking_id = %s", (booking_id,))
            audit(conn, actor, "booking.cancel", row["pnr"], refund=refund, refund_pct=pct, amount=row["amount"])
    import gateway
    import notify
    refund_status = gateway.refund_if_paid_online(booking_id, refund) if refund > 0 else None
    notify.send_cancelled(row["passenger_phone"], row["pnr"], refund)
    return {"status": "cancelled", "refund_amount": refund, "refund_pct": pct,
            "refund_status": refund_status or ("due" if refund > 0 else None)}


@app.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: str, x_api_key: str = Header(default="")):
    """Cancel when called by the owning operator or a logged-in admin (customers use /me/bookings/{id}/cancel)."""
    actor = admin_actor(x_api_key)
    if actor is not None:
        return cancel_booking(booking_id, actor)
    operator_id = operator_id_for_key(x_api_key)
    if operator_id is None:
        raise HTTPException(401, "invalid api key")
    return cancel_booking(booking_id, {"type": "operator", "id": operator_id, "name": f"operator {operator_id}"},
                          operator_id=operator_id)


# ---------- housekeeping (run every minute from cron or a worker) ----------

def release_expired_locks() -> int:
    """Run every minute. Frees seats whose hold ran out and closes the bookings waiting on them."""
    with db() as conn:
        with conn.transaction():
            # Several API processes each run this loop; only one needs to do the work each minute.
            if not conn.execute("SELECT pg_try_advisory_xact_lock(724001) AS ok").fetchone()["ok"]:
                return 0
            # A booking waiting for payment whose seats are no longer held by it is closed. A UPI
            # payment already submitted for it stays on the admin's list: the money may have arrived,
            # and the admin either confirms it (if the seats are still free) or refunds it.
            conn.execute("""UPDATE bookings b SET status = 'expired'
                            WHERE b.status IN ('pending','payment_submitted')
                              AND NOT EXISTS (SELECT 1 FROM trip_seats s WHERE s.booking_id = b.id
                                              AND s.status = 'locked' AND s.locked_until > now())""")
            cur = conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                               "WHERE status = 'locked' AND locked_until < now()")
            return cur.rowcount


# Routers live in their own files; imported last because they use db() and the key checks above.
from operator_api import router as operator_router  # noqa: E402
from places_api import router as places_router  # noqa: E402
from payments_api import router as payments_router, admin_router as payments_admin_router  # noqa: E402
from admin_api import router as admin_router, login_router as admin_login_router  # noqa: E402
from otp_api import router as otp_router  # noqa: E402
from gateway import router as gateway_router  # noqa: E402

app.include_router(operator_router)
app.include_router(places_router)
app.include_router(payments_router)
app.include_router(payments_admin_router)
app.include_router(admin_router)
app.include_router(admin_login_router)
app.include_router(otp_router)
app.include_router(gateway_router)
