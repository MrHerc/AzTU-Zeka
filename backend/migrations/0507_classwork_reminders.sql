-- Task 50 (classroom, CW-30 and CW-32): what the reminder job and the teacher's daily digest read.
-- An assignment keeps when its due time was last set (its publication, or an edit that moved it): a reminder tier that
-- falls before that moment is not sent (the students were just told of the new time). The job finds the assignments
-- whose due time, an extension's or a revision's lies within its window by these indexes; the digest finds the work
-- handed in and not graded yet by the last one, without reading every submission.
ALTER TABLE assignments ADD COLUMN due_set_at TEXT;
CREATE INDEX IF NOT EXISTS idx_assignment_extensions_due ON assignment_extensions(due_at);
CREATE INDEX IF NOT EXISTS idx_submissions_revision_due ON submissions(revision_due) WHERE revision_due IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_submissions_ungraded ON submissions(assignment_id)
  WHERE submitted_at IS NOT NULL AND score IS NULL AND revision_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_classwork_reminders_due ON classwork_reminders(due_at);
