-- OTP request throttling and short-lived verified customer sessions.
CREATE TABLE IF NOT EXISTS customer_otp_request_events (
  id BIGSERIAL PRIMARY KEY,
  phone TEXT NOT NULL CHECK (phone ~ '^[6-9][0-9]{9}$'),
  ip_hash TEXT NOT NULL,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS customer_otp_phone_request_idx
  ON customer_otp_request_events (phone, requested_at DESC);
CREATE INDEX IF NOT EXISTS customer_otp_ip_request_idx
  ON customer_otp_request_events (ip_hash, requested_at DESC);

CREATE TABLE IF NOT EXISTS customer_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone TEXT NOT NULL CHECK (phone ~ '^[6-9][0-9]{9}$'),
  token_hash TEXT NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS customer_sessions_phone_idx
  ON customer_sessions (phone, expires_at DESC);
