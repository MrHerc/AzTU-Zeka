-- Task 53, batch C (C-21): a department head's review note is a record like a syllabus note (C1): its text, section,
-- version and author never change; who resolved it and when are written once. A note goes only with a document that was
-- never submitted (a note is written on a submitted version, so in practice never), as the person's erasure does.
CREATE TRIGGER IF NOT EXISTS content_notes_fixed BEFORE UPDATE OF id, doc_id, version_id, section, text, author_id, created_at ON content_notes
BEGIN SELECT RAISE(ABORT, 'a content note is never changed'); END;
CREATE TRIGGER IF NOT EXISTS content_notes_once BEFORE UPDATE OF resolved_by, resolved_at ON content_notes
WHEN (OLD.resolved_by IS NOT NULL AND NEW.resolved_by IS NOT OLD.resolved_by) OR (OLD.resolved_at IS NOT NULL AND NEW.resolved_at IS NOT OLD.resolved_at)
BEGIN SELECT RAISE(ABORT, 'a content note is resolved once'); END;
