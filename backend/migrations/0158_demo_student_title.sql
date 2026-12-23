-- The demo students' title no longer names a year of study (it was wrong from the next September on). Only the demo's.
UPDATE users SET title = 'Kompüter mühəndisliyi' WHERE title = 'Kompüter mühəndisliyi · 2-ci kurs' AND EXISTS (SELECT 1 FROM settings WHERE key = 'demo_logins');
