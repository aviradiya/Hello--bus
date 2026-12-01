-- Hello Bus: Gujarat places (district > taluka > village) and stop-wise trips.
-- Run after schema.sql. Additive: existing tables stay as they are.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE districts (
  id      SERIAL PRIMARY KEY,
  name_gu TEXT NOT NULL,
  name_en TEXT NOT NULL UNIQUE
);

CREATE TABLE talukas (
  id          SERIAL PRIMARY KEY,
  district_id INT NOT NULL REFERENCES districts(id),
  name_gu     TEXT NOT NULL,
  name_en     TEXT NOT NULL,
  UNIQUE (district_id, name_en)
);

-- A place is any stop a passenger can pick: city, town or village.
-- Load the real list from the official Gujarat village directory (census / state
-- government data); do not type it from memory.
CREATE TABLE places (
  id         SERIAL PRIMARY KEY,
  taluka_id  INT NOT NULL REFERENCES talukas(id),
  kind       TEXT NOT NULL DEFAULT 'village' CHECK (kind IN ('city','town','village')),
  name_gu    TEXT NOT NULL,
  name_en    TEXT NOT NULL,
  aliases    TEXT[] NOT NULL DEFAULT '{}',          -- spelling variants, e.g. {'જુનાગઢ'}
  lat        NUMERIC(9,6),
  lng        NUMERIC(9,6),
  status     TEXT NOT NULL DEFAULT 'approved' CHECK (status IN ('pending','approved','rejected')),
  added_by_operator INT REFERENCES operators(id),   -- set when an operator proposes a new stop
  city_id    INT UNIQUE REFERENCES cities(id),      -- set for the 8 main cities that routes start and end in
  UNIQUE (taluka_id, name_en)
);
CREATE INDEX places_name_gu_trgm ON places USING gin (name_gu gin_trgm_ops);
CREATE INDEX places_name_en_trgm ON places USING gin (name_en gin_trgm_ops);

-- Where one trip stops, in order. offset_min = minutes after the trip's departure.
CREATE TABLE trip_stops (
  trip_id     INT NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  place_id    INT NOT NULL REFERENCES places(id),
  stop_order  INT NOT NULL,
  offset_min  INT NOT NULL CHECK (offset_min >= 0),
  can_board   BOOLEAN NOT NULL DEFAULT TRUE,
  can_drop    BOOLEAN NOT NULL DEFAULT TRUE,
  PRIMARY KEY (trip_id, stop_order),
  UNIQUE (trip_id, place_id)
);

-- Fare from one stop to a later stop on the same trip, set by the operator.
CREATE TABLE stop_fares (
  trip_id       INT NOT NULL,
  from_place_id INT NOT NULL,
  to_place_id   INT NOT NULL,
  fare          INT NOT NULL CHECK (fare > 0),
  PRIMARY KEY (trip_id, from_place_id, to_place_id),
  FOREIGN KEY (trip_id, from_place_id) REFERENCES trip_stops (trip_id, place_id) ON DELETE CASCADE,
  FOREIGN KEY (trip_id, to_place_id)   REFERENCES trip_stops (trip_id, place_id) ON DELETE CASCADE
);

-- Seats are per trip; a seat is free for a segment only if no confirmed booking
-- overlaps it. Store the segment on each booking.
ALTER TABLE bookings ADD COLUMN from_place_id INT REFERENCES places(id);
ALTER TABLE bookings ADD COLUMN to_place_id   INT REFERENCES places(id);

-- Sample rows: Surat plus the 7 districts. Load talukas and villages with load_places.py.
INSERT INTO districts (name_gu, name_en) VALUES
 ('સુરત','Surat'),('અમરેલી','Amreli'),('ભાવનગર','Bhavnagar'),('રાજકોટ','Rajkot'),('જૂનાગઢ','Junagadh'),
 ('જામનગર','Jamnagar'),('પોરબંદર','Porbandar'),('દેવભૂમિ દ્વારકા','Devbhoomi Dwarka');
