-- Hello Bus: PostgreSQL schema
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE cities (
  id        SERIAL PRIMARY KEY,
  slug      TEXT UNIQUE NOT NULL,
  name_gu   TEXT NOT NULL,
  name_en   TEXT NOT NULL
);

CREATE TABLE operators (
  id            SERIAL PRIMARY KEY,
  name_gu       TEXT NOT NULL,
  name_en       TEXT NOT NULL,
  phone         TEXT,
  commission_pct NUMERIC(4,1) NOT NULL DEFAULT 10.0,
  active        BOOLEAN NOT NULL DEFAULT TRUE,
  api_key_hash  TEXT UNIQUE,                        -- sha256 of the operator's secret key; the key itself is shown once
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE buses (
  id          SERIAL PRIMARY KEY,
  operator_id INT NOT NULL REFERENCES operators(id),
  reg_no      TEXT UNIQUE NOT NULL,
  bus_type    TEXT NOT NULL CHECK (bus_type IN ('ac_sleeper','nonac_sleeper','ac_seater')),
  layout      TEXT NOT NULL CHECK (layout IN ('sleeper','seater'))
);

CREATE TABLE routes (
  id           SERIAL PRIMARY KEY,
  from_city_id INT NOT NULL REFERENCES cities(id),
  to_city_id   INT NOT NULL REFERENCES cities(id),
  duration_min INT NOT NULL,
  UNIQUE (from_city_id, to_city_id)
);

CREATE TABLE boarding_points (
  id       SERIAL PRIMARY KEY,
  city_id  INT NOT NULL REFERENCES cities(id),
  name_gu  TEXT NOT NULL,
  name_en  TEXT NOT NULL,
  kind     TEXT NOT NULL DEFAULT 'both' CHECK (kind IN ('board','drop','both'))
);

CREATE TABLE trips (
  id          SERIAL PRIMARY KEY,
  route_id    INT NOT NULL REFERENCES routes(id),
  bus_id      INT NOT NULL REFERENCES buses(id),
  departs_at  TIMESTAMPTZ NOT NULL,
  arrives_at  TIMESTAMPTZ NOT NULL,
  base_fare   INT NOT NULL CHECK (base_fare > 0),   -- rupees per seat
  status      TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','cancelled','completed')),
  UNIQUE (bus_id, departs_at)
);
CREATE INDEX trips_search_idx ON trips (route_id, departs_at);

CREATE TABLE users (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone      TEXT UNIQUE NOT NULL,
  name       TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE pnr_seq START 100001;               -- ticket numbers: HB100001, HB100002, ...

CREATE TABLE bookings (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  pnr          TEXT UNIQUE,
  trip_id      INT NOT NULL REFERENCES trips(id),
  user_id      UUID REFERENCES users(id),
  passenger_name  TEXT NOT NULL,
  passenger_phone TEXT NOT NULL,
  board_point_id  INT          REFERENCES boarding_points(id),
  drop_point_id   INT          REFERENCES boarding_points(id),
  amount       INT NOT NULL,                        -- rupees, total
  seat_nos     TEXT[] NOT NULL DEFAULT '{}',        -- kept even after a cancellation releases the seats
  status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','payment_submitted','confirmed','cancelled','expired')),
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  -- Set when a confirmed booking is cancelled. refund_status: 'due' until the admin marks it 'paid';
  -- NULL when nothing is to be refunded. Keep in step with migrations/001_refunds.sql.
  cancelled_at  TIMESTAMPTZ,
  refund_amount INT CHECK (refund_amount >= 0),
  refund_status TEXT CHECK (refund_status IN ('due','paid')),
  refunded_at   TIMESTAMPTZ
);
CREATE INDEX bookings_phone_idx ON bookings (passenger_phone, status);

-- One row per seat on a trip. status + locked_until implement the seat lock.
CREATE TABLE trip_seats (
  trip_id      INT NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  seat_no      TEXT NOT NULL,
  price        INT NOT NULL,
  status       TEXT NOT NULL DEFAULT 'available' CHECK (status IN ('available','locked','booked')),
  locked_until TIMESTAMPTZ,
  booking_id   UUID REFERENCES bookings(id),
  PRIMARY KEY (trip_id, seat_no)
);
CREATE INDEX trip_seats_booking_idx ON trip_seats (booking_id);

CREATE TABLE payments (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id  UUID NOT NULL REFERENCES bookings(id),
  method      TEXT NOT NULL DEFAULT 'upi',
  utr         TEXT UNIQUE,               -- 12-digit UPI reference typed by the customer; UNIQUE stops one payment paying for two tickets
  amount      INT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('submitted','verified','rejected','refunded')),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_at  TIMESTAMPTZ
);

CREATE TABLE cancellation_policies (
  id            SERIAL PRIMARY KEY,
  hours_before  INT NOT NULL,        -- cancel at least this many hours before departure
  refund_pct    INT NOT NULL CHECK (refund_pct BETWEEN 0 AND 100)
);
INSERT INTO cancellation_policies (hours_before, refund_pct) VALUES (24, 90), (12, 70), (4, 50), (0, 0);

-- Money handed to operators (what Hello Bus has paid out). Due = confirmed sales - commission - payouts.
CREATE TABLE payouts (
  id          SERIAL PRIMARY KEY,
  operator_id INT NOT NULL REFERENCES operators(id),
  amount      INT NOT NULL CHECK (amount > 0),
  paid_on     DATE NOT NULL DEFAULT current_date,
  note        TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- accounts, audit, OTP, gateway (keep in step with migrations/002_accounts_otp_gateway.sql) ----------
-- Admin accounts. role 'owner' manages the team, operators and payouts; 'staff' does daily work.
CREATE TABLE IF NOT EXISTS admins (
  id            SERIAL PRIMARY KEY,
  username      TEXT UNIQUE NOT NULL,
  name          TEXT NOT NULL,
  role          TEXT NOT NULL DEFAULT 'staff' CHECK (role IN ('owner','staff')),
  password_hash TEXT NOT NULL,
  active        BOOLEAN NOT NULL DEFAULT TRUE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Logged-in sessions of admins and customers. Only a sha256 of the token is stored.
CREATE TABLE IF NOT EXISTS sessions (
  token_hash  TEXT PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('admin','customer')),
  admin_id    INT REFERENCES admins(id),
  phone       TEXT,
  expires_at  TIMESTAMPTZ NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions (expires_at);

-- Who did what. actor_type: admin, master_key, operator, customer, gateway, system.
CREATE TABLE IF NOT EXISTS audit_log (
  id          BIGSERIAL PRIMARY KEY,
  at          TIMESTAMPTZ NOT NULL DEFAULT now(),
  actor_type  TEXT NOT NULL,
  actor_id    TEXT,
  actor_name  TEXT,
  action      TEXT NOT NULL,
  target      TEXT,
  details     JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_log_at_idx ON audit_log (at DESC);
CREATE INDEX IF NOT EXISTS audit_log_action_idx ON audit_log (action, at DESC);

-- One-time login codes sent by SMS/WhatsApp. Only a hash of the code is stored.
CREATE TABLE IF NOT EXISTS otp_codes (
  id          BIGSERIAL PRIMARY KEY,
  phone       TEXT NOT NULL,
  code_hash   TEXT NOT NULL,
  attempts    INT NOT NULL DEFAULT 0,
  used        BOOLEAN NOT NULL DEFAULT FALSE,
  expires_at  TIMESTAMPTZ NOT NULL,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS otp_codes_phone_idx ON otp_codes (phone, created_at DESC);

-- Payment gateway (PhonePe) orders live in payments too: method 'phonepe', utr = gateway transaction id.
ALTER TABLE payments ADD COLUMN IF NOT EXISTS gateway_order_id TEXT;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS merchant_order_id TEXT;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS refund_ref TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS payments_merchant_order_idx ON payments (merchant_order_id);
-- A gateway order is created before the customer pays; it is 'started' until PhonePe says how it ended.
ALTER TABLE payments DROP CONSTRAINT IF EXISTS payments_status_check;
ALTER TABLE payments ADD CONSTRAINT payments_status_check
  CHECK (status IN ('started','submitted','verified','rejected','refunded','failed'));
