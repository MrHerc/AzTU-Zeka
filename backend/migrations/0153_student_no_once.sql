-- The races audit (2026-12-22): one student number belongs to one account. The directory screen checks it under the write
-- lock; an import checks it before the lock, so a student added by hand meanwhile could get the same number twice.
-- Triggers, not a UNIQUE index: a database that already holds a number twice must still migrate, and its rows stay editable.
CREATE TRIGGER IF NOT EXISTS users_student_no_insert BEFORE INSERT ON users
WHEN NEW.student_no IS NOT NULL AND EXISTS (SELECT 1 FROM users WHERE student_no = NEW.student_no)
BEGIN SELECT RAISE(ABORT, 'users.student_no is taken'); END;
CREATE TRIGGER IF NOT EXISTS users_student_no_update BEFORE UPDATE OF student_no ON users
WHEN NEW.student_no IS NOT NULL AND NEW.student_no IS NOT OLD.student_no
  AND EXISTS (SELECT 1 FROM users WHERE student_no = NEW.student_no AND id <> NEW.id)
BEGIN SELECT RAISE(ABORT, 'users.student_no is taken'); END;
