-- Hello Bus: sample data. Operators, buses and fares are examples; replace with real partners.
INSERT INTO cities (slug, name_gu, name_en) VALUES
 ('surat','સુરત','Surat'),('amreli','અમરેલી','Amreli'),('bhavnagar','ભાવનગર','Bhavnagar'),
 ('rajkot','રાજકોટ','Rajkot'),('junagadh','જૂનાગઢ','Junagadh'),('jamnagar','જામનગર','Jamnagar'),
 ('porbandar','પોરબંદર','Porbandar'),('dwarka','દેવભૂમિ દ્વારકા','Devbhoomi Dwarka');

-- Routes in both directions: (slug, duration in minutes)
WITH r(slug, dur) AS (VALUES ('amreli',540),('bhavnagar',450),('rajkot',510),('junagadh',630),
                             ('jamnagar',600),('porbandar',720),('dwarka',750))
INSERT INTO routes (from_city_id, to_city_id, duration_min)
SELECT s.id, c.id, r.dur FROM r JOIN cities c ON c.slug = r.slug, cities s WHERE s.slug = 'surat'
UNION ALL
SELECT c.id, s.id, r.dur FROM r JOIN cities c ON c.slug = r.slug, cities s WHERE s.slug = 'surat';

INSERT INTO boarding_points (city_id, name_gu, name_en)
SELECT id, p.gu, p.en FROM cities,
 (VALUES ('કામરેજ ચોકડી','Kamrej Chokdi'),('વરાછા મીની બજાર','Varachha Mini Bazar'),
         ('અડાજણ પાટિયા','Adajan Patiya'),('સારથાણા જકાતનાકા','Sarthana Jakatnaka'),
         ('સુરત રેલવે સ્ટેશન','Surat Railway Station')) AS p(gu,en)
WHERE slug = 'surat';
INSERT INTO boarding_points (city_id, name_gu, name_en)
SELECT id, name_gu || ' બસ સ્ટેન્ડ', name_en || ' Bus Stand' FROM cities WHERE slug <> 'surat'
UNION ALL
SELECT id, name_gu || ' હાઇવે ચોકડી', name_en || ' Highway Chokdi' FROM cities WHERE slug <> 'surat';

-- Demo operator keys are demo-operator-1, -2, -3. Create real operators from the admin page and delete these.
INSERT INTO operators (name_gu, name_en, api_key_hash) VALUES
 ('શ્રી રામ ટ્રાવેલ્સ','Shri Ram Travels',encode(digest('demo-operator-1','sha256'),'hex')),
 ('સૌરાષ્ટ્ર એક્સપ્રેસ','Saurashtra Express',encode(digest('demo-operator-2','sha256'),'hex')),
 ('ગોપાલ ટૂર્સ','Gopal Tours',encode(digest('demo-operator-3','sha256'),'hex'));
INSERT INTO buses (operator_id, reg_no, bus_type, layout) VALUES
 (1,'GJ05-DEMO-0001','ac_sleeper','sleeper'),
 (2,'GJ05-DEMO-0002','nonac_sleeper','sleeper'),
 (3,'GJ05-DEMO-0003','ac_seater','seater');

-- Trips for the next 30 days: every route, one departure per bus per day.
-- Buses leave 5 minutes apart, and each route starts 15 minutes after the previous one,
-- so no bus is on two routes at the same time.
INSERT INTO trips (route_id, bus_id, departs_at, arrives_at, base_fare)
SELECT r.id, b.id, dep.ts, dep.ts + make_interval(mins => r.duration_min),
       (r.duration_min / 60 * 60) + CASE b.bus_type WHEN 'ac_sleeper' THEN 250 WHEN 'nonac_sleeper' THEN 100 ELSE 0 END
FROM (SELECT x.*, row_number() OVER (ORDER BY x.id) AS rn FROM routes x) r
CROSS JOIN buses b
CROSS JOIN generate_series(current_date, current_date + 29, interval '1 day') d
CROSS JOIN LATERAL (SELECT ((d::date + time '17:00') AT TIME ZONE 'Asia/Kolkata')
                           + make_interval(mins => ((r.rn - 1) * 15 + (b.id - 1) * 5)::int) AS ts) dep;

-- Seats: sleeper 9 rows x A,B,C (27); seater 10 rows x A,B,C,D (40).
INSERT INTO trip_seats (trip_id, seat_no, price)
SELECT t.id, row_no || col, t.base_fare
FROM trips t
JOIN buses b ON b.id = t.bus_id
CROSS JOIN generate_series(1, 10) row_no
CROSS JOIN unnest(ARRAY['A','B','C','D']) col
WHERE (b.layout = 'sleeper' AND row_no <= 9 AND col <> 'D')
   OR (b.layout = 'seater');

-- Each main city is also a place, so it can be picked in the place search.
INSERT INTO talukas (district_id, name_gu, name_en)
SELECT dd.id, c.name_gu, c.name_en FROM cities c JOIN districts dd ON dd.name_en = c.name_en;
INSERT INTO places (taluka_id, kind, name_gu, name_en, city_id)
SELECT t.id, 'city', c.name_gu, c.name_en, c.id FROM cities c JOIN talukas t ON t.name_en = c.name_en;
UPDATE places SET aliases = ARRAY['Dwarka','દ્વારકા'] WHERE name_en = 'Devbhoomi Dwarka';
UPDATE places SET aliases = ARRAY['જુનાગઢ'] WHERE name_en = 'Junagadh';

-- Every sample trip stops at its start and end city. Operators add the villages in between.
INSERT INTO trip_stops (trip_id, place_id, stop_order, offset_min)
SELECT t.id, pf.id, 1, 0 FROM trips t JOIN routes r ON r.id = t.route_id JOIN places pf ON pf.city_id = r.from_city_id
UNION ALL
SELECT t.id, pt.id, 2, r.duration_min FROM trips t JOIN routes r ON r.id = t.route_id JOIN places pt ON pt.city_id = r.to_city_id;
INSERT INTO stop_fares (trip_id, from_place_id, to_place_id, fare)
SELECT t.id, pf.id, pt.id, t.base_fare FROM trips t JOIN routes r ON r.id = t.route_id
JOIN places pf ON pf.city_id = r.from_city_id JOIN places pt ON pt.city_id = r.to_city_id;
