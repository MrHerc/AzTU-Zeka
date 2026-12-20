-- Task 50 (classroom, CW-08): who an assignment is for, its extensions and its reminders.
-- An assignment without target rows is for every student of the course; with them, for the students of those groups (and
-- subgroup, when one is named). An extension gives one student or one group a later due time; a student's own one wins
-- over the group's. A reminder is kept per student and tier, with the due time it was planned for (a new due time plans
-- the tiers again); rows are deleted 60 days after the due time.
CREATE TABLE IF NOT EXISTS assignment_targets(assignment_id INTEGER NOT NULL, group_id INTEGER NOT NULL, subgroup INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS idx_assignment_targets ON assignment_targets(assignment_id, group_id, COALESCE(subgroup, 0));
CREATE INDEX IF NOT EXISTS idx_assignment_targets_group ON assignment_targets(group_id);
CREATE TABLE IF NOT EXISTS assignment_extensions(id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, student_id INTEGER,
  group_id INTEGER, due_at TEXT NOT NULL, granted_by INTEGER NOT NULL, granted_at TEXT NOT NULL,
  CHECK ((student_id IS NULL) <> (group_id IS NULL)));
CREATE UNIQUE INDEX IF NOT EXISTS idx_assignment_extensions ON assignment_extensions(assignment_id, COALESCE(student_id, 0), COALESCE(group_id, 0));
CREATE INDEX IF NOT EXISTS idx_assignment_extensions_student ON assignment_extensions(student_id);
CREATE TABLE IF NOT EXISTS classwork_reminders(assignment_id INTEGER NOT NULL, student_id INTEGER NOT NULL, tier TEXT NOT NULL,
  due_at TEXT NOT NULL, sent_at TEXT, PRIMARY KEY(assignment_id, student_id, tier));
CREATE INDEX IF NOT EXISTS idx_classwork_reminders_student ON classwork_reminders(student_id);
