-- Hello Bus: refund tracking for cancelled tickets.
-- New databases get these from schema.sql. Run this once on a database created before it:
--   docker compose exec -T db psql -U hellobus -d hellobus < backend/migrations/001_refunds.sql
-- Safe to run again.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS cancelled_at  TIMESTAMPTZ;
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refund_amount INT CHECK (refund_amount >= 0);
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refund_status TEXT CHECK (refund_status IN ('due','paid'));
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS refunded_at   TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS bookings_phone_idx ON bookings (passenger_phone, status);
