-- The syllabus program, batch 2 (S4, S11, SA-4, SA-6, SA-9). A reviewer's comment on a section of a course's syllabus:
-- the department head, the dean's office and the academic office write them within their scope (C1: they comment, only
-- the head teacher edits); the head teacher resolves one, once. ``author_role`` is the role the session acted in.
CREATE TABLE IF NOT EXISTS syllabus_notes(id INTEGER PRIMARY KEY AUTOINCREMENT, course_id INTEGER NOT NULL, version_id INTEGER NOT NULL,
  section TEXT NOT NULL, item TEXT, author_id INTEGER NOT NULL, author_role TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL,
  resolved_by INTEGER, resolved_at TEXT);
CREATE INDEX IF NOT EXISTS idx_syllabus_notes_course ON syllabus_notes(course_id, resolved_at);
CREATE INDEX IF NOT EXISTS idx_syllabus_notes_author ON syllabus_notes(author_id);      -- the person's export (Task 40)
-- A published version's verification code (printed with its QR, /verify/syllabus/{code}) and the SHA-256 that seals what
-- was published: the course code, the version, its data and frozen tags, the protocol and the submit and approve steps.
-- A version published before this file gets a 12-character code here; its digest is written once by store.init().
ALTER TABLE syllabus_versions ADD COLUMN verify_code TEXT;
ALTER TABLE syllabus_versions ADD COLUMN digest TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_syllabus_verify ON syllabus_versions(verify_code) WHERE verify_code IS NOT NULL;
UPDATE syllabus_versions SET verify_code = upper(hex(randomblob(6))) WHERE status = 'published' AND verify_code IS NULL;
-- SA-4: a version is never changed after it is saved (0230 said so; now the database holds it): its text, course,
-- number, author, source and time stay; its tags are written once (at submission); its code and digest once (at
-- publication); a published version stays published; only a draft is ever deleted. A step of the chain is never changed
-- or deleted. Like exam_events (0301) this stops the application and an ordinary SQL session, not the database file's
-- holder: the digest, its copy in the audit row and the hourly backups expose that.
CREATE TRIGGER IF NOT EXISTS syllabus_versions_fixed BEFORE UPDATE OF id, course_id, version, data, author_id, created_at, source
ON syllabus_versions BEGIN SELECT RAISE(ABORT, 'a syllabus version is never changed'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_versions_tags_once BEFORE UPDATE OF tags ON syllabus_versions
WHEN OLD.tags IS NOT NULL AND NEW.tags IS NOT OLD.tags
BEGIN SELECT RAISE(ABORT, 'a submitted syllabus version keeps its tags'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_versions_sealed BEFORE UPDATE OF verify_code, digest ON syllabus_versions
WHEN (OLD.verify_code IS NOT NULL AND NEW.verify_code IS NOT OLD.verify_code) OR (OLD.digest IS NOT NULL AND NEW.digest IS NOT OLD.digest)
BEGIN SELECT RAISE(ABORT, 'a published syllabus version keeps its code and digest'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_versions_stay_published BEFORE UPDATE OF status ON syllabus_versions
WHEN OLD.status = 'published' AND NEW.status IS NOT 'published'
BEGIN SELECT RAISE(ABORT, 'a published syllabus version stays published'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_versions_no_delete BEFORE DELETE ON syllabus_versions WHEN OLD.status <> 'draft'
BEGIN SELECT RAISE(ABORT, 'only a draft syllabus version is deleted'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_steps_no_update BEFORE UPDATE ON syllabus_steps
BEGIN SELECT RAISE(ABORT, 'syllabus_steps is append-only'); END;
CREATE TRIGGER IF NOT EXISTS syllabus_steps_no_delete BEFORE DELETE ON syllabus_steps
BEGIN SELECT RAISE(ABORT, 'syllabus_steps is append-only'); END;
