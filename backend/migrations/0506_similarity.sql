-- Task 50 (classroom, CW-43): the similarity hint, a teacher's only (decision 20).
-- Each submission's current version is queued for the job classwork.similarity when it is handed in: the job extracts its
-- text (the typed text and its files', in a limited child process, SA-18) and keeps only what the comparison needs: the
-- text's terms without the assignment's own, their length, the files' SHA-256s. The text itself is not copied again. A
-- flag is a pair of submissions of different students of the same assignment, or of it and the assignment it was copied
-- from, whose files are the same bytes ('file') or whose texts share at least 85% of their terms ('text'). A new version
-- drops its submission's row and flags; flags are deleted 365 days after the due time (retention.purge).
CREATE TABLE IF NOT EXISTS submission_texts(version_id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL, assignment_id INTEGER NOT NULL,
  student_id INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'queued', chars INTEGER, terms TEXT, files TEXT, queued_at TEXT NOT NULL,
  done_at TEXT);
CREATE INDEX IF NOT EXISTS idx_submission_texts_queued ON submission_texts(queued_at) WHERE state = 'queued';
CREATE INDEX IF NOT EXISTS idx_submission_texts_assignment ON submission_texts(assignment_id, state);
CREATE INDEX IF NOT EXISTS idx_submission_texts_submission ON submission_texts(submission_id);
CREATE INDEX IF NOT EXISTS idx_submission_texts_student ON submission_texts(student_id);
CREATE TABLE IF NOT EXISTS submission_flags(id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL, submission_id INTEGER NOT NULL,
  other_submission_id INTEGER NOT NULL, kind TEXT NOT NULL, score REAL NOT NULL, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS idx_submission_flags ON submission_flags(submission_id, other_submission_id, kind);
CREATE INDEX IF NOT EXISTS idx_submission_flags_other ON submission_flags(other_submission_id);
CREATE INDEX IF NOT EXISTS idx_submission_flags_assignment ON submission_flags(assignment_id);
INSERT OR IGNORE INTO submission_texts(version_id, submission_id, assignment_id, student_id, queued_at)
  SELECT v.id, s.id, s.assignment_id, s.student_id, v.submitted_at FROM submissions s
  JOIN submission_versions v ON v.submission_id = s.id AND v.version_no = s.version_no;
