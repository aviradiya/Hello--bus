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

Environment: `DATABASE_URL`, `ADMIN_API_KEY`, `UPI_VPA`, `UPI_PAYEE_NAME`, `CORS_ORIGINS`; `DEMO_MODE=1` only for testing (skips payment).

## How it works

- **Seat locking:** `POST /bookings/lock` runs one `UPDATE ... WHERE status='available'` in a transaction; a short count rolls back and returns 409. A background job (every minute) frees expired holds.
- **Payment:** the site shows a `upi://pay` link with the exact amount. The customer pays, types the 12-digit UTR (each UTR unique, at most 2 open payments per phone). The admin matches it with the bank statement and verifies; the ticket (`HB100001`...) is issued. Rejected or unverified holds expire after 2 hours.
- **Operators:** each has their own key (only a sha256 hash is stored), can act only on their own buses and trips. Admin creates operators, rotates keys, records payouts; due = confirmed sales - commission - payouts.
- **Villages:** districts > talukas > places with Gujarati/English/alias trigram search. Operators define trip stops with cumulative fares (`PUT /operator/{op}/trips/{id}/stops`); stop-to-stop fares are derived. A booked seat is held for the whole trip (no segment reuse).
- **Cancellation refunds:** more than 24h 90%, 12-24h 70%, 4-12h 50%, under 4h 0%. The API computes the amount; the refund is paid manually.

## Tested, and not tested

`backend/tests/test_flow.py` (71 checks) ran against a real PostgreSQL 16: search, seat race (10 threads, 1 winner), UPI flow, expiry, cancellation, per-operator keys, village search, stop-wise pricing, payouts. The three web pages were exercised in Chromium against a mock API. Run the test with `DATABASE_URL=... ADMIN_API_KEY=a python backend/tests/test_flow.py` on a throwaway database (it writes test rows).

**Not tested:** the HTTP layer under real FastAPI (the test calls the endpoint functions directly), Docker, real UPI money, real phones.

**Not built:** customer OTP login, SMS/WhatsApp tickets, automatic payment confirmation (needs a payment gateway), Play Store packaging, real taluka/village data (sample CSV only), operator UI for trip stops (API only), segment-level seat reuse.
