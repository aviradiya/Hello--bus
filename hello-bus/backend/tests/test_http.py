"""HTTP checks through FastAPI itself: routing, headers, validation, CORS.
test_flow.py calls the functions directly; this file covers what only shows up over HTTP.

    DATABASE_URL=... ADMIN_API_KEY=a UPI_VPA=test@upi python tests/test_http.py

Needs httpx (pip install httpx). Run it on the same throwaway database as test_flow.py.
"""
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("UPI_VPA", "test@upi")

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402

c = TestClient(main.app)   # not used as a context manager, so the background expiry job does not start
ADMIN = {"X-Api-Key": os.environ["ADMIN_API_KEY"]}
passed = 0


def check(cond, label):
    global passed
    if not cond:
        raise AssertionError(label)
    passed += 1
    print("ok  ", label)


check(c.get("/cities").status_code == 200, "public city list")
check(c.get("/openapi.json").status_code == 200, "API docs build")

# ---- auth ----
check(c.get("/operator/1/me").status_code == 401, "operator page without a key is refused")
check(c.get("/operator/1/me", headers={"X-Api-Key": "demo-operator-2"}).status_code == 401, "another operator's key is refused")
check(c.get("/operator/1/me", headers={"X-Api-Key": "demo-operator-1"}).status_code == 200, "own key works")
for path in ("/admin/operators", "/admin/payments/pending", "/admin/refunds", "/admin/places/pending", "/admin/tickets/HB100001"):
    check(c.get(path).status_code == 401 and c.get(path, headers={"X-Api-Key": "wrong"}).status_code == 401,
          "admin %s needs the admin key" % path)
check(c.get("/admin/refunds", headers=ADMIN).status_code == 200, "admin key works")
check(c.post("/bookings/00000000-0000-0000-0000-000000000000/cancel").status_code == 401, "cancel needs a key")

# ---- validation ----
tomorrow = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=1)).date().isoformat()
trips = c.get("/search", params={"from_city": "surat", "to_city": "rajkot", "on": tomorrow}).json()
check(len(trips) > 0, "search over HTTP")
tid = trips[-1]["trip_id"]
pts = c.get("/trips/%d/seats" % tid).json()["points"]
board = [p["id"] for p in pts if p["city"] == "surat"][0]
drop = [p["id"] for p in pts if p["city"] == "rajkot"][0]
body = {"trip_id": tid, "seat_nos": ["9C"], "passenger_name": "HTTP Test", "passenger_phone": "12345",
        "board_point_id": board, "drop_point_id": drop}
check(c.post("/bookings/lock", json=body).status_code == 422, "bad mobile number is 422")
body["passenger_phone"] = "9888888888"
check(c.post("/bookings/lock", json=dict(body, seat_nos=[])).status_code == 422, "no seats is 422")
r = c.post("/bookings/lock", json=body)
check(r.status_code == 200 and r.json()["amount"] > 0, "lock over HTTP")
bid = r.json()["booking_id"]
check(c.get("/bookings/%s/pay-info" % bid).json()["upi_link"].startswith("upi://pay"), "pay info over HTTP")
check(c.post("/bookings/%s/submit-utr" % bid, json={"utr": "12ab"}).status_code == 422, "bad UTR is 422")
check(c.get("/bookings/not-a-uuid/status").status_code == 404, "bad booking id is 404")
check(c.get("/tickets/HB000000", params={"phone": "9888888888"}).status_code == 404, "unknown ticket is 404")

# ---- CORS ----
ok = c.options("/cities", headers={"Origin": "http://localhost:8080", "Access-Control-Request-Method": "GET"})
check(ok.headers.get("access-control-allow-origin") == "http://localhost:8080", "the site's own address is allowed")
bad = c.options("/cities", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
check("access-control-allow-origin" not in bad.headers, "other websites are not allowed")

print("\nALL %d HTTP CHECKS PASSED" % passed)
