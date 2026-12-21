-- Task 50 (classroom, CW-08): the classwork model.
-- A file uploaded for classwork carries its purpose ('submission': a student's work) and how it was checked ('basic':
-- the standard-library checks, never "clean"); the old file routes refuse such a file (SA-01). An assignment gets its
-- syllabus week and topic, a publication time (a draft or a scheduled one has none yet: its students do not see it),
-- the assignment it was copied from and its last edit. A submission row is the student's current state of the work:
-- submitted_at is empty for a score given without a submission, version_no counts the versions handed in, returned_at
-- is when the teacher gave the score and the feedback back (until then the student does not see them) and revision_*
-- is a return for revision. A submission graded before this change was seen by its student at once: it counts as
-- returned then. The text and the file move to the versions in 0501.
ALTER TABLE files ADD COLUMN purpose TEXT;
ALTER TABLE files ADD COLUMN scan TEXT;
CREATE INDEX IF NOT EXISTS idx_files_purpose ON files(purpose, created_at);
CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);          -- a stored blob is deleted only when no row names it (SA-17)

ALTER TABLE assignments ADD COLUMN week INTEGER;
ALTER TABLE assignments ADD COLUMN topic TEXT;
ALTER TABLE assignments ADD COLUMN publish_at TEXT;
ALTER TABLE assignments ADD COLUMN published_at TEXT;
ALTER TABLE assignments ADD COLUMN copied_from INTEGER;
ALTER TABLE assignments ADD COLUMN edited_at TEXT;
UPDATE assignments SET published_at = created_at;
CREATE INDEX IF NOT EXISTS idx_assignments_due ON assignments(due_at);

CREATE TABLE submissions_0500(id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
  text TEXT, file_id INTEGER, submitted_at TEXT, late INTEGER NOT NULL DEFAULT 0, version_no INTEGER NOT NULL DEFAULT 0,
  score REAL, feedback TEXT, graded_by INTEGER, graded_at TEXT, returned_at TEXT, returned_by INTEGER,
  revision_at TEXT, revision_note TEXT, revision_due TEXT);
INSERT INTO submissions_0500(id, assignment_id, student_id, text, file_id, submitted_at, late, version_no, score, feedback,
  graded_by, graded_at, returned_at, returned_by)
  SELECT id, assignment_id, student_id, text, file_id, submitted_at, late, 1, score, feedback, graded_by, graded_at,
    CASE WHEN score IS NOT NULL THEN graded_at END, CASE WHEN score IS NOT NULL THEN graded_by END FROM submissions;
DROP TABLE submissions;
ALTER TABLE submissions_0500 RENAME TO submissions;
CREATE UNIQUE INDEX IF NOT EXISTS idx_submissions_student ON submissions(assignment_id, student_id);
CREATE INDEX IF NOT EXISTS idx_submissions_of_student ON submissions(student_id);
