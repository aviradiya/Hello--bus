-- Hello Bus customer OTP foundation.
-- This migration stores only keyed OTP digests; raw OTP values are never persisted.
CREATE TABLE IF NOT EXISTS customer_otp_challenges (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone TEXT NOT NULL CHECK (phone ~ '^[6-9][0-9]{9}$'),
  otp_digest TEXT NOT NULL,
  purpose TEXT NOT NULL DEFAULT 'booking' CHECK (purpose IN ('booking','account','cancellation')),
  expires_at TIMESTAMPTZ NOT NULL,
  resend_after TIMESTAMPTZ NOT NULL,
  attempts_used INT NOT NULL DEFAULT 0 CHECK (attempts_used >= 0),
  max_attempts INT NOT NULL DEFAULT 5 CHECK (max_attempts BETWEEN 1 AND 10),
  verified_at TIMESTAMPTZ,
  consumed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS customer_otp_phone_created_idx
  ON customer_otp_challenges (phone, created_at DESC);
CREATE INDEX IF NOT EXISTS customer_otp_expiry_idx
  ON customer_otp_challenges (expires_at)
  WHERE verified_at IS NULL AND consumed_at IS NULL;

-- Phone verification is intentionally separate from booking's passenger_phone.
-- Do not treat a typed phone number as verified until an OTP challenge is completed.
