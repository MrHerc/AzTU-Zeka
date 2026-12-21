-- Task 50 (classroom, CW-40, CW-42, CW-44): rubrics, the copies' and the scheduled publication's indexes.
-- An assignment may carry a rubric: criteria, each with levels of points, whose highest levels add up to the assignment's
-- maximum (decision 19); it no longer changes once a score is given. A submission graded by it keeps the level chosen for
-- each criterion, and a score that differs from their sum keeps the teacher's reason; a return for revision keeps both in
-- its revision row. The publication job finds the assignments whose scheduled time has come by the first index; a
-- teacher's earlier assignments to copy are found by their author.
ALTER TABLE assignments ADD COLUMN rubric TEXT;
ALTER TABLE submissions ADD COLUMN rubric_marks TEXT;
ALTER TABLE submissions ADD COLUMN score_reason TEXT;
ALTER TABLE submission_revisions ADD COLUMN rubric_marks TEXT;
ALTER TABLE submission_revisions ADD COLUMN score_reason TEXT;
CREATE INDEX IF NOT EXISTS idx_assignments_publish_at ON assignments(publish_at) WHERE published_at IS NULL AND publish_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_assignments_author ON assignments(created_by);
CREATE INDEX IF NOT EXISTS idx_assignments_copied_from ON assignments(copied_from) WHERE copied_from IS NOT NULL;
