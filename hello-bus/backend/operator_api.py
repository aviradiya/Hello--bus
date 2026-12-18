"""Operator endpoints used by the operator panel. Every call needs the operator's own
X-Api-Key header; the key must belong to the {op} named in the URL.
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from main import audit, db, require_operator_key
from money import balances

IST = ZoneInfo("Asia/Kolkata")
router = APIRouter(prefix="/operator", dependencies=[Depends(require_operator_key)])

def actor(op: int) -> dict:
    return {"type": "operator", "id": op, "name": f"operator {op}"}


LAYOUT_ROWS = {"sleeper": (9, ["A", "B", "C"]), "seater": (10, ["A", "B", "C", "D"])}


@router.get("/{op}/me")
def me(op: int):
    """Profile and money: sales, commission, payouts received and still due (same figures as the admin's)."""
    with db() as conn:
        row = balances(conn, op)
    if not row:
        raise HTTPException(404, "operator not found")
    return row


@router.get("/{op}/buses")
def list_buses(op: int):
    with db() as conn:
        return conn.execute(
            """SELECT b.id, b.reg_no, b.bus_type, b.layout,
                      (SELECT count(*) FROM trips t WHERE t.bus_id = b.id) AS trips
               FROM buses b WHERE b.operator_id = %s ORDER BY b.id""", (op,)).fetchall()


class BusIn(BaseModel):
    reg_no: str = Field(min_length=6, max_length=20)
    bus_type: str = Field(pattern="^(ac_sleeper|nonac_sleeper|ac_seater)$")


@router.post("/{op}/buses")
def add_bus(op: int, b: BusIn):
    layout = "seater" if b.bus_type == "ac_seater" else "sleeper"
    try:
        with db() as conn:
            row = conn.execute(
                "INSERT INTO buses (operator_id, reg_no, bus_type, layout) VALUES (%s,%s,%s,%s) RETURNING id",
                (op, b.reg_no.strip().upper(), b.bus_type, layout)).fetchone()
            audit(conn, actor(op), "bus.add", row["id"], reg_no=b.reg_no.strip().upper())
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "this registration number is already added")
    return {"bus_id": row["id"]}


@router.get("/{op}/trips")
def list_trips(op: int):
    with db() as conn:
        return conn.execute(
            """SELECT t.id, cf.slug AS from_slug, ct.slug AS to_slug, t.departs_at, t.base_fare, t.status,
                      b.id AS bus_id, b.reg_no, b.bus_type,
                      count(s.*) AS total_seats, count(s.*) FILTER (WHERE s.status = 'booked') AS booked_seats
               FROM trips t
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               JOIN buses b ON b.id = t.bus_id
               LEFT JOIN trip_seats s ON s.trip_id = t.id
               WHERE b.operator_id = %s AND t.departs_at > now()
               GROUP BY t.id, cf.slug, ct.slug, b.id
               ORDER BY t.departs_at LIMIT 200""", (op,)).fetchall()


class TripIn(BaseModel):
    direction: str = Field(pattern="^(out|back)$")      # out = from Surat, back = to Surat
    city: str                                          # city slug, e.g. "rajkot"
    date: date
    time: time
    bus_id: int
    fare: int = Field(gt=0, le=20000)


@router.post("/{op}/trips")
def create_trip(op: int, t: TripIn):
    from_slug, to_slug = ("surat", t.city) if t.direction == "out" else (t.city, "surat")
    dep = datetime.combine(t.date, t.time, tzinfo=IST)
    if dep <= datetime.now(IST):
        raise HTTPException(400, "departure must be in the future")
    try:
        with db() as conn:
            with conn.transaction():
                bus = conn.execute("SELECT id, layout FROM buses WHERE id = %s AND operator_id = %s",
                                   (t.bus_id, op)).fetchone()
                if not bus:
                    raise HTTPException(404, "bus not found for this operator")
                route = conn.execute(
                    """SELECT r.id, r.duration_min FROM routes r
                       JOIN cities a ON a.id = r.from_city_id AND a.slug = %s
                       JOIN cities b ON b.id = r.to_city_id AND b.slug = %s""", (from_slug, to_slug)).fetchone()
                if not route:
                    raise HTTPException(404, "no such route")
                trip = conn.execute(
                    """INSERT INTO trips (route_id, bus_id, departs_at, arrives_at, base_fare)
                       VALUES (%s,%s,%s, %s + make_interval(mins => %s), %s) RETURNING id""",
                    (route["id"], bus["id"], dep, dep, route["duration_min"], t.fare)).fetchone()
                rows, cols = LAYOUT_ROWS[bus["layout"]]
                conn.execute(
                    """INSERT INTO trip_seats (trip_id, seat_no, price)
                       SELECT %s, r || c, %s FROM generate_series(1, %s) r, unnest(%s::text[]) c""",
                    (trip["id"], t.fare, rows, cols))
                # Start and end city as the first stops, so the trip is found by village search too.
                # The operator adds the villages in between from the stops screen.
                ends = conn.execute("""SELECT pf.id AS f, pt.id AS t FROM routes r
                                       JOIN places pf ON pf.city_id = r.from_city_id
                                       JOIN places pt ON pt.city_id = r.to_city_id WHERE r.id = %s""",
                                    (route["id"],)).fetchone()
                if ends:
                    conn.execute("INSERT INTO trip_stops (trip_id, place_id, stop_order, offset_min) "
                                 "VALUES (%s,%s,1,0), (%s,%s,2,%s)",
                                 (trip["id"], ends["f"], trip["id"], ends["t"], route["duration_min"]))
                    conn.execute("INSERT INTO stop_fares (trip_id, from_place_id, to_place_id, fare) VALUES (%s,%s,%s,%s)",
                                 (trip["id"], ends["f"], ends["t"], t.fare))
                audit(conn, actor(op), "trip.create", trip["id"], route=f"{from_slug}-{to_slug}",
                      departs=dep.isoformat(), fare=t.fare)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "this bus already has a trip at that date and time")
    return {"trip_id": trip["id"]}


class FareIn(BaseModel):
    fare: int = Field(gt=0, le=20000)


@router.patch("/{op}/trips/{trip_id}/fare")
def set_fare(op: int, trip_id: int, f: FareIn):
    """New fare applies to seats not yet booked; existing bookings keep what they paid."""
    with db() as conn:
        with conn.transaction():
            ok = conn.execute(
                """UPDATE trips SET base_fare = %s WHERE id = %s
                   AND bus_id IN (SELECT id FROM buses WHERE operator_id = %s) RETURNING id""",
                (f.fare, trip_id, op)).fetchone()
            if not ok:
                raise HTTPException(404, "trip not found")
            conn.execute("UPDATE trip_seats SET price = %s WHERE trip_id = %s AND status = 'available'",
                         (f.fare, trip_id))
            # A trip with only its start and end stop: the village-search fare is the same fare.
            conn.execute("""UPDATE stop_fares SET fare = %(f)s WHERE trip_id = %(t)s
                            AND (SELECT count(*) FROM trip_stops WHERE trip_id = %(t)s) = 2""", {"f": f.fare, "t": trip_id})
            audit(conn, actor(op), "trip.fare", trip_id, fare=f.fare)
    return {"ok": True}


class StatusIn(BaseModel):
    status: str = Field(pattern="^(scheduled|cancelled)$")


@router.post("/{op}/trips/{trip_id}/status")
def set_status(op: int, trip_id: int, s: StatusIn):
    with db() as conn:
        with conn.transaction():
            ok = conn.execute(
                """SELECT t.id FROM trips t JOIN buses b ON b.id = t.bus_id
                   WHERE t.id = %s AND b.operator_id = %s FOR UPDATE OF t""", (trip_id, op)).fetchone()
            if not ok:
                raise HTTPException(404, "trip not found")
            if s.status == "cancelled":
                st = {r["status"] for r in conn.execute(
                    "SELECT DISTINCT status FROM bookings WHERE trip_id = %s AND status IN ('confirmed','payment_submitted')",
                    (trip_id,)).fetchall()}
                if "confirmed" in st:
                    raise HTTPException(409, "cancel the confirmed bookings (with refunds) before stopping this trip")
                if st:
                    raise HTTPException(409, "a payment for this trip is waiting for verification")
                # People still on the payment page lose their hold; nobody has paid yet.
                conn.execute("UPDATE bookings SET status = 'expired' WHERE trip_id = %s AND status = 'pending'", (trip_id,))
                conn.execute("UPDATE trip_seats SET status = 'available', locked_until = NULL, booking_id = NULL "
                             "WHERE trip_id = %s AND status = 'locked'", (trip_id,))
            conn.execute("UPDATE trips SET status = %s WHERE id = %s", (s.status, trip_id))
            audit(conn, actor(op), "trip.status", trip_id, status=s.status)
    return {"ok": True}


@router.get("/{op}/bookings")
def list_bookings(op: int):
    with db() as conn:
        return conn.execute(
            """SELECT bk.id, bk.pnr, bk.passenger_name, bk.passenger_phone, bk.status, bk.amount, bk.seat_nos,
                      bk.refund_amount, bk.refund_status, bk.trip_id, t.departs_at, cf.slug AS from_slug, ct.slug AS to_slug
               FROM bookings bk
               JOIN trips t ON t.id = bk.trip_id
               JOIN routes r ON r.id = t.route_id
               JOIN cities cf ON cf.id = r.from_city_id
               JOIN cities ct ON ct.id = r.to_city_id
               JOIN buses b ON b.id = t.bus_id
               WHERE b.operator_id = %s AND bk.status IN ('confirmed','cancelled')
               ORDER BY bk.created_at DESC LIMIT 200""", (op,)).fetchall()


class StopIn(BaseModel):
    place_id: int
    offset_min: int = Field(ge=0)          # minutes after departure
    fare_from_start: int = Field(ge=0)     # rupees from the first stop to this one (0 for the first stop)
    can_board: bool = True
    can_drop: bool = True


class StopsIn(BaseModel):
    stops: list[StopIn] = Field(min_length=2, max_length=40)


@router.put("/{op}/trips/{trip_id}/stops")
def set_stops(op: int, trip_id: int, body: StopsIn):
    """Replace the stops of a trip. Fare between two stops = difference of their fare_from_start.
    Refused once anyone holds or has booked a seat."""
    s = body.stops
    ids = [x.place_id for x in s]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "a place can appear only once")
    if s[0].fare_from_start != 0 or any(b.fare_from_start <= a.fare_from_start or b.offset_min < a.offset_min
                                        for a, b in zip(s, s[1:])):
        raise HTTPException(422, "fares must start at 0 and rise at every stop; times must not go back")
    with db() as conn:
        with conn.transaction():
            t = conn.execute("SELECT t.id FROM trips t JOIN buses b ON b.id = t.bus_id WHERE t.id = %s AND b.operator_id = %s FOR UPDATE",
                             (trip_id, op)).fetchone()
            if not t:
                raise HTTPException(404, "trip not found")
            if conn.execute("SELECT 1 FROM bookings WHERE trip_id = %s AND status IN ('pending','payment_submitted','confirmed')",
                            (trip_id,)).fetchone():
                raise HTTPException(409, "this trip already has bookings")
            ok = conn.execute("SELECT count(*) AS n FROM places WHERE id = ANY(%s) AND status = 'approved'", (ids,)).fetchone()["n"]
            if ok != len(ids):
                raise HTTPException(422, "every stop must be an approved place")
            conn.execute("DELETE FROM trip_stops WHERE trip_id = %s", (trip_id,))   # stop_fares cascade
            for i, x in enumerate(s, 1):
                conn.execute("INSERT INTO trip_stops (trip_id, place_id, stop_order, offset_min, can_board, can_drop) VALUES (%s,%s,%s,%s,%s,%s)",
                             (trip_id, x.place_id, i, x.offset_min, x.can_board, x.can_drop))
            for i, a in enumerate(s):
                for z in s[i + 1:]:
                    conn.execute("INSERT INTO stop_fares (trip_id, from_place_id, to_place_id, fare) VALUES (%s,%s,%s,%s)",
                                 (trip_id, a.place_id, z.place_id, z.fare_from_start - a.fare_from_start))
            audit(conn, actor(op), "trip.stops", trip_id, stops=[x.place_id for x in s])
    return {"trip_id": trip_id, "stops": len(s), "fares": len(s) * (len(s) - 1) // 2}


@router.get("/{op}/trips/{trip_id}/stops")
def get_stops(op: int, trip_id: int):
    """The trip's stops in order, with each stop's fare from the first stop (what PUT .../stops takes)."""
    with db() as conn:
        t = conn.execute("""SELECT t.id, t.departs_at, t.base_fare, cf.slug AS from_slug, ct.slug AS to_slug
                            FROM trips t JOIN buses b ON b.id = t.bus_id JOIN routes r ON r.id = t.route_id
                            JOIN cities cf ON cf.id = r.from_city_id JOIN cities ct ON ct.id = r.to_city_id
                            WHERE t.id = %s AND b.operator_id = %s""", (trip_id, op)).fetchone()
        if not t:
            raise HTTPException(404, "trip not found")
        stops = conn.execute(
            """SELECT s.place_id, s.stop_order, s.offset_min, s.can_board, s.can_drop,
                      p.name_gu, p.name_en, tk.name_gu AS taluka_gu,
                      coalesce((SELECT sf.fare FROM stop_fares sf JOIN trip_stops f ON f.trip_id = sf.trip_id
                                AND f.place_id = sf.from_place_id AND f.stop_order = 1
                                WHERE sf.trip_id = s.trip_id AND sf.to_place_id = s.place_id), 0) AS fare_from_start
               FROM trip_stops s JOIN places p ON p.id = s.place_id JOIN talukas tk ON tk.id = p.taluka_id
               WHERE s.trip_id = %s ORDER BY s.stop_order""", (trip_id,)).fetchall()
        booked = conn.execute("SELECT 1 FROM bookings WHERE trip_id = %s AND status IN "
                              "('pending','payment_submitted','confirmed')", (trip_id,)).fetchone()
        same = conn.execute(
            """SELECT t2.id FROM trips t2 JOIN buses b ON b.id = t2.bus_id
               WHERE b.operator_id = %s AND t2.route_id = (SELECT route_id FROM trips WHERE id = %s)
                 AND t2.id <> %s AND t2.status = 'scheduled' AND t2.departs_at > now() ORDER BY t2.departs_at""",
            (op, trip_id, trip_id)).fetchall()
    return {"trip": t, "stops": stops, "locked": bool(booked), "same_route_trips": [r["id"] for r in same]}
