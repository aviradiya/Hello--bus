# Hello Bus

Gujarat-only online bus booking (Surat to Amreli, Bhavnagar, Rajkot, Junagadh, Jamnagar, Porbandar, Devbhoomi Dwarka and the villages between). Gujarati first, English toggle. Payments by UPI (GPay, PhonePe or any UPI app), verified by an admin.

Gujarati launch guide: [શરૂ-કરવાની-માર્ગદર્શિકા.md](./શરૂ-કરવાની-માર્ગદર્શિકા.md)

```
backend/   FastAPI + PostgreSQL (schema.sql, places.sql, seed.sql, API files, tests/)
web/       static customer site (installable PWA), operator.html, admin.html; point config.js at the API
docker-compose.yml   db + api + web in one command
```

## Run

```bash
cp .env.example .env              # set unique strong secrets and your business UPI ID
docker compose up --build        # site http://localhost:8080, API docs http://localhost:8000/docs
# Demo data is optional and must never be enabled on production:
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build
```

Without Docker: create a Postgres database, run `schema.sql`, `places.sql`, `seed.sql` (demo data), then

```bash
cd backend && pip install -r requirements.txt
export DATABASE_URL=postgresql://localhost/hellobus ADMIN_API_KEY=long-secret \
       UPI_VPA=yourbusiness@bank UPI_PAYEE_NAME="Hello Bus"
uvicorn main:app
cd ../web && python3 -m http.server 5500
```

Environment: `DATABASE_URL`, `ADMIN_API_KEY`, `UPI_VPA`, `UPI_PAYEE_NAME`, `CORS_ORIGINS` (defaults to the local sites only; set it to your site's address); `DEMO_MODE=1` only for testing (skips payment). In `web/config.js` set `HELLOBUS_API` and, optionally, `HELLOBUS_SUPPORT_PHONE`.

**Upgrading a database created before refund tracking:** run `backend/migrations/001_refunds.sql` once (safe to repeat), for example `docker compose exec -T db psql -U hellobus -d hellobus < backend/migrations/001_refunds.sql`.

## How it works

- **Seat locking:** `POST /bookings/lock` runs one `UPDATE ... WHERE status='available'` in a transaction; a short count rolls back and returns 409. Only trips that still run and have not left are bookable, boarding/dropping points must be on the route, and one phone can have at most 3 open holds. A background job (every minute, one API process at a time) frees expired holds.
- **Payment:** the site shows a `upi://pay` link with the exact amount. The customer pays, types the 12-digit UTR (each UTR unique, at most 2 open payments per phone). The admin matches it with the bank statement and verifies; the ticket (`HB100001`...) is issued. Seats stay held 2 hours for this. A payment not checked in time stays on the admin's list: verifying it still issues the ticket if the same seats are free; otherwise the admin refunds and closes it (`/reject?refunded=true`).
- **Tickets on the customer's phone:** the site saves each booking in the browser, so "My tickets" shows its status and ticket after the page is closed. A ticket can also be found by number + mobile (`GET /tickets/{pnr}?phone=`), shared or printed.
- **Operators:** each has their own key (only a sha256 hash is stored), can act only on their own buses and trips. Admin creates operators, rotates keys, records payouts; due = confirmed sales - commission - payouts.
- **Villages:** districts > talukas > places with Gujarati/English/alias trigram search. Operators define trip stops with cumulative fares (`PUT /operator/{op}/trips/{id}/stops`); stop-to-stop fares are derived. A booked seat is held for the whole trip (no segment reuse).
- **Cancellation refunds:** more than 24h 90%, 12-24h 70%, 4-12h 50%, under 4h 0%. The operator (own trips) or the admin (any ticket, found by number) cancels; the amount is stored as a refund due and listed for the admin, who pays it by hand and marks it paid. The part not refunded counts as a sale, so the operator gets their share of the cancellation fee.

## Tested, and not tested

`backend/tests/test_flow.py` (100 checks) runs against a real PostgreSQL 16: search, seat race (10 threads, 1 winner), UPI flow, expiry and late verification, cancellation and refunds, per-operator keys, village search, stop-wise pricing, payouts. `backend/tests/test_http.py` (22 checks, needs `httpx`) goes through FastAPI over HTTP: auth headers, validation, CORS. CI runs both. The full flow (book, pay, reopen the page, verify, cancel, refund) was also clicked through in Chromium against the real API. Run the tests with `DATABASE_URL=... ADMIN_API_KEY=a python backend/tests/test_flow.py` on a throwaway database (they write test rows).

**Not tested:** Docker, real UPI money, real phones.

**Not built:** customer OTP login (so customers cannot cancel by themselves), SMS/WhatsApp tickets, automatic payment confirmation (needs a payment gateway), Play Store packaging, real taluka/village data (sample CSV only), operator UI for trip stops (API only), segment-level seat reuse, separate admin accounts with an audit trail.
