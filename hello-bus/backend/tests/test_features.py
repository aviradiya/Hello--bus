"""Checks for admin accounts + audit log, customer OTP login, PhonePe payments and the operator's
trip stops, all over HTTP. PhonePe is replaced by tests/phonepe_mock.py on a local port.

    DATABASE_URL=... ADMIN_API_KEY=a python tests/test_features.py

Run it on a throwaway database that has schema.sql, places.sql and seed.sql (it writes rows).
"""
import hashlib
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
MOCK_PORT = 18765
os.environ.update({
    "UPI_VPA": "test@upi", "DEMO_MODE": "1", "REQUIRE_OTP": "1", "SMS_PROVIDER": "console",
    "PHONEPE_CLIENT_ID": "TESTCLIENT", "PHONEPE_CLIENT_SECRET": "secret", "PHONEPE_ENV": "sandbox",
    "PHONEPE_PG_BASE_URL": f"http://127.0.0.1:{MOCK_PORT}", "PHONEPE_OAUTH_BASE_URL": f"http://127.0.0.1:{MOCK_PORT}",
    "PHONEPE_CALLBACK_USERNAME": "hookuser", "PHONEPE_CALLBACK_PASSWORD": "hookpass", "SITE_URL": "https://hellobus.example",
})

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
import notify  # noqa: E402
import phonepe_mock  # noqa: E402

phonepe_mock.start(MOCK_PORT)
M = phonepe_mock.STATE
c = TestClient(main.app)
MASTER = {"X-Api-Key": os.environ["ADMIN_API_KEY"]}
HOOK = {"Authorization": hashlib.sha256(b"hookuser:hookpass").hexdigest()}
IST = ZoneInfo("Asia/Kolkata")
passed = 0


def check(cond, label):
    global passed
    if not cond:
        raise AssertionError(label)
    passed += 1
    print("ok  ", label)


def q(sql, params=None):
    with main.db() as conn:
        return conn.execute(sql, params).fetchall()


# ======================= admin accounts and audit log =======================
r = c.post("/admin/admins", headers=MASTER, json={"username": "Ravi", "name": "Ravi Shah", "role": "owner", "password": "short"})
check(r.status_code == 422, "admin password must be at least 10 characters")
r = c.post("/admin/admins", headers=MASTER, json={"username": "Ravi", "name": "Ravi Shah", "role": "owner", "password": "ravi-strong-pass"})
check(r.status_code == 200, "master key creates the first owner")
check(c.post("/admin/admins", headers=MASTER, json={"username": "ravi", "name": "Ravi Two", "role": "staff",
                                                    "password": "another-pass-1"}).status_code == 409, "usernames are unique")
check(c.post("/admin/login", json={"username": "ravi", "password": "wrong-password"}).status_code == 401, "wrong password refused")
r = c.post("/admin/login", json={"username": "RAVI", "password": "ravi-strong-pass"})
check(r.status_code == 200 and r.json()["role"] == "owner", "owner logs in (username not case-sensitive)")
OWNER = {"X-Api-Key": r.json()["token"]}
check(c.get("/admin/me", headers=OWNER).json()["name"] == "Ravi Shah", "session token works as the admin key")
check(q("SELECT count(*) AS n FROM sessions WHERE token_hash = %s", (OWNER["X-Api-Key"],))[0]["n"] == 0,
      "session token is stored only as a hash")
check(c.post("/admin/admins", headers=OWNER, json={"username": "meena", "name": "Meena Patel", "role": "staff",
                                                   "password": "meena-strong-pass"}).status_code == 200, "owner adds staff")
STAFF = {"X-Api-Key": c.post("/admin/login", json={"username": "meena", "password": "meena-strong-pass"}).json()["token"]}
check(c.get("/admin/payments/pending", headers=STAFF).status_code == 200, "staff can check payments")
check(c.get("/admin/admins", headers=STAFF).status_code == 403, "staff cannot see the team")
check(c.get("/admin/audit", headers=STAFF).status_code == 403, "staff cannot read the audit log")
check(c.post("/admin/operators", headers=STAFF, json={"name_gu": "નવી", "name_en": "New", "commission_pct": 5}).status_code == 403,
      "staff cannot add operators")
check(c.post("/admin/operators/1/payouts", headers=STAFF, json={"amount": 10}).status_code == 403, "staff cannot record payouts")
ravi_id = q("SELECT id FROM admins WHERE username = 'ravi'")[0]["id"]
check(c.post(f"/admin/admins/{ravi_id}", headers=OWNER, json={"role": "staff"}).status_code == 409, "the last owner cannot be demoted")
check(c.post("/admin/me/password", headers=STAFF, json={"old": "nope", "new": "meena-new-pass-1"}).status_code == 400,
      "changing password needs the current one")
check(c.post("/admin/me/password", headers=STAFF, json={"old": "meena-strong-pass", "new": "meena-new-pass-1"}).status_code == 200,
      "staff changes own password")
for _ in range(5):
    c.post("/admin/login", json={"username": "meena", "password": "guess-guess"})
check(c.post("/admin/login", json={"username": "meena", "password": "meena-new-pass-1"}).status_code == 429,
      "5 wrong passwords lock the account for 15 minutes")
meena_id = q("SELECT id FROM admins WHERE username = 'meena'")[0]["id"]
c.post(f"/admin/admins/{meena_id}", headers=OWNER, json={"active": False})
check(c.get("/admin/payments/pending", headers=STAFF).status_code == 401, "switching an admin off ends their session")
check(c.post("/admin/logout", headers=OWNER).status_code == 200 and c.get("/admin/me", headers=OWNER).status_code == 401,
      "logout ends the session")
OWNER = {"X-Api-Key": c.post("/admin/login", json={"username": "ravi", "password": "ravi-strong-pass"}).json()["token"]}
log = c.get("/admin/audit", headers=OWNER).json()
acts = [(x["action"], x["actor_name"]) for x in log]
check(("admin.create", "master key") in acts and ("admin.create", "Ravi Shah") in acts, "audit log records who created admins")
check(("admin.login_failed", None) in acts and ("admin.change", "Ravi Shah") in acts, "audit log records failed logins and changes")

# ======================= customer OTP =======================
cfg = c.get("/config").json()
check(cfg["otp_required"] and cfg["gateway"] == "phonepe" and cfg["manual_upi"], "site config reports OTP and PhonePe")
tomorrow = (datetime.now(IST) + timedelta(days=1)).date().isoformat()
trips = c.get("/search", params={"from_city": "surat", "to_city": "jamnagar", "on": tomorrow}).json()
tid = trips[-1]["trip_id"]
pts = c.get(f"/trips/{tid}/seats").json()["points"]
board = [p["id"] for p in pts if p["city"] == "surat"][0]
drop = [p["id"] for p in pts if p["city"] == "jamnagar"][0]


def body(seats, phone="9811111111"):
    return {"trip_id": tid, "seat_nos": seats, "passenger_name": "Kiran Joshi", "passenger_phone": phone,
            "board_point_id": board, "drop_point_id": drop}


check(c.post("/bookings/lock", json=body(["1A"])).status_code == 401, "booking needs a verified mobile when OTP is on")
r = c.post("/auth/otp/send", json={"phone": "9811111111"})
check(r.status_code == 200 and len(r.json()["dev_code"]) == 6, "OTP sent (code shown only in demo mode)")
code = r.json()["dev_code"]
check(any(m["kind"] == "otp" and m["phone"] == "9811111111" and code in m["text"] for m in notify.SENT), "OTP message goes to that phone")
check(q("SELECT count(*) AS n FROM otp_codes WHERE code_hash = %s", (code,))[0]["n"] == 0, "OTP stored only as a hash")
check(c.post("/auth/otp/send", json={"phone": "9811111111"}).status_code == 429, "a new code needs a 30-second wait")
check(c.post("/auth/otp/verify", json={"phone": "9811111111", "code": "000000" if code != "000000" else "111111"}).status_code == 400,
      "wrong code refused")
r = c.post("/auth/otp/verify", json={"phone": "9811111111", "code": code})
check(r.status_code == 200, "right code logs the customer in")
CUST = {"X-Customer-Token": r.json()["token"]}
check(c.post("/auth/otp/verify", json={"phone": "9811111111", "code": code}).status_code == 400, "a code works only once")
check(c.post("/bookings/lock", json=body(["1A"], phone="9822222222"), headers=CUST).status_code == 401,
      "a verified number can only book for itself")
with main.db() as conn:   # five wrong tries end a code
    conn.execute("UPDATE otp_codes SET created_at = created_at - interval '1 minute' WHERE phone = '9833333333'")
code2 = c.post("/auth/otp/send", json={"phone": "9833333333"}).json()["dev_code"]
for _ in range(5):
    c.post("/auth/otp/verify", json={"phone": "9833333333", "code": "000000" if code2 != "000000" else "111111"})
check(c.post("/auth/otp/verify", json={"phone": "9833333333", "code": code2}).status_code == 400, "5 wrong tries end the code")

# ======================= PhonePe =======================
r = c.post("/bookings/lock", json=body(["1A", "1B"]), headers=CUST)
check(r.status_code == 200, "verified customer holds seats")
bid, amount = r.json()["booking_id"], r.json()["amount"]
info = c.get(f"/bookings/{bid}/pay-info").json()
check(info["gateway"] == "phonepe" and info["upi_link"], "pay page offers PhonePe and manual UPI")
r = c.post(f"/bookings/{bid}/phonepe/start")
check(r.status_code == 200 and r.json()["redirect_url"].startswith("https://mercury-uat.phonepe.com/"), "PhonePe order created")
moid = r.json()["merchant_order_id"]
check(M["orders"][moid]["amount"] == amount * 100, "amount sent to PhonePe in paise")
check(M["orders"][moid]["redirect"] == f"https://hellobus.example/index.html?paid={bid}", "PhonePe sends the customer back to the site")
held = q("SELECT min(locked_until) - now() AS left FROM trip_seats WHERE booking_id = %s", (bid,))[0]["left"]
check(held > timedelta(minutes=18), "seats held while the customer is on PhonePe's page")
check(c.post(f"/bookings/{bid}/phonepe/check").json()["status"] == "pending", "still pending until PhonePe says paid")
M["orders"][moid]["state"] = "COMPLETED"
r = c.post(f"/bookings/{bid}/phonepe/check").json()
check(r["status"] == "confirmed" and r["pnr"].startswith("HB"), "ticket issued as soon as PhonePe confirms")
pnr = r["pnr"]
check(any(m["kind"] == "ticket" and pnr in m["text"] for m in notify.SENT), "ticket sent to the passenger's phone")
check(q("SELECT utr, status FROM payments WHERE merchant_order_id = %s", (moid,))[0]["utr"] == "OM" + moid,
      "PhonePe transaction id saved")
check(c.post("/webhooks/phonepe", json={"type": "CHECKOUT_ORDER_COMPLETED", "payload": {"merchantOrderId": moid}}).status_code == 401,
      "webhook without PhonePe's signature refused")
r = c.post("/webhooks/phonepe", headers=HOOK, json={"type": "CHECKOUT_ORDER_COMPLETED", "event": "checkout.order.completed",
           "payload": {"merchantOrderId": moid, "state": "COMPLETED", "amount": amount * 100, "paymentDetails": []}})
check(r.status_code == 200 and q("SELECT count(*) AS n FROM bookings WHERE pnr = %s", (pnr,))[0]["n"] == 1,
      "the same payment reported twice issues one ticket")

# a payment that fails
b2 = c.post("/bookings/lock", json=body(["2A"]), headers=CUST).json()["booking_id"]
m2 = c.post(f"/bookings/{b2}/phonepe/start").json()["merchant_order_id"]
c.post("/webhooks/phonepe", headers=HOOK, json={"type": "CHECKOUT_ORDER_FAILED",
       "payload": {"merchantOrderId": m2, "state": "FAILED", "amount": 1}})
check(q("SELECT status FROM payments WHERE merchant_order_id = %s", (m2,))[0]["status"] == "failed", "failed payment recorded")
check(c.get(f"/bookings/{b2}/status").json()["status"] == "pending", "after a failed payment the customer can try again")
M["fail_pay"] = True
check(c.post(f"/bookings/{b2}/phonepe/start").status_code == 502, "PhonePe down: clear error, nothing breaks")
M["fail_pay"] = False

# a payment that arrives after the seat was sold to someone else
m3 = c.post(f"/bookings/{b2}/phonepe/start").json()["merchant_order_id"]
with main.db() as conn:
    conn.execute("UPDATE trip_seats SET locked_until = now() - interval '1 minute' WHERE booking_id = %s", (b2,))
main.release_expired_locks()
code3 = c.post("/auth/otp/send", json={"phone": "9844444444"}).json()["dev_code"]
OTHER = {"X-Customer-Token": c.post("/auth/otp/verify", json={"phone": "9844444444", "code": code3}).json()["token"]}
check(c.post("/bookings/lock", json=body(["2A"], phone="9844444444"), headers=OTHER).status_code == 200, "someone else takes the seat")
M["orders"][m3]["state"] = "COMPLETED"
c.post("/webhooks/phonepe", headers=HOOK, json={"type": "CHECKOUT_ORDER_COMPLETED",
       "payload": {"merchantOrderId": m3, "state": "COMPLETED", "amount": M["orders"][m3]["amount"],
                   "paymentDetails": [{"transactionId": "T3", "state": "COMPLETED"}]}})
check(any(x["originalMerchantOrderId"] == m3 and x["amount"] == M["orders"][m3]["amount"] for x in M["refunds"]),
      "late payment with no seat left is refunded in full through PhonePe")
check(q("SELECT status FROM payments WHERE merchant_order_id = %s", (m3,))[0]["status"] == "refunded", "late payment marked refunded")

# a payment nobody came back for: the background sweep settles it
b4 = c.post("/bookings/lock", json=body(["3A"]), headers=CUST).json()["booking_id"]
m4 = c.post(f"/bookings/{b4}/phonepe/start").json()["merchant_order_id"]
M["orders"][m4]["state"] = "COMPLETED"
with main.db() as conn:
    conn.execute("UPDATE payments SET created_at = now() - interval '30 minutes' WHERE merchant_order_id = %s", (m4,))
import gateway  # noqa: E402
gateway.sweep()
check(c.get(f"/bookings/{b4}/status").json()["status"] == "confirmed", "payment from a closed page still gets its ticket")

# ======================= customer self-service =======================
mine = c.get("/me/bookings", headers=CUST).json()
check(any(x["pnr"] == pnr and x["refund_if_cancelled"] for x in mine), "customer sees their tickets with the refund if cancelled")
check(c.get("/me/bookings").status_code == 401, "my tickets needs login")
check(c.post(f"/me/bookings/{bid}/cancel", headers=OTHER).status_code == 404, "nobody can cancel another person's ticket")
r = c.post(f"/me/bookings/{bid}/cancel", headers=CUST)
check(r.status_code == 200 and r.json()["refund_status"] == "paid", "customer cancels; PhonePe refund sent at once")
check(any(x["originalMerchantOrderId"] == moid and x["amount"] == r.json()["refund_amount"] * 100 for x in M["refunds"]),
      "refund amount follows the cancellation policy")
check(any(m["kind"] == "cancelled" and pnr in m["text"] for m in notify.SENT), "cancellation message sent")
M["fail_refund"] = True
r = c.post(f"/me/bookings/{b4}/cancel", headers=CUST)
check(r.json()["refund_status"] == "due" and any(x["id"] == b4 for x in c.get("/admin/refunds", headers=OWNER).json()),
      "if PhonePe refuses the refund it goes on the admin's list")
M["fail_refund"] = False
check(c.post("/auth/logout", headers=CUST).status_code == 200 and c.get("/me/bookings", headers=CUST).status_code == 401,
      "customer logout")
who = {(x["action"], x["actor_type"]) for x in c.get("/admin/audit", headers=OWNER, params={"limit": 1000}).json()}
check(("booking.cancel", "customer") in who and ("payment.verify", "gateway") in who and ("refund.sent", "gateway") in who,
      "audit log records customer cancellations and PhonePe events")

# ======================= operator: trip stops =======================
OP = {"X-Api-Key": "demo-operator-1"}
bus = c.get("/operator/1/buses", headers=OP).json()[0]["id"]
day = (datetime.now(IST) + timedelta(days=45)).date().isoformat()
t = c.post("/operator/1/trips", headers=OP, json={"direction": "out", "city": "rajkot", "date": day, "time": "21:30",
                                                   "bus_id": bus, "fare": 700}).json()["trip_id"]
st = c.get(f"/operator/1/trips/{t}/stops", headers=OP).json()
check([s["name_en"] for s in st["stops"]] == ["Surat", "Rajkot"] and st["stops"][1]["fare_from_start"] == 700,
      "a new trip starts with its two cities as stops")
check(c.get(f"/operator/2/trips/{t}/stops", headers={"X-Api-Key": "demo-operator-2"}).status_code == 404,
      "another operator cannot read the stops")
c.patch(f"/operator/1/trips/{t}/fare", headers=OP, json={"fare": 750})
check(c.get(f"/operator/1/trips/{t}/stops", headers=OP).json()["stops"][1]["fare_from_start"] == 750,
      "changing the fare keeps the village-search fare in step")
tal = [x for x in c.get("/talukas").json() if x["name_en"] == "Rajkot"]
check(len(tal) == 1 and tal[0]["district_gu"], "taluka list for proposing a stop")
pid = c.post("/operator/places", headers=OP, json={"taluka_id": tal[0]["id"], "name_gu": "કુવાડવા", "name_en": "Kuvadva"}).json()["place_id"]
c.post(f"/admin/places/{pid}/approve", headers=OWNER)
sur, rjk = st["stops"][0]["place_id"], st["stops"][1]["place_id"]
r = c.put(f"/operator/1/trips/{t}/stops", headers=OP, json={"stops": [
    {"place_id": sur, "offset_min": 0, "fare_from_start": 0},
    {"place_id": pid, "offset_min": 480, "fare_from_start": 650, "can_board": False},
    {"place_id": rjk, "offset_min": 510, "fare_from_start": 750}]})
check(r.status_code == 200, "operator saves stops with a village in between")
st = c.get(f"/operator/1/trips/{t}/stops", headers=OP).json()
check([s["fare_from_start"] for s in st["stops"]] == [0, 650, 750] and st["stops"][1]["can_board"] is False,
      "stops read back in order with fares")
hit = c.get("/search/stops", params={"from_place": pid, "to_place": rjk, "on": day}).json()
check(not any(h["trip_id"] == t for h in hit), "drop-only stop cannot be boarded")
hit = c.get("/search/stops", params={"from_place": sur, "to_place": pid, "on": day}).json()
check(any(h["trip_id"] == t and h["fare"] == 650 for h in hit), "village search finds the trip with the stop fare")
who = {(x["action"], x["actor_type"]) for x in c.get("/admin/audit", headers=OWNER, params={"limit": 1000}).json()}
check({("trip.create", "operator"), ("trip.stops", "operator"), ("place.approve", "admin")} <= who,
      "audit log records operator changes and place approvals")

print("\nALL %d FEATURE CHECKS PASSED" % passed)
