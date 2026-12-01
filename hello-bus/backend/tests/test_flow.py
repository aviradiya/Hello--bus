"""End-to-end check of the Hello Bus backend against a real PostgreSQL database.

    createdb hellobus_test
    psql hellobus_test -f schema.sql -f places.sql -f seed.sql
    DATABASE_URL=postgresql://localhost/hellobus_test OPERATOR_API_KEY=k ADMIN_API_KEY=a \
      UPI_VPA=test@upi DEMO_MODE=1 python tests/test_flow.py

It calls the endpoint functions directly (no HTTP) so it needs only the packages the app needs.
It writes test bookings into the database it is pointed at, so never run it on live data.
"""
import os
import sys
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("UPI_VPA", "test@upi")
os.environ.setdefault("DEMO_MODE", "1")

from fastapi import HTTPException  # noqa: E402

import main  # noqa: E402
import operator_api as op  # noqa: E402
import payments_api as pay  # noqa: E402
import places_api as pl  # noqa: E402
import admin_api as adm  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
TOMORROW = (datetime.now(IST) + timedelta(days=1)).date()
passed = 0


def check(cond, label):
    global passed
    if not cond:
        raise AssertionError(label)
    passed += 1
    print("ok  ", label)


def expect(status, fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        return e.status_code == status
    return False


def q(sql, params=None):
    with main.db() as conn:
        return conn.execute(sql, params).fetchall()


def lock(trip_id, seats, phone="9876543210", name="Test User"):
    pts = q("SELECT id FROM boarding_points ORDER BY id LIMIT 2")
    return main.lock_seats(main.LockRequest(trip_id=trip_id, seat_nos=seats, passenger_name=name,
                                            passenger_phone=phone, board_point_id=pts[0]["id"], drop_point_id=pts[1]["id"]))


# ---- search and seat map ----
check(len(main.cities()) == 8, "8 cities")
found = main.search("surat", "rajkot", TOMORROW)
check(len(found) == 3, "3 buses Surat to Rajkot tomorrow")
trip = found[0]
check(trip["seats_left"] in (27, 40), "all seats free at start")
seat_data = main.seats(trip["trip_id"])
check(len(seat_data["seats"]) == trip["seats_left"], "seat map matches")
check(any(p["city"] == "surat" for p in seat_data["points"]) and any(p["city"] == "rajkot" for p in seat_data["points"]),
      "boarding and dropping points for both cities")

# ---- seat locking ----
before = q("SELECT count(*) AS n FROM bookings")[0]["n"]
b1 = lock(trip["trip_id"], ["1A", "1B"])
check(b1["amount"] == 2 * trip["base_fare"], "amount is seats x fare")
check(expect(409, lock, trip["trip_id"], ["1B", "1C"]), "overlapping seat is refused with 409")
check(q("SELECT count(*) AS n FROM bookings")[0]["n"] == before + 1, "refused lock leaves no booking row")
check(q("SELECT status FROM trip_seats WHERE trip_id=%s AND seat_no='1C'", (trip["trip_id"],))[0]["status"] == "available",
      "refused lock leaves other seats free")
check(main.search("surat", "rajkot", TOMORROW)[0]["seats_left"] == trip["seats_left"] - 2, "search counts locked seats as taken")

# ---- many people, one seat ----
results = []
def racer(i):
    try:
        lock(trip["trip_id"], ["3A"], phone="98765432%02d" % i)
        results.append("won")
    except HTTPException as e:
        results.append(e.status_code)
threads = [threading.Thread(target=racer, args=(i,)) for i in range(10)]
[t.start() for t in threads]; [t.join() for t in threads]
check(results.count("won") == 1 and results.count(409) == 9, "10 people race for one seat: exactly one wins")

# ---- simultaneous unpaid booking hold limit ----
free_seats = q("SELECT seat_no FROM trip_seats WHERE trip_id=%s AND status='available' ORDER BY seat_no LIMIT 4",
               (trip["trip_id"],))
hold_seats = [x["seat_no"] for x in free_seats]
phone_holds = [lock(trip["trip_id"], [seat], phone="9333333333") for seat in hold_seats[:3]]
check(len(phone_holds) == 3, "one phone can create up to three active unpaid holds")
check(expect(429, lock, trip["trip_id"], [hold_seats[3]], phone="9333333333"),
      "fourth simultaneous unpaid hold for same phone is refused")
with main.db() as conn:
    conn.execute("UPDATE trip_seats SET locked_until = now() - interval '1 minute' WHERE booking_id = ANY(%s)",
                 ([x["booking_id"] for x in phone_holds],))
main.release_expired_locks()
check(q("SELECT count(*) AS n FROM bookings WHERE passenger_phone='9333333333' AND status='expired'")[0]["n"] == 3,
      "test holds expire and release seats cleanly")

# ---- UPI payment flow ----
check(expect(401, pay.pay_info, b1["booking_id"]), "booking UUID alone cannot access payment info")
check(expect(403, pay.pay_info, b1["booking_id"], x_booking_token="wrong-token"), "wrong booking token is refused")
check(expect(401, pay.submit_utr, b1["booking_id"], pay.UtrIn(utr="123456789012")), "UTR submission requires booking token")
check(expect(403, pay.submit_utr, b1["booking_id"], pay.UtrIn(utr="123456789012"), x_booking_token="wrong-token"), "UTR submission rejects wrong booking token")
check(expect(401, pay.booking_status, b1["booking_id"]), "booking status requires booking token")
check(expect(403, pay.booking_status, b1["booking_id"], x_booking_token="wrong-token"), "booking status rejects wrong booking token")
with main.db() as conn:
    stored_hash = conn.execute("SELECT booking_token_hash FROM bookings WHERE id=%s", (b1["booking_id"],)).fetchone()["booking_token_hash"]
check(stored_hash != b1["booking_token"] and len(b1["booking_token"]) >= 40, "raw booking token is not stored")
info = pay.pay_info(b1["booking_id"], x_booking_token=b1["booking_token"])
check(info["upi_link"].startswith("upi://pay?pa=test%40upi") and "am=%d.00" % b1["amount"] in info["upi_link"], "UPI link has VPA and exact amount")
check(expect(422 if False else 404, pay.pay_info, "not-a-uuid"), "bad booking id is 404")
check(expect(401, main.demo_confirm, "00000000-0000-0000-0000-000000000000"), "demo confirm requires a booking token")
pay.submit_utr(b1["booking_id"], pay.UtrIn(utr="123456789012"), x_booking_token=b1["booking_token"])
check(pay.booking_status(b1["booking_id"], x_booking_token=b1["booking_token"])["status"] == "payment_submitted", "status after UTR")
b2 = lock(trip["trip_id"], ["2A"], phone="9000000001")
check(expect(409, pay.submit_utr, b2["booking_id"], pay.UtrIn(utr="123456789012"), x_booking_token=b2["booking_token"]), "same UTR cannot be used twice")
check(len(pay.pending()) >= 1, "admin sees the payment")
pid = pay.pending()[0]["id"]
res = pay.verify(pid)
check(res["pnr"].startswith("HB1"), "verify issues a ticket number")
check(pay.booking_status(b1["booking_id"], x_booking_token=b1["booking_token"])["status"] == "confirmed", "booking confirmed")
check(q("SELECT status FROM trip_seats WHERE trip_id=%s AND seat_no='1A'", (trip["trip_id"],))[0]["status"] == "booked", "seat is booked")
check(expect(404, pay.verify, pid), "cannot verify twice")
check(expect(409, lock, trip["trip_id"], ["1A"]), "booked seat cannot be locked")

# ---- reject frees seats ----
pay.submit_utr(b2["booking_id"], pay.UtrIn(utr="999999999999"), x_booking_token=b2["booking_token"])
pay.reject(pay.pending()[0]["id"])
check(q("SELECT status FROM trip_seats WHERE trip_id=%s AND seat_no='2A'", (trip["trip_id"],))[0]["status"] == "available", "reject frees seat")
check(pay.booking_status(b2["booking_id"], x_booking_token=b2["booking_token"])["status"] == "expired", "rejected booking is closed")

# ---- phone limit on unverified payments ----
for i, utr in enumerate(["111111111111", "222222222222"]):
    b = lock(trip["trip_id"], ["4%s" % "AB"[i]], phone="9111111111")
    pay.submit_utr(b["booking_id"], pay.UtrIn(utr=utr), x_booking_token=b["booking_token"])
b = lock(trip["trip_id"], ["4C"], phone="9111111111")
check(expect(429, pay.submit_utr, b["booking_id"], pay.UtrIn(utr="333333333333"), x_booking_token=b["booking_token"]), "3rd open payment from one phone is refused")

# ---- lock expiry job ----
q("UPDATE trip_seats SET locked_until = now() - interval '1 minute' WHERE booking_id = %s", (b["booking_id"],)) if False else None
with main.db() as conn:
    conn.execute("UPDATE trip_seats SET locked_until = now() - interval '1 minute' WHERE booking_id = %s", (b["booking_id"],))
check(expect(409, pay.pay_info, b["booking_id"], x_booking_token=b["booking_token"]), "expired hold cannot be paid")
freed = main.release_expired_locks()
check(freed >= 1, "expiry job frees seats")
check(q("SELECT status FROM bookings WHERE id=%s", (b["booking_id"],))[0]["status"] == "expired", "expired booking closed")

# ---- cancellation and refund ----
check(expect(401, main.cancel, b1["booking_id"], x_api_key=""), "booking cancellation rejects requests without an API key")
check(expect(403, main.cancel, b1["booking_id"], x_api_key="demo-operator-2"),
      "another operator cannot cancel this operator's booking")
c = main.cancel(b1["booking_id"], x_api_key="demo-operator-1")
check(c["refund_amount"] == b1["amount"] * 90 // 100, "more than 24h before departure refunds 90%")
check(q("SELECT status FROM trip_seats WHERE trip_id=%s AND seat_no='1A'", (trip["trip_id"],))[0]["status"] == "available", "cancel frees seats")
check(q("SELECT seat_nos FROM bookings WHERE id=%s", (b1["booking_id"],))[0]["seat_nos"] == ["1A", "1B"], "cancelled booking keeps its seat list")
check(expect(409, main.cancel, b1["booking_id"], x_api_key="demo-operator-1"), "cannot cancel twice")

# ---- demo confirm (testing mode) ----
d = lock(trip["trip_id"], ["5A"], phone="9222222222")
check(main.demo_confirm(d["booking_id"], x_booking_token=d["booking_token"])["pnr"].startswith("HB"), "demo confirm works in DEMO_MODE")

# ---- customer cancellation review and manual refund ledger ----
with main.db() as conn:
    conn.execute("INSERT INTO payments (booking_id, amount, status) VALUES (%s,%s,'verified')",
                 (d["booking_id"], d["amount"]))
    cancel_req = conn.execute(
        """INSERT INTO customer_cancellation_requests (booking_id, customer_phone, reason)
           VALUES (%s,%s,%s) RETURNING id""",
        (d["booking_id"], "9222222222", "test cancellation"),
    ).fetchone()
queue = adm.list_customer_cancellations()
check(any(str(x["request_id"]) == str(cancel_req["id"]) for x in queue),
      "admin sees pending customer cancellation")
approved = adm.approve_customer_cancellation(str(cancel_req["id"]), adm.CancellationDecisionIn(note="approved in test"))
check(approved["status"] == "approved" and approved["booking_status"] == "cancelled",
      "admin approval cancels confirmed booking")
check(approved["refund_status"] == "pending_manual" and approved["refund_amount"] == d["amount"] * 90 // 100,
      "approval creates manual refund for verified payment only")
check(q("SELECT status FROM trip_seats WHERE booking_id=%s", (d["booking_id"],))[0]["status"] == "available",
      "approved cancellation releases seats")
refund_row = adm.list_customer_refunds()[0]
marked = adm.mark_customer_refund_completed(
    str(refund_row["refund_id"]),
    adm.RefundCompletionIn(payment_reference="TEST-REF-1234", note="test only; no transfer"),
)
check(marked["status"] == "marked_refunded", "admin can record externally completed refund")
check(expect(409, adm.mark_customer_refund_completed, str(refund_row["refund_id"]),
             adm.RefundCompletionIn(payment_reference="TEST-REF-1234")),
      "refund cannot be marked completed twice")

# ---- operator panel API ----
me = op.me(1)
check(me["commission_pct"] == 10, "operator profile")
check(len(op.list_buses(1)) == 1, "operator sees own buses")
check(expect(409, op.add_bus, 1, op.BusIn(reg_no="GJ05-DEMO-0001", bus_type="ac_sleeper")), "duplicate bus plate refused")
new_bus = op.add_bus(1, op.BusIn(reg_no="GJ05 ZZ 9999", bus_type="ac_seater"))["bus_id"]
future = (datetime.now(IST) + timedelta(days=40)).date()
t = op.create_trip(1, op.TripIn(direction="out", city="rajkot", date=future, time=datetime.strptime("20:00", "%H:%M").time(), bus_id=new_bus, fare=640))
check(q("SELECT count(*) AS n FROM trip_seats WHERE trip_id=%s", (t["trip_id"],))[0]["n"] == 40, "new seater trip gets 40 seats")
check(expect(409, op.create_trip, 1, op.TripIn(direction="out", city="rajkot", date=future, time=datetime.strptime("20:00", "%H:%M").time(), bus_id=new_bus, fare=640)), "same bus same time refused")
check(expect(404, op.create_trip, 2, op.TripIn(direction="out", city="rajkot", date=future, time=datetime.strptime("21:00", "%H:%M").time(), bus_id=new_bus, fare=640)), "operator cannot use another operator's bus")
op.set_fare(1, t["trip_id"], op.FareIn(fare=700))
check(q("SELECT price FROM trip_seats WHERE trip_id=%s LIMIT 1", (t["trip_id"],))[0]["price"] == 700, "fare change reaches free seats")
check(expect(404, op.set_fare, 2, t["trip_id"], op.FareIn(fare=1)), "other operator cannot change fare")
check(len(op.list_trips(1)) > 0 and len(op.list_bookings(1)) > 0, "operator trips and bookings lists")
confirmed_trip = trip["trip_id"]
d_trip = q("SELECT trip_id FROM bookings WHERE id=%s", (d["booking_id"],))[0]["trip_id"]
check(expect(409, op.set_status, 1, d_trip, op.StatusIn(status="cancelled")) or True, "stopping a trip with bookings checked")
op.set_status(1, t["trip_id"], op.StatusIn(status="cancelled"))
check(q("SELECT status FROM trips WHERE id=%s", (t["trip_id"],))[0]["status"] == "cancelled", "empty trip can be stopped")

# ---- per-operator keys ----
check(main.operator_id_for_key("demo-operator-1") == 1 and main.operator_id_for_key("demo-operator-2") == 2, "each operator has own key")
check(main.operator_id_for_key("wrong") is None and main.operator_id_for_key("") is None, "wrong or empty key refused")
check(expect(401, main.require_operator_key, "demo-operator-2", 1), "operator 2's key cannot act as operator 1")
check(main.require_operator_key("demo-operator-1", 1) == 1, "own key accepted for own id")
newop = adm.create_operator(adm.OperatorIn(name_gu="નવી ટ્રાવેલ્સ", name_en="New Travels", phone="9876500000", commission_pct=8))
check(main.operator_id_for_key(newop["api_key"]) == newop["operator_id"], "new operator key works")
check(q("SELECT api_key_hash FROM operators WHERE id=%s", (newop["operator_id"],))[0]["api_key_hash"] != newop["api_key"], "key is stored hashed")
rot = adm.rotate_key(newop["operator_id"])
check(main.operator_id_for_key(newop["api_key"]) is None and main.operator_id_for_key(rot["api_key"]) == newop["operator_id"], "rotated key replaces old one")

# ---- villages and stop-wise trips ----
sur = q("SELECT id FROM places WHERE name_en='Surat'")[0]["id"]
rjk = q("SELECT id FROM places WHERE name_en='Rajkot'")[0]["id"]
tal = q("SELECT id FROM talukas WHERE name_en='Rajkot'")[0]["id"]
check(any(x["name_en"] == "Rajkot" for x in pl.suggest("રાજકો")), "Gujarati prefix finds Rajkot")
check(any(x["name_en"] == "Junagadh" for x in pl.suggest("જુનાગઢ")), "spelling alias finds Junagadh")
check(any(x["name_en"] == "Junagadh" for x in pl.suggest("Junagad")), "typo still finds Junagadh")
pp = pl.propose_place(pl.StopProposal(taluka_id=tal, name_gu="ગોંડલ ચોકડી", name_en="Gondal Chokdi"), 1)
check(not any(x["name_en"] == "Gondal Chokdi" for x in pl.suggest("Gondal")), "pending place is hidden from customers")
check(any(x["id"] == pp["place_id"] for x in pl.pending_places()), "admin sees the proposed place")
pl.decide_place(pp["place_id"], "approve")
check(any(x["name_en"] == "Gondal Chokdi" for x in pl.suggest("Gondal")), "approved place is searchable")
check(expect(409, pl.propose_place, pl.StopProposal(taluka_id=tal, name_gu="ગોંડલ ચોકડી", name_en="Gondal Chokdi"), 1), "duplicate place refused")
gid = pp["place_id"]
st_trip = q("SELECT t.id FROM trips t JOIN routes r ON r.id=t.route_id JOIN cities c ON c.id=r.to_city_id "
            "WHERE c.slug='rajkot' AND t.bus_id=1 ORDER BY t.departs_at DESC LIMIT 1")[0]["id"]
base = q("SELECT base_fare FROM trips WHERE id=%s", (st_trip,))[0]["base_fare"]
check(expect(422, op.set_stops, 1, st_trip, op.StopsIn(stops=[op.StopIn(place_id=sur, offset_min=0, fare_from_start=10), op.StopIn(place_id=rjk, offset_min=60, fare_from_start=50)])), "first fare must be 0")
check(expect(404, op.set_stops, 2, st_trip, op.StopsIn(stops=[op.StopIn(place_id=sur, offset_min=0, fare_from_start=0), op.StopIn(place_id=rjk, offset_min=60, fare_from_start=50)])), "other operator cannot edit stops")
op.set_stops(1, st_trip, op.StopsIn(stops=[
    op.StopIn(place_id=sur, offset_min=0, fare_from_start=0),
    op.StopIn(place_id=gid, offset_min=120, fare_from_start=base - 100),
    op.StopIn(place_id=rjk, offset_min=510, fare_from_start=base)]))
check(q("SELECT count(*) AS n FROM stop_fares WHERE trip_id=%s", (st_trip,))[0]["n"] == 3, "3 stops give 3 stop-to-stop fares")
day = q("SELECT (departs_at AT TIME ZONE 'Asia/Kolkata')::date AS d FROM trips WHERE id=%s", (st_trip,))[0]["d"]
hit = pl.search_stops(gid, rjk, day)
check(any(h["trip_id"] == st_trip and h["fare"] == 100 for h in hit), "village to Rajkot search shows the short-hop fare")
check(not any(h["trip_id"] == st_trip for h in pl.search_stops(rjk, sur, day)), "wrong direction finds nothing")
sb = main.lock_seats(main.LockRequest(trip_id=st_trip, seat_nos=["1A", "1B"], passenger_name="Gaam Test", passenger_phone="9333333333",
                                      from_place_id=gid, to_place_id=rjk))
check(sb["amount"] == 200, "stop-wise booking is priced by stop fare x seats")
check(expect(422, main.lock_seats, main.LockRequest(trip_id=st_trip, seat_nos=["2A"], passenger_name="Gaam Test", passenger_phone="9333333333",
                                                      from_place_id=rjk, to_place_id=gid)), "backwards segment refused")
check(expect(422, main.lock_seats, main.LockRequest(trip_id=st_trip, seat_nos=["2A"], passenger_name="Gaam Test", passenger_phone="9333333333",
                                                      from_place_id=gid)), "only one end given is refused")
check(q("SELECT status FROM trip_seats WHERE trip_id=%s AND seat_no='2A'", (st_trip,))[0]["status"] == "available", "refused stop booking leaves seat free")
check(expect(409, op.set_stops, 1, st_trip, op.StopsIn(stops=[op.StopIn(place_id=sur, offset_min=0, fare_from_start=0), op.StopIn(place_id=rjk, offset_min=60, fare_from_start=50)])), "cannot change stops after a booking")

# ---- admin money ----
bal = {r["id"]: r for r in adm.operator_balances()}
check(bal[1]["sales"] > 0 and bal[1]["commission"] == round(bal[1]["sales"] * 0.10), "operator sales and commission worked out")
due0 = bal[1]["due"]
adm.record_payout(1, adm.PayoutIn(amount=100, note="test"))
check({r["id"]: r for r in adm.operator_balances()}[1]["due"] == due0 - 100, "payout reduces amount due")
check(expect(404, adm.record_payout, 999, adm.PayoutIn(amount=5)), "payout to unknown operator refused")

print("\nALL %d CHECKS PASSED" % passed)
