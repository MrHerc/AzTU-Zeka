-- Task 50 (classroom, CW-08): what a student hands in, version by version, the teacher's files of an assignment and the
-- private comment thread of a student's work. A version and its files are only added (SA-20): a mistaken UPDATE or
-- DELETE fails, and a version's receipt (the SHA-256 of what was handed in and when, given to the student) shows a
-- change made around the triggers. A submission of before this change becomes its version 1, without a receipt, and
-- its file is marked as a submission's file, so the old file routes stop serving it (SA-01).
CREATE TABLE IF NOT EXISTS submission_versions(id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL, version_no INTEGER NOT NULL,
  text TEXT, submitted_at TEXT NOT NULL, late INTEGER NOT NULL DEFAULT 0, receipt TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS idx_submission_versions ON submission_versions(submission_id, version_no);
CREATE TABLE IF NOT EXISTS submission_files(version_id INTEGER NOT NULL, file_id INTEGER NOT NULL, position INTEGER NOT NULL,
  PRIMARY KEY(version_id, file_id));
CREATE INDEX IF NOT EXISTS idx_submission_files_file ON submission_files(file_id);
CREATE TABLE IF NOT EXISTS assignment_files(assignment_id INTEGER NOT NULL, file_id INTEGER NOT NULL, position INTEGER NOT NULL,
  PRIMARY KEY(assignment_id, file_id));
CREATE INDEX IF NOT EXISTS idx_assignment_files_file ON assignment_files(file_id);
CREATE TABLE IF NOT EXISTS work_comments(id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, student_id INTEGER NOT NULL,
  author_id INTEGER NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_work_comments_thread ON work_comments(assignment_id, student_id, id);
CREATE INDEX IF NOT EXISTS idx_work_comments_student ON work_comments(student_id);
CREATE INDEX IF NOT EXISTS idx_work_comments_author ON work_comments(author_id);

INSERT INTO submission_versions(submission_id, version_no, text, submitted_at, late)
  SELECT id, 1, text, submitted_at, late FROM submissions WHERE submitted_at IS NOT NULL;
INSERT INTO submission_files(version_id, file_id, position)
  SELECT v.id, s.file_id, 0 FROM submissions s JOIN submission_versions v ON v.submission_id = s.id AND v.version_no = 1
  WHERE s.file_id IS NOT NULL;
UPDATE files SET purpose = 'submission' WHERE id IN (SELECT file_id FROM submissions WHERE file_id IS NOT NULL);
ALTER TABLE submissions DROP COLUMN text;
ALTER TABLE submissions DROP COLUMN file_id;

CREATE TRIGGER IF NOT EXISTS submission_versions_no_update BEFORE UPDATE ON submission_versions
BEGIN SELECT RAISE(ABORT, 'submission_versions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS submission_versions_no_delete BEFORE DELETE ON submission_versions
BEGIN SELECT RAISE(ABORT, 'submission_versions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS submission_files_no_update BEFORE UPDATE ON submission_files
BEGIN SELECT RAISE(ABORT, 'submission_files is append-only'); END;
CREATE TRIGGER IF NOT EXISTS submission_files_no_delete BEFORE DELETE ON submission_files
BEGIN SELECT RAISE(ABORT, 'submission_files is append-only'); END;
