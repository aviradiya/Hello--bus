# Hello Bus — Customer Booking Security Audit

Date: 2026-12-01
Branch: security/customer-booking-access
Base: main at eea326f6494501c5c97b620d69ac493238c4478b

## Scope reviewed
- Backend booking creation, UPI payment/status endpoints, demo confirmation and cancellation
- Admin payment verification and operator authorization
- Customer and operator browser JavaScript
- Database booking/payment schema
- Latest GitHub Actions run 46580831090 (successful)

## Confirmed findings

### Critical — booking endpoints are not customer-authenticated
The following endpoints accept only a booking UUID and do not verify possession of a customer credential:
- GET /bookings/{booking_id}/pay-info
- GET /bookings/{booking_id}/status
- POST /bookings/{booking_id}/submit-utr
- POST /bookings/{booking_id}/demo-confirm (demo mode only)

UUIDs are difficult to guess but are not an authentication mechanism. A leaked booking URL/ID can expose payment/ticket state or permit UTR submission. Implement a high-entropy per-booking capability token, store only its hash, and require it on all customer-owned booking endpoints. Do not place it in URLs or logs.

### High — customer OTP is not implemented
The users table exists but booking creation does not authenticate a user or link the booking to a verified account. OTP requires a selected SMS/WhatsApp provider, rate limits, expiry, attempt limits, and secure secret handling. Do not claim OTP is available until an actual provider and delivery tests exist.

### High — cancellation/refund is only a partial workflow
Cancellation is restricted to admin/operator keys, which is safer than public self-service. However, the route calculates a refund and releases seats without executing a bank/gateway refund. The response must not be represented to customers as a completed refund. A refund ledger/state machine and payment execution/reconciliation are required before launch.

### High — demo confirmation must remain disabled in production
The demo-confirm endpoint is gated by DEMO_MODE. Production deployment must explicitly set DEMO_MODE=0 and test that the endpoint returns 404.

### High — deployment is not configured
Customer config currently points to localhost:8000. A public deployment needs a real HTTPS API origin, restrictive CORS allowlist, production secrets, database backups, and monitoring.

### Medium — operator cancellation UI/API key integration needs end-to-end verification
Backend cancellation requires an admin or owning operator X-Api-Key. The operator panel's cancellation request was observed calling the endpoint without an explicit key override; verify its shared request helper sends the operator key and test a real HTTP request. Direct Python function tests do not prove this browser flow.

## Verified positives
- Latest CI job completed successfully.
- Test flow covers seat contention, UTR uniqueness, payment verification/rejection, operator-key ownership, stop-wise fares, and payout calculations.
- Python compilation, customer JS syntax, and Docker Compose config checks pass.

## Required acceptance tests before production
1. Booking UUID alone cannot access pay-info, status, submit-utr, or demo-confirm.
2. Correct booking capability token works; wrong/missing token returns 401/403.
3. Token is generated with a cryptographically secure random generator and only a hash is stored.
4. Token never appears in URL, server logs, or analytics.
5. OTP issue/verify flows enforce expiry, resend throttles, attempt limits, and phone ownership before linking bookings.
6. Operator can cancel only its own booking; another operator and unauthenticated browser cannot.
7. Refund is marked pending until the actual payment provider confirms it; never label calculated refund as paid.
8. Production config uses HTTPS, restrictive CORS, DEMO_MODE=0, and non-demo secrets.
9. Browser-based mobile E2E test covers search → seat hold → pay → status → ticket.

## Release decision
NOT APPROVED FOR LIVE CUSTOMER BOOKINGS. This branch records the findings and implementation requirements; it does not claim that OTP, booking tokens, gateway refunds, or production deployment have been implemented.
