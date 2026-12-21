-- Task 52 (messaging, B3: OH-01 to OH-05): office hours grow out of Task 34's weekly ranges.
-- A range may be held on one date only (day; NULL: every week on its weekday) and seat up to ten students in each slot
-- (capacity); it keeps when it ended (ended_at), so the dean's office's statistics count the slots of the last 30 days.
-- A teacher may close a day with a reason (office_closures): its bookings are cancelled and the reason is shown to each
-- student on the office-hours page only. A cancelled booking keeps its reason (cancel_reason: a teacher's is required).
-- A slot now takes several students, so the database no longer refuses a second booking of a slot; it refuses a student
-- booking the same slot twice, and the capacity is checked under the write lock.
ALTER TABLE office_hours ADD COLUMN capacity INTEGER NOT NULL DEFAULT 1;
ALTER TABLE office_hours ADD COLUMN day TEXT;
ALTER TABLE office_hours ADD COLUMN ended_at TEXT;
CREATE TABLE IF NOT EXISTS office_closures(teacher_id INTEGER NOT NULL, day TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY(teacher_id, day));
CREATE INDEX IF NOT EXISTS idx_office_closures_day ON office_closures(day);
ALTER TABLE office_bookings ADD COLUMN cancel_reason TEXT;
DROP INDEX IF EXISTS idx_office_bookings_slot;
CREATE UNIQUE INDEX IF NOT EXISTS idx_office_bookings_seat ON office_bookings(teacher_id, day, start, student_id) WHERE status='booked';
