# Hello Bus

Gujarat-only online bus booking (Surat to Amreli, Bhavnagar, Rajkot, Junagadh, Jamnagar, Porbandar, Devbhoomi Dwarka and the villages between). Gujarati first, English toggle. Payments online through the PhonePe Payment Gateway (UPI, cards, net banking; confirmed automatically) and/or by UPI to your own UPI ID with the UTR checked by an admin.

Gujarati launch guide: [શરૂ-કરવાની-માર્ગદર્શિકા.md](./શરૂ-કરવાની-માર્ગદર્શિકા.md)

```
backend/   FastAPI + PostgreSQL (schema.sql, places.sql, seed.sql, API files, tests/)
web/       static customer site (installable PWA), operator.html, admin.html; point config.js at the API
android/   Android app (WebView of the customer site, UPI app links); see android/README.md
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

Environment (see `.env.example`):

| Variable | Meaning |
|---|---|
| `DATABASE_URL`, `CORS_ORIGINS` | database; the site's address (defaults to the local sites only) |
| `ADMIN_API_KEY` | master key: use it once to create the first owner account, then keep it for emergencies |
| `UPI_VPA`, `UPI_PAYEE_NAME` | manual UPI payments (admin checks the UTR). Optional if PhonePe is on |
| `PHONEPE_CLIENT_ID`, `PHONEPE_CLIENT_SECRET`, `PHONEPE_CLIENT_VERSION`, `PHONEPE_ENV` | PhonePe Standard Checkout; `sandbox` or `production`. Empty client ID = off |
| `PHONEPE_CALLBACK_USERNAME`, `PHONEPE_CALLBACK_PASSWORD` | the webhook username/password you set in the PhonePe dashboard; webhook URL is `https://<your API>/webhooks/phonepe` |
| `SITE_URL` | customer site address; PhonePe sends the customer back to `SITE_URL/index.html?paid=<booking>` |
| `SMS_PROVIDER` | `console` (default: messages are only printed in the API log) or `whatsapp` |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_API_VERSION`, `WHATSAPP_LANG`, `WHATSAPP_OTP_LANG`, `WHATSAPP_TEMPLATE_OTP/_TICKET/_CANCELLED` | WhatsApp Cloud API (Meta): permanent token, sender phone number ID, Graph API version (default `v23.0`), template languages and names |
| `REQUIRE_OTP`, `OTP_SECRET` | `1` = customers verify their mobile by a code before holding seats. Turn on only once WhatsApp sending works |
| `DEMO_MODE` | `1` only for testing: skips payment, and shows OTP codes on screen |

In `web/config.js` set `HELLOBUS_API` and, optionally, `HELLOBUS_SUPPORT_PHONE`.

**Upgrading an existing database:** run each file in `backend/migrations/` once, in order (each is safe to repeat), for example `docker compose exec -T db psql -U hellobus -d hellobus < backend/migrations/002_accounts_otp_gateway.sql`. A new database gets everything from `schema.sql`.

**First admin account:** `curl -X POST https://<API>/admin/admins -H "X-Api-Key: $ADMIN_API_KEY" -H "Content-Type: application/json" -d '{"username":"owner","name":"Your Name","role":"owner","password":"at-least-10-characters"}'`, then sign in at `admin.html` with that username and password. Add staff from the Team tab.

**WhatsApp templates:** messages Hello Bus starts must use templates approved in WhatsApp Manager. Create these (names can be changed with `WHATSAPP_TEMPLATE_*`):

| Name | Category, language | Body (parameters in this order) |
|---|---|---|
| `hellobus_otp` | Authentication, English (`en`), with a copy-code button | Meta's fixed text: *{{1}} is your verification code.* (the code also goes in the button) |
| `hellobus_ticket` | Utility, Gujarati (`gu`) | `હેલો બસ ટિકિટ કન્ફર્મ ✅ ટિકિટ નં. {{1}}. રૂટ: {{2}}. ઉપડવાનો સમય: {{3}}. સીટ: {{4}}. ચડવાનું: {{5}}. કુલ: {{6}}. બસમાં ચડતી વખતે આ મેસેજ બતાવો.` |
| `hellobus_cancelled` | Utility, Gujarati (`gu`) | `હેલો બસ: તમારી ટિકિટ {{1}} રદ થઈ છે. પરત મળનારી રકમ: {{2}}.` |

If Meta offers authentication templates in Gujarati for your account, create `hellobus_otp` in `gu` and set `WHATSAPP_OTP_LANG=gu`. Messages to a number that has no WhatsApp are accepted by the API and then fail silently (Meta reports that only through its own webhook, which Hello Bus does not read yet), so such a customer gets no OTP.

## How it works

- **Seat locking:** `POST /bookings/lock` runs one `UPDATE ... WHERE status='available'` in a transaction; a short count rolls back and returns 409. Only trips that still run and have not left are bookable, boarding/dropping points must be on the route, and one phone can have at most 3 open holds. A background job (every minute, one API process at a time) frees expired holds.
- **Payment:** the site shows a `upi://pay` link with the exact amount. The customer pays, types the 12-digit UTR (each UTR unique, at most 2 open payments per phone). The admin matches it with the bank statement and verifies; the ticket (`HB100001`...) is issued. Seats stay held 2 hours for this. A payment not checked in time stays on the admin's list: verifying it still issues the ticket if the same seats are free; otherwise the admin refunds and closes it (`/reject?refunded=true`).
- **Tickets on the customer's phone:** the site saves each booking in the browser, so "My tickets" shows its status and ticket after the page is closed. A ticket can also be found by number + mobile (`GET /tickets/{pnr}?phone=`), shared or printed.
- **Operators:** each has their own key (only a sha256 hash is stored), can act only on their own buses and trips. Admin creates operators, rotates keys, records payouts; due = confirmed sales - commission - payouts.
- **Villages:** districts > talukas > places with Gujarati/English/alias trigram search. Operators define trip stops with cumulative fares (`PUT /operator/{op}/trips/{id}/stops`); stop-to-stop fares are derived. A booked seat is held for the whole trip (no segment reuse).
- **Admin accounts and history:** each admin signs in with a username and password (PBKDF2, 240k rounds; 5 wrong tries lock the name for 15 minutes; sessions last 12 hours, only a hash is stored). Owners do everything; staff verify payments, cancel tickets, mark refunds and approve places, but cannot add operators, change keys, record payouts or manage the team. Every action on money, tickets, trips, stops, places and accounts is written to `audit_log` (who, what, when, details), shown to owners in the History tab.
- **Customer OTP:** `POST /auth/otp/send` and `/auth/otp/verify` (6 digits, 5 minutes, 5 tries, at most 3 codes per 15 minutes, only an HMAC of the code is stored) give a 30-day token. With it "My tickets" lists every ticket on that mobile, and the customer can cancel a ticket themselves. With `REQUIRE_OTP=1` a seat hold needs a token for the passenger's mobile. Tickets and cancellations are also sent by SMS through `notify.py`.
- **PhonePe:** `POST /bookings/{id}/phonepe/start` creates a Standard Checkout order (seats held 20 minutes) and returns PhonePe's page. The booking is confirmed by the webhook or, when the customer comes back, by `POST /bookings/{id}/phonepe/check`, which asks PhonePe for the order status; both are safe to repeat. A payment that arrives after the seats were lost is refunded automatically. Cancelling a ticket paid through PhonePe sends the refund through PhonePe at once; if that fails it stays on the admin's refund list.
- **Stops screen:** in the operator panel, "સ્ટોપ" on a trip shows its stops; the operator adds villages by search, sets the time after departure and the fare from the first stop, marks boarding/dropping, reorders, saves, and can copy the stops to the other upcoming trips of the route. A missing village can be proposed for admin approval.
- **Cancellation refunds:** more than 24h 90%, 12-24h 70%, 4-12h 50%, under 4h 0%. The operator (own trips) or the admin (any ticket, found by number) cancels; the amount is stored as a refund due and listed for the admin, who pays it by hand and marks it paid. The part not refunded counts as a sale, so the operator gets their share of the cancellation fee.

## Tested, and not tested

`backend/tests/test_flow.py` (100 checks) runs against a real PostgreSQL 16: search, seat race (10 threads, 1 winner), UPI flow, expiry and late verification, cancellation and refunds, per-operator keys, village search, stop-wise pricing, payouts. `backend/tests/test_http.py` (22 checks, needs `httpx`) goes through FastAPI over HTTP: auth headers, validation, CORS. `backend/tests/test_features.py` (69 checks) covers admin accounts and roles, lockout, the audit log, OTP limits, PhonePe success, duplicate and failed webhooks, gateway down, late payment with automatic refund, customer self-cancel with PhonePe refund, and the stops screen API. `backend/tests/test_whatsapp.py` (17 checks, no database) checks the exact WhatsApp Cloud API requests against a local stand-in. CI runs all four. The full flows (UPI: book, pay, reopen, verify, cancel, refund; and OTP login, PhonePe pay and return, self-cancel, operator stops, admin login, team and history) were also clicked through in Chromium against the real API. Run the tests with `DATABASE_URL=... ADMIN_API_KEY=a python backend/tests/test_flow.py` on a throwaway database (they write test rows).

**Not tested:** Docker, real UPI money, real phones, and **the real PhonePe service**: PhonePe's own documentation site could not be reached from the build machine, so `phonepe.py` follows PhonePe's official Python SDK (endpoints, fields, OAuth, webhook check) and is tested against a local stand-in built from it. Try it with PhonePe's sandbox keys before going live. WhatsApp sending is written from Meta's Cloud API format and tested only against a local stand-in: graph.facebook.com could not be reached from the build machine. Send yourself a test ticket before going live.

**Not built:** customer OTP login (so customers cannot cancel by themselves), SMS/WhatsApp tickets, automatic payment confirmation (needs a payment gateway), Play Store packaging, real taluka/village data (sample CSV only), operator UI for trip stops (API only), segment-level seat reuse, separate admin accounts with an audit trail.
