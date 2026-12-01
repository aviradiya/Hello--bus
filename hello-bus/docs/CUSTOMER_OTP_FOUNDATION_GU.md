# Customer mobile OTP foundation

Status: database foundation only; SMS delivery and customer authentication are NOT enabled.

## Migration
Apply `backend/migrations/20261201_customer_otp_foundation.sql` after the base schema. It creates `customer_otp_challenges` with:
- Indian mobile number format validation
- purpose separation (booking, account, cancellation)
- expiry and resend cooldown timestamps
- bounded verification attempts
- verified/consumed timestamps
- indexes for phone history and expiry cleanup

Only a keyed digest should be stored in `otp_digest`. Use an environment-managed secret pepper and constant-time comparison. Never store or log the raw OTP, return it from an API, or use a predictable/demo OTP.

## Required API behavior before enabling SMS
1. Request endpoint validates the mobile number and purpose.
2. Apply per-phone and per-IP request limits before generating a code.
3. Enforce resend cooldown and a rolling daily send cap.
4. Generate a cryptographically random 6-digit code; store a keyed HMAC digest with a short expiry (5 minutes).
5. Send through a configured SMS provider adapter. If no provider is configured or delivery fails, do not report success; invalidate the challenge or mark delivery failed.
6. Verify endpoint locks the challenge row, rejects expired/consumed/locked challenges, increments attempts atomically, and compares digests in constant time.
7. On success, mark verified once and issue a short-lived signed customer session. Do not accept a client-supplied `verified=true`.
8. Bind customer session to the verified phone and require it for customer-owned booking actions.

## Current limitation
This commit does not add request/verify endpoints, does not send SMS, does not verify customer ownership, and does not change the public booking-lock flow. Those steps require an agreed SMS provider and a complete session/authentication integration. The existing per-phone three-hold limit remains a deterrent only because the phone is not yet OTP-verified.

## Deployment
Apply the migration before deploying code that uses this table. Keep OTP pepper and SMS credentials in the hosting provider's secret manager/environment, never in Git or frontend JavaScript. Use HTTPS and configure trusted proxy IP handling before relying on IP rate limits.


## Customer-friendly OTP Auto-fill decision (2026-12-01)

OTP is optional for ordinary booking. Do not show an OTP step unless a protected action genuinely requires phone verification (for example, recovering a booking or a sensitive cancellation). The normal guest-booking flow should remain usable without creating an account or entering an OTP.

When OTP is required on Android Chrome:
- Render a single OTP input with `autocomplete="one-time-code"`, `inputmode="numeric"`, and a six-character limit.
- Use the browser WebOTP API where available, with explicit user-gesture initiation and graceful timeout/fallback. The browser may offer the SMS code automatically; do not attempt to read all SMS messages.
- If WebOTP is unavailable or the user declines, keep manual entry available.
- Never block the flow solely because auto-fill is unsupported.
- SMS must use the WebOTP origin-bound format and the production website's actual origin hash. Do not guess or hardcode a hash before the production domain is selected.
- Do not mark a phone verified merely because the browser auto-filled a code; the server must verify the code and issue the verified session.

The helper `web/otp-autofill.js` is a provider-independent browser helper only. It does not send SMS, create OTP challenges, or authenticate a customer. It must be connected to a real OTP screen only after the request/verify API and SMS provider are implemented and tested.


## SMS provider boundary (2026-12-01)

The backend now defines a provider-neutral delivery contract in
`backend/sms_provider.py`. It accepts an injected adapter and validates the
Indian mobile number, six-digit code, and challenge purpose before calling it.
If no adapter is configured, delivery fails closed; the code does not claim an
SMS was sent. Provider exceptions are converted to a sanitized error so a
vendor response cannot leak the OTP or phone number through the exception text.

CI uses only a fake in-memory provider. It does not contact a vendor, send SMS,
or require credentials. No vendor has been selected and no production SMS
adapter, OTP request/verify HTTP endpoint, customer session, or customer-owned
booking authorization is enabled yet. Those remain separate implementation
and deployment steps.


## OTP API lifecycle (2026-12-01)

Two backend routes are now registered:
- `POST /customer/otp/request` accepts an Indian mobile number and purpose.
- `POST /customer/otp/verify` accepts the challenge ID, same phone, and six-digit code.

The request path applies a 60-second resend wait, up to 3 requests per phone per hour,
5 per phone per 24 hours, and 10 per source IP per hour. IP is taken from the direct
connection and hashed with the server pepper; forwarded headers are deliberately not
trusted until proxy configuration is reviewed. A request is not reported successful
unless an injected provider accepts the SMS. With no provider configured, the route
returns HTTP 503 and creates no challenge.

Verification locks the challenge row, commits failed attempt counts, rejects expired,
consumed, mismatched, or exhausted challenges, and compares the keyed digest in
constant time. A successful verification consumes the challenge and issues a random
12-hour customer session token; only its SHA-256 hash is stored in the database.
The token is returned once to the client.

Important remaining work: customer sessions are not yet enforced by booking, cancellation,
or account endpoints; there is no revoke/logout or session-auth dependency yet. The
OTP request/verify routes are backend foundations and are not connected to the customer
website. SMS remains disabled. CI tests use only an in-memory fake provider and do not
send real messages.


## Customer session endpoints (2026-12-01)

After successful OTP verification:
- `GET /customer/otp/me` validates the `Authorization: Bearer <token>` header and returns the verified phone.
- `GET /customer/otp/bookings` returns at most 100 bookings whose passenger phone matches the verified session phone.
- `POST /customer/otp/logout` revokes the current session.

Session tokens are hashed in the database, expire after 12 hours, and are rejected after logout or expiry. These endpoints do not reveal bookings for a different phone. The existing per-booking access token continues to protect payment and status actions.

Not yet implemented: customer self-service cancellation, customer support requests, browser-side session storage/UI, CSRF strategy for any future cookie-based sessions, or tying a booking to a verified customer account at the time of seat lock. Booking history currently matches the verified phone against passenger_phone; a typed passenger phone is not proof of ownership until the customer verifies it.


## Verified customer cancellation request (2026-12-01)

A new migration, `backend/migrations/20261201_customer_cancellation_requests.sql`, creates
a request queue with one open request per booking. The API route is
`POST /customer/otp/bookings/{booking_id}/cancellation-request` and requires
`Authorization: Bearer <customer_session>`.

The server verifies that the session phone exactly matches the booking's passenger
phone, the booking is confirmed, and departure has not passed. It records a
`pending_review` request and returns a refund preview calculated from the current
cancellation policy. The response explicitly says the ticket remains confirmed
until reviewed.

This is only a request workflow. It does not cancel a ticket, release seats,
approve/reject the request, or execute a refund. Admin review UI/API and gateway
refund execution remain unimplemented. Refund preview is indicative and must be
confirmed by the authorized reviewer before any cancellation decision.


## Admin cancellation review and manual refund controls (2026-12-01)

The migration `backend/migrations/20261201_admin_cancellation_refunds.sql` adds
a refund ledger linked one-to-one to an approved cancellation request.

Admin routes (all protected by the existing `X-Api-Key` admin key):
- `GET /admin/customer-cancellations?status=pending_review` lists the review queue.
- `POST /admin/customer-cancellations/{request_id}/approve` approves an eligible request, cancels the booking, releases its seats, and creates a refund ledger entry.
- `POST /admin/customer-cancellations/{request_id}/reject` rejects a pending request without changing the booking.
- `GET /admin/customer-refunds?status=pending_manual` lists refunds that need manual action.
- `POST /admin/customer-refunds/{refund_id}/mark-refunded` records a payment reference after an administrator has already sent the money outside Hello Bus.

Refund calculation uses the cancellation policy percentage against the lesser of booking amount and verified payment total. No verified payment means no refund is due. A departure that has already passed cannot be approved. Approval is not a payment transfer; the refund ledger stays `pending_manual` until the external refund is completed and recorded.

Important limitations: no gateway integration, no automatic bank/UPI transfer, no admin web UI, and no real refund execution. The admin key remains the only authorization boundary for these routes and must be kept secret. CI applies the new migration; test execution still needs confirmation.


The admin cancellation/refund implementation has database-backed coverage added to
`backend/tests/test_flow.py`: queue visibility, approval, seat release, verified-payment
refund calculation, and recording an externally completed refund. These checks run only
against the disposable PostgreSQL CI database; they have not yet been confirmed green
for this latest branch head.


## Gujarati admin cancellation/refund dashboard (2026-12-01)

A phone-friendly page is available at `web/admin-cancellations.html` and is linked
from the existing admin page. It reuses the existing `hb_admin_key` stored by the
admin login and calls the protected admin cancellation/refund APIs.

The page provides:
- Pending customer cancellation requests with PNR, passenger, phone, route,
  departure, seats, amount, request reason and request time.
- Approve/reject actions with a confirmation step and optional review note.
- Pending manual refunds with amount and customer phone.
- A transaction-reference field to record a refund only after it has actually
  been sent externally, with a second confirmation prompt.

The dashboard does not initiate a bank/UPI transfer. Customer support tickets
are not included in this page because a corresponding admin support queue/API
has not been verified as available. The CI workflow now checks the syntax of
both admin JavaScript files; the latest workflow result remains unverified.
