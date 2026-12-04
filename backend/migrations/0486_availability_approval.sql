-- Task 48, the owner's decision of 2026-12-04: the dean's office approves a teacher's availability grid for its faculty
-- (the department head only sees it). approved_at/approved_by: the grid in force was approved; a change clears them.
-- return_note: why the dean's office sent the grid back (cleared when the teacher sends it again).
ALTER TABLE tt_availability_status ADD COLUMN approved_at TEXT;
ALTER TABLE tt_availability_status ADD COLUMN approved_by INTEGER;
ALTER TABLE tt_availability_status ADD COLUMN return_note TEXT;
