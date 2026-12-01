-- Customer cancellation requests require a verified phone session.
CREATE TABLE IF NOT EXISTS customer_cancellation_requests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id UUID NOT NULL REFERENCES bookings(id),
  customer_phone TEXT NOT NULL CHECK (customer_phone ~ '^[6-9][0-9]{9}$'),
  reason TEXT,
  status TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (status IN ('pending_review','approved','rejected','withdrawn')),
  requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  reviewed_at TIMESTAMPTZ,
  review_note TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS customer_cancellation_one_open_idx
  ON customer_cancellation_requests (booking_id)
  WHERE status = 'pending_review';
CREATE INDEX IF NOT EXISTS customer_cancellation_phone_idx
  ON customer_cancellation_requests (customer_phone, requested_at DESC);
