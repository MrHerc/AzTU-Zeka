-- Task 50 (classroom, CW-21, CW-24): a class's announcements, a submission's revisions and the notification fan-out.
-- A class post is a teacher's announcement to a course's students (target rows: groups, and a subgroup when one is
-- named; none: every student of the course), with the teacher's files; students only read it. A revision row keeps the
-- graded state of a work at the moment the teacher sent it back for another version (the score, the feedback, whether
-- it was returned) with the teacher's note and new due time: the submission row is cleared for the next version, this
-- row is only added (SA-20). A fan-out row is a notification to more than a hundred people that a request only
-- intends (SA-40): the job comms.fanout sends it part by part and deletes it when done.
CREATE TABLE IF NOT EXISTS class_posts(id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL, author_id INTEGER NOT NULL,
  body TEXT NOT NULL, created_at TEXT NOT NULL, edited_at TEXT);
CREATE INDEX IF NOT EXISTS idx_class_posts_course ON class_posts(course_id, id);
CREATE INDEX IF NOT EXISTS idx_class_posts_author ON class_posts(author_id);
CREATE TABLE IF NOT EXISTS class_post_targets(post_id INTEGER NOT NULL, group_id INTEGER NOT NULL, subgroup INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS idx_class_post_targets ON class_post_targets(post_id, group_id, COALESCE(subgroup, 0));
CREATE INDEX IF NOT EXISTS idx_class_post_targets_group ON class_post_targets(group_id);
CREATE TABLE IF NOT EXISTS class_post_files(post_id INTEGER NOT NULL, file_id INTEGER NOT NULL, position INTEGER NOT NULL,
  PRIMARY KEY(post_id, file_id));
CREATE INDEX IF NOT EXISTS idx_class_post_files_file ON class_post_files(file_id);

CREATE TABLE IF NOT EXISTS submission_revisions(id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL, version_no INTEGER NOT NULL,
  score REAL, feedback TEXT, graded_by INTEGER, graded_at TEXT, returned_at TEXT, note TEXT NOT NULL, due_at TEXT,
  revised_by INTEGER NOT NULL, revised_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_submission_revisions ON submission_revisions(submission_id, id);
CREATE INDEX IF NOT EXISTS idx_submission_revisions_by ON submission_revisions(revised_by);
CREATE TRIGGER IF NOT EXISTS submission_revisions_no_update BEFORE UPDATE ON submission_revisions
BEGIN SELECT RAISE(ABORT, 'submission_revisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS submission_revisions_no_delete BEFORE DELETE ON submission_revisions
BEGIN SELECT RAISE(ABORT, 'submission_revisions is append-only'); END;

CREATE TABLE IF NOT EXISTS notify_fanout(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
  link TEXT NOT NULL, recipients TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0, email INTEGER NOT NULL DEFAULT 1,
  push INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
