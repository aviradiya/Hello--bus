"""Hello Bus API (FastAPI + PostgreSQL via psycopg 3).

Run:  uvicorn main:app --reload
Env:  DATABASE_URL, ADMIN_API_KEY, UPI_VPA, UPI_PAYEE_NAME (DEMO_MODE=1 only for testing)
"""
import hashlib
from contextlib import asynccontextmanager
import os
import secrets
from datetime import date, datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://localhost/hellobus")
DEMO_MODE = os.environ.get("DEMO_MODE", "") == "1"   # lets the site confirm bookings without a payment
LOCK_MINUTES = 8
MAX_ACTIVE_BOOKINGS_PER_PHONE = 3

def _expiry_loop():
    """Every minute, free seats whose hold ran out and close payments nobody verified."""
    import time
    while True:
        try:
            release_expired_locks()
        except Exception as e:  # keep the job alive; the next minute retries
            print("expiry job failed:", e)
        time.sleep(60)


@asynccontextmanager
async def lifespan(_app):
    import threading
    threading.Thread(target=_expiry_loop, daemon=True).start()
    yield


app = FastAPI(title="Hello Bus API", lifespan=lifespan)
# CORS_ORIGINS is a comma-separated list, e.g. https://hellobus.in. Use a real list in production.
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def _check_key(env_name: str, given: str):
    expected = os.environ.get(env_name, "")
    if not expected or not secrets.compare_digest(given, expected):
        raise HTTPException(401, "invalid api key")


def verify_booking_token(booking_id: str, given: str):
    if not isinstance(given, str) or not given:
        raise HTTPException(401, "booking access token required")
    digest = hashlib.sha256(given.encode()).hexdigest()
    with db() as conn:
        row = conn.execute("SELECT booking_token_hash FROM bookings WHERE id = %s", (booking_id,)).fetchone()
    if not row or not row["booking_token_hash"] or not secrets.compare_digest(row["booking_token_hash"], digest):
        raise HTTPException(403, "invalid booking access token")
    return True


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


def require_admin_key(x_api_key: str = Header(default="")):
    _check_key("ADMIN_API_KEY", x_api_key)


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
def lock_seats(req: LockRequest):
    """Atomically lock seats. If any seat is taken, nothing is locked (409)."""
    until = datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)
    booking_token = secrets.token_urlsafe(32)
    booking_token_hash = hashlib.sha256(booking_token.encode()).hexdigest()
    with db() as conn:
        with conn.transaction():
            # Limit simultaneous unpaid seat holds for one phone number. Serialize
            # same-phone requests so parallel calls cannot bypass the limit.
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                         (req.passenger_phone,))
            active = conn.execute(
                """SELECT count(*) AS n FROM bookings b
                   WHERE b.passenger_phone = %s
                     AND b.status IN ('pending', 'payment_submitted')
                     AND EXISTS (
                       SELECT 1 FROM trip_seats s
                       WHERE s.booking_id = b.id AND s.status = 'locked' AND s.locked_until > now()
                     )""",
                (req.passenger_phone,),
            ).fetchone()["n"]
            if active >= MAX_ACTIVE_BOOKINGS_PER_PHONE:
                raise HTTPException(429, "too many active booking holds for this phone number")
            # Do not trust the public search UI: callers can invoke this endpoint directly.
            # Lock the trip row so its status/departure cannot change during seat allocation.
            trip = conn.execute(
                "SELECT status, departs_at FROM trips WHERE id = %s FOR UPDATE",
                (req.trip_id,),
            ).fetchone()
            if not trip:
                raise HTTPException(404, "trip not found")
            if trip["status"] != "scheduled" or trip["departs_at"] <= datetime.now(timezone.utc):
                raise HTTPException(409, "this trip is not available for booking")
            seg_fare = None
            if (req.from_place_id is None) != (req.to_place_id is None):
                raise HTTPException(422, "give both from_place_id and to_place_id")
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
                                         board_point_id, drop_point_id, from_place_id, to_place_id, amount, booking_token_hash)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,0,%s) RETURNING id""",
                (req.trip_id, req.passenger_name, req.passenger_phone,
                 req.board_point_id, req.drop_point_id, req.from_place_id, req.to_place_id, booking_token_hash),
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
    return {"booking_id": booking["id"], "booking_token": booking_token, "amount": amount, "lock_expires_at": until}


@app.post("/bookings/{booking_id}/demo-confirm")
def demo_confirm(booking_id: str, x_booking_token: str = Header(default="", alias="X-Booking-Token")):
    """Testing only (DEMO_MODE=1): confirms a locked booking with no payment.
    Real bookings use the UPI flow in payments_api.py."""
    if not DEMO_MODE:
        raise HTTPException(404, "not found")
    verify_booking_token(booking_id, x_booking_token)
    with db() as conn:
        with conn.transaction():
            b = conn.execute("SELECT status, amount, seat_nos FROM bookings WHERE id = %s FOR UPDATE",
                             (booking_id,)).fetchone()
            if not b or b["status"] != "pending":
                raise HTTPException(409, "booking is not waiting for payment")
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
    return {"pnr": row["pnr"], "amount": b["amount"], "seats": b["seat_nos"]}


# ---------- cancellation ----------

@app.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: str, x_api_key: str = Header(default="")):
    """Cancel only when called by the owning operator or an authenticated admin.

    Customer self-service cancellation is intentionally not exposed until customer
    authentication/OTP ownership checks are implemented.
    """
    admin_key = os.environ.get("ADMIN_API_KEY", "")
    is_admin = bool(admin_key) and secrets.compare_digest(x_api_key, admin_key)
    operator_id = None if is_admin else operator_id_for_key(x_api_key)
    if not is_admin and operator_id is None:
        raise HTTPException(401, "invalid api key")
    with db() as conn:
        with conn.transaction():
            row = conn.execute(
                """SELECT b.status, b.amount, t.departs_at, bus.operator_id
                   FROM bookings b
                   JOIN trips t ON t.id = b.trip_id
                   JOIN buses bus ON bus.id = t.bus_id
                   WHERE b.id = %s FOR UPDATE OF b""",
                (booking_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "booking not found")
            if not is_admin and row["operator_id"] != operator_id:
                raise HTTPException(403, "booking belongs to another operator")
            if row["status"] != "confirmed":
                raise HTTPException(409, "only confirmed bookings can be cancelled")
            hours = (row["departs_at"] - datetime.now(timezone.utc)).total_seconds() / 3600
            pol = conn.execute(
                "SELECT refund_pct FROM cancellation_policies WHERE hours_before <= %s ORDER BY hours_before DESC LIMIT 1",
                (max(hours, 0),),
            ).fetchone()
            refund = row["amount"] * pol["refund_pct"] // 100
            conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = %s", (booking_id,))
            conn.execute("UPDATE trip_seats SET status = 'available', booking_id = NULL WHERE booking_id = %s",
                         (booking_id,))
    # TODO: call the gateway refund API for `refund`.
    return {"status": "cancelled", "refund_amount": refund}


# ---------- housekeeping (run every minute from cron or a worker) ----------

def release_expired_locks() -> int:
    """Run every minute. Frees seats whose hold ran out and closes the bookings and
    UPI payments that were waiting on them."""
    with db() as conn:
        with conn.transaction():
            conn.execute("UPDATE bookings SET status = 'expired' WHERE status IN ('pending','payment_submitted') AND id IN "
                         "(SELECT booking_id FROM trip_seats WHERE status = 'locked' AND locked_until < now())")
            conn.execute("UPDATE payments SET status = 'rejected', decided_at = now() "
                         "WHERE status = 'submitted' AND booking_id IN (SELECT id FROM bookings WHERE status = 'expired')")
            cur = conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                               "WHERE status = 'locked' AND locked_until < now()")
            return cur.rowcount


# Routers live in their own files; imported last because they use db() and the key checks above.
from operator_api import router as operator_router  # noqa: E402
from places_api import router as places_router  # noqa: E402
from payments_api import router as payments_router, admin_router as payments_admin_router  # noqa: E402
from admin_api import router as admin_router  # noqa: E402
from customer_otp_api import router as customer_otp_router  # noqa: E402

app.include_router(customer_otp_router)
app.include_router(operator_router)
app.include_router(places_router)
app.include_router(payments_router)
app.include_router(payments_admin_router)
app.include_router(admin_router)
