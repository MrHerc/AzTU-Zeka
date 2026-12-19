-- Task 49 (I-15; V5, N1): a term's grading and attendance rules are frozen when the term's first score is published, a
-- course's effective scheme when its own first score is; a final grade is always computed from them, so a later change of
-- the university's settings never moves a term that has scores. A change of the grading or attendance settings is a
-- proposal another academic office approves; it takes effect from a term without published scores. A term the academic
-- office has closed takes no more scores, attendance or lessons.
CREATE TABLE IF NOT EXISTS grading_snapshots(
    term_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,        -- 0: the term's university rules; else the course's whole effective scheme
    scheme TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    taken_by INTEGER,
    PRIMARY KEY(term_id, course_id)
);
CREATE TRIGGER IF NOT EXISTS grading_snapshots_no_delete BEFORE DELETE ON grading_snapshots
BEGIN SELECT RAISE(ABORT, 'grading_snapshots are kept'); END;
-- a term's own rules never change once taken; a course's changes only by a syllabus published again over scores
-- (journal.rescheme, its old and new value in the grade ledger), never in a closed term
CREATE TRIGGER IF NOT EXISTS grading_snapshots_frozen BEFORE UPDATE ON grading_snapshots
WHEN old.course_id = 0 OR new.term_id IS NOT old.term_id OR new.course_id IS NOT old.course_id
  OR EXISTS (SELECT 1 FROM academic_terms WHERE id = old.term_id AND closed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'a term''s grading snapshot does not change'); END;

CREATE TABLE IF NOT EXISTS scheme_proposals(
    id INTEGER PRIMARY KEY,
    section TEXT NOT NULL,
    value TEXT NOT NULL,
    effective_term_id INTEGER,
    status TEXT NOT NULL,              -- pending | approved | rejected
    proposed_by INTEGER NOT NULL,
    proposed_at TEXT NOT NULL,
    decided_by INTEGER,
    decided_at TEXT,
    note TEXT
);
CREATE INDEX IF NOT EXISTS idx_scheme_proposals_status ON scheme_proposals(status, id);
CREATE TRIGGER IF NOT EXISTS scheme_proposals_no_delete BEFORE DELETE ON scheme_proposals
BEGIN SELECT RAISE(ABORT, 'scheme_proposals are kept'); END;
CREATE TRIGGER IF NOT EXISTS scheme_proposals_decided BEFORE UPDATE ON scheme_proposals
WHEN old.status <> 'pending' OR new.section IS NOT old.section OR new.value IS NOT old.value
  OR new.effective_term_id IS NOT old.effective_term_id OR new.proposed_by IS NOT old.proposed_by OR new.proposed_at IS NOT old.proposed_at
BEGIN SELECT RAISE(ABORT, 'a decided proposal does not change'); END;

ALTER TABLE academic_terms ADD COLUMN closed_at TEXT;
ALTER TABLE academic_terms ADD COLUMN closed_by INTEGER;
CREATE TRIGGER IF NOT EXISTS academic_terms_closed BEFORE UPDATE ON academic_terms
WHEN old.closed_at IS NOT NULL AND (new.closed_at IS NOT old.closed_at OR new.closed_by IS NOT old.closed_by
     OR new.teaching_start IS NOT old.teaching_start OR new.teaching_end IS NOT old.teaching_end
     OR new.exam_start IS NOT old.exam_start OR new.exam_end IS NOT old.exam_end)
BEGIN SELECT RAISE(ABORT, 'a closed term does not change'); END;
