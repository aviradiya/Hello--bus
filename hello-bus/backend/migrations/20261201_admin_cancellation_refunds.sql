-- Admin-reviewed cancellation decisions and manual refund tracking.
ALTER TABLE customer_cancellation_requests
  DROP CONSTRAINT IF EXISTS customer_cancellation_requests_status_check;
ALTER TABLE customer_cancellation_requests
  ADD CONSTRAINT customer_cancellation_requests_status_check
  CHECK (status IN ('pending_review','approved','rejected','withdrawn'));

CREATE TABLE IF NOT EXISTS customer_refunds (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  cancellation_request_id UUID NOT NULL UNIQUE REFERENCES customer_cancellation_requests(id),
  booking_id UUID NOT NULL REFERENCES bookings(id),
  amount INTEGER NOT NULL CHECK (amount >= 0),
  status TEXT NOT NULL DEFAULT 'pending_manual'
    CHECK (status IN ('pending_manual','marked_refunded','not_required')),
  payment_reference TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ,
  admin_note TEXT
);
CREATE INDEX IF NOT EXISTS customer_refunds_status_idx
  ON customer_refunds (status, created_at DESC);
