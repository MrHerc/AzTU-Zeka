-- The syllabus program, review of 2026-12 (SEC-SYL-1, SA-4): a published version keeps the decision that published it.
-- The public check shows the day of publication and the printed page names who published it, so its time, its person
-- and its note are never changed afterwards by an ordinary SQL session (as 0251's guards). A publication itself writes
-- them while the row is still ``approved``.
CREATE TRIGGER IF NOT EXISTS syllabus_versions_decision BEFORE UPDATE OF decided_at, decided_by, note ON syllabus_versions
WHEN OLD.status = 'published'
BEGIN SELECT RAISE(ABORT, 'a published syllabus version keeps its decision'); END;
