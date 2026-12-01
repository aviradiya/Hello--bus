-- Apply once to an existing Hello Bus database before deploying token-protected API code.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS booking_token_hash TEXT;
