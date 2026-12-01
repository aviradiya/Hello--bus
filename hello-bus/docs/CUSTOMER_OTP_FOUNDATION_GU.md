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
