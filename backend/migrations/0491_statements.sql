-- Task 49 (I-11, I-12, I-14; SA-09, SA-10, SA-14, SA-16, SA-17, SA-19): the grade statement of a course's group and attempt,
-- its frozen rows, the locks it puts on the journal, the registry of the academic office's orders and the corrections
-- of a closed statement.
--
-- A statement (vedomost) is one course x one group (0: the students with no group, SA-14) x one attempt. The teacher
-- submits it, the faculty's dean's office closes it (a QR document) or returns it. Closing freezes each student's row
-- and locks every score component, the final grade and the attendance of the course for that student: from then on the
-- database itself refuses a write to a locked cell, whoever sends it (the service, an import, a direct UPDATE). A later
-- sheet (attempt 2, a retake or a student enrolled after the close) names its students and reopens only their exam cell
-- and final grade; a correction of a closed cell needs the dean's office and the academic office and an order the
-- academic office's registry holds. The locks are lifted only while one of the two exists (the trigger below).
CREATE TABLE IF NOT EXISTS grade_statements(
    id INTEGER PRIMARY KEY,
    course_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    attempt_no INTEGER NOT NULL,
    term_id INTEGER,
    status TEXT NOT NULL,
    exam_component TEXT,
    absent TEXT,
    created_by INTEGER,
    created_at TEXT NOT NULL,
    submitted_by INTEGER,
    submitted_at TEXT,
    returned_by INTEGER,
    returned_at TEXT,
    returned_note TEXT,
    closed_by INTEGER,
    closed_at TEXT,
    document_id INTEGER,
    UNIQUE(course_id, group_id, attempt_no)
);
CREATE INDEX IF NOT EXISTS idx_grade_statements_term ON grade_statements(term_id, status);
CREATE INDEX IF NOT EXISTS idx_grade_statements_group ON grade_statements(group_id, status);
CREATE TRIGGER IF NOT EXISTS grade_statements_no_delete BEFORE DELETE ON grade_statements
BEGIN SELECT RAISE(ABORT, 'grade_statements are kept'); END;
-- a closed statement stays closed; only its document moves on when a correction supersedes it
CREATE TRIGGER IF NOT EXISTS grade_statements_closed BEFORE UPDATE ON grade_statements
WHEN old.status = 'closed' AND (new.status IS NOT old.status OR new.closed_by IS NOT old.closed_by OR new.closed_at IS NOT old.closed_at
     OR new.absent IS NOT old.absent OR new.submitted_at IS NOT old.submitted_at OR new.submitted_by IS NOT old.submitted_by)
BEGIN SELECT RAISE(ABORT, 'a closed statement does not change'); END;
CREATE TRIGGER IF NOT EXISTS grade_statements_key BEFORE UPDATE OF course_id, group_id, attempt_no, exam_component, term_id ON grade_statements
WHEN new.course_id IS NOT old.course_id OR new.group_id IS NOT old.group_id OR new.attempt_no IS NOT old.attempt_no
     OR new.exam_component IS NOT old.exam_component OR new.term_id IS NOT old.term_id
BEGIN SELECT RAISE(ABORT, 'a statement keeps its course, group and attempt'); END;

-- the students of a later sheet (attempt > 1), named by the dean's office; never removed
CREATE TABLE IF NOT EXISTS grade_statement_students(
    statement_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY(statement_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_grade_statement_students_user ON grade_statement_students(user_id);
CREATE TRIGGER IF NOT EXISTS grade_statement_students_no_update BEFORE UPDATE ON grade_statement_students
BEGIN SELECT RAISE(ABORT, 'grade_statement_students are kept'); END;
CREATE TRIGGER IF NOT EXISTS grade_statement_students_no_delete BEFORE DELETE ON grade_statement_students
BEGIN SELECT RAISE(ABORT, 'grade_statement_students are kept'); END;

-- each student's row as the statement closed it; a correction adds the next revision, nothing is rewritten
CREATE TABLE IF NOT EXISTS grade_statement_rows(
    statement_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    rev INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    cells TEXT NOT NULL,
    attendance REAL,
    semester REAL,
    exam REAL,
    total REAL,
    letter TEXT,
    passed INTEGER,
    result TEXT NOT NULL,
    ref TEXT,
    at TEXT NOT NULL,
    PRIMARY KEY(statement_id, user_id, rev)
);
CREATE INDEX IF NOT EXISTS idx_grade_statement_rows_user ON grade_statement_rows(user_id);
CREATE TRIGGER IF NOT EXISTS grade_statement_rows_no_update BEFORE UPDATE ON grade_statement_rows
BEGIN SELECT RAISE(ABORT, 'grade_statement_rows are append-only'); END;
CREATE TRIGGER IF NOT EXISTS grade_statement_rows_no_delete BEFORE DELETE ON grade_statement_rows
BEGIN SELECT RAISE(ABORT, 'grade_statement_rows are append-only'); END;

-- the academic office's registry of orders (SA-16, SA-17): an order is entered once with its scanned file; it is never
-- removed, and once a correction names it, never changed
CREATE TABLE IF NOT EXISTS academic_orders(
    id INTEGER PRIMARY KEY,
    order_no TEXT NOT NULL,
    order_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    file_id INTEGER NOT NULL,
    file_sha256 TEXT NOT NULL,
    entered_by INTEGER NOT NULL,
    entered_at TEXT NOT NULL,
    UNIQUE(order_no, order_date)
);
CREATE INDEX IF NOT EXISTS idx_academic_orders_date ON academic_orders(order_date, id);
CREATE TRIGGER IF NOT EXISTS academic_orders_no_delete BEFORE DELETE ON academic_orders
BEGIN SELECT RAISE(ABORT, 'academic_orders are kept'); END;

-- a correction of a closed statement: requested by the course's teacher or its department head, approved by the
-- faculty's dean's office (office_ok), applied by the academic office; three different people (journal/corrections.py)
CREATE TABLE IF NOT EXISTS grade_corrections(
    id INTEGER PRIMARY KEY,
    statement_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    component TEXT NOT NULL,
    old REAL,
    new REAL,
    reason TEXT NOT NULL,
    order_id INTEGER NOT NULL,
    appeal_id INTEGER,
    status TEXT NOT NULL,
    requested_by INTEGER NOT NULL,
    requested_at TEXT NOT NULL,
    office_by INTEGER,
    office_at TEXT,
    applied_by INTEGER,
    applied_at TEXT,
    rejected_by INTEGER,
    rejected_at TEXT,
    note TEXT,
    expires_at TEXT NOT NULL,
    document_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_grade_corrections_status ON grade_corrections(status, expires_at);
CREATE INDEX IF NOT EXISTS idx_grade_corrections_statement ON grade_corrections(statement_id);
CREATE INDEX IF NOT EXISTS idx_grade_corrections_user ON grade_corrections(user_id, status);
CREATE INDEX IF NOT EXISTS idx_grade_corrections_order ON grade_corrections(order_id);
CREATE INDEX IF NOT EXISTS idx_grade_corrections_requester ON grade_corrections(requested_by, id);
CREATE TRIGGER IF NOT EXISTS academic_orders_used BEFORE UPDATE ON academic_orders
WHEN EXISTS (SELECT 1 FROM grade_corrections WHERE order_id = old.id)
BEGIN SELECT RAISE(ABORT, 'an order in use does not change'); END;
CREATE TRIGGER IF NOT EXISTS grade_corrections_no_delete BEFORE DELETE ON grade_corrections
BEGIN SELECT RAISE(ABORT, 'grade_corrections are kept'); END;
CREATE TRIGGER IF NOT EXISTS grade_corrections_flow BEFORE UPDATE ON grade_corrections
WHEN new.statement_id IS NOT old.statement_id OR new.user_id IS NOT old.user_id OR new.component IS NOT old.component
     OR new.old IS NOT old.old OR new.new IS NOT old.new OR new.reason IS NOT old.reason OR new.order_id IS NOT old.order_id
     OR new.appeal_id IS NOT old.appeal_id OR new.requested_by IS NOT old.requested_by OR new.requested_at IS NOT old.requested_at
     OR new.expires_at IS NOT old.expires_at
     OR old.status NOT IN ('requested', 'office_ok')
     OR (old.status = 'requested' AND new.status NOT IN ('requested', 'office_ok', 'rejected', 'cancelled', 'expired', 'stale'))
     OR (old.status = 'office_ok' AND new.status NOT IN ('office_ok', 'applied', 'rejected', 'cancelled', 'expired', 'stale'))
BEGIN SELECT RAISE(ABORT, 'a correction moves forward only'); END;

-- what a closed statement locks: each of its students' score components, 'final' and 'attendance' in the course
CREATE TABLE IF NOT EXISTS grade_locks(
    user_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    component TEXT NOT NULL,
    statement_id INTEGER NOT NULL,
    locked_at TEXT NOT NULL,
    PRIMARY KEY(user_id, course_id, component)
);
CREATE INDEX IF NOT EXISTS idx_grade_locks_course ON grade_locks(course_id, user_id);
CREATE INDEX IF NOT EXISTS idx_grade_locks_statement ON grade_locks(statement_id);
CREATE TRIGGER IF NOT EXISTS grade_locks_no_update BEFORE UPDATE ON grade_locks
BEGIN SELECT RAISE(ABORT, 'grade_locks are not rewritten'); END;
-- SA-10: a lock is lifted only for a correction the dean's office has approved, or for the exam cell and the final of a
-- student on an open later sheet; any other DELETE fails
CREATE TRIGGER IF NOT EXISTS grade_locks_no_delete BEFORE DELETE ON grade_locks
WHEN NOT EXISTS (SELECT 1 FROM grade_corrections k JOIN grade_statements s ON s.id = k.statement_id
                 WHERE k.user_id = old.user_id AND k.status = 'office_ok' AND s.course_id = old.course_id
                   AND (k.component = old.component OR old.component = 'final'))
 AND NOT EXISTS (SELECT 1 FROM grade_statement_students m JOIN grade_statements s ON s.id = m.statement_id
                 WHERE m.user_id = old.user_id AND s.course_id = old.course_id AND s.status <> 'closed'
                   AND (old.component = s.exam_component OR old.component = 'final'))
BEGIN SELECT RAISE(ABORT, 'statement_closed: a lock is lifted only by an approved correction or a retake sheet'); END;

-- the locks hold in the database (V2, V3): every write of a locked cell fails, whoever sends it
CREATE TRIGGER IF NOT EXISTS grades_locked_insert BEFORE INSERT ON grades
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND course_id = new.course_id AND component = new.component)
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS grades_locked_update BEFORE UPDATE ON grades
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND course_id = old.course_id AND component = old.component)
  OR EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND course_id = new.course_id AND component = new.component)
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS grades_locked_delete BEFORE DELETE ON grades
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND course_id = old.course_id AND component = old.component)
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS final_grades_locked_insert BEFORE INSERT ON final_grades
WHEN new.course_id IS NOT NULL
 AND EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND course_id = new.course_id AND component = 'final')
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS final_grades_locked_update BEFORE UPDATE ON final_grades
WHEN (old.course_id IS NOT NULL
      AND EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND course_id = old.course_id AND component = 'final'))
  OR (new.course_id IS NOT NULL
      AND EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND course_id = new.course_id AND component = 'final'))
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS final_grades_locked_delete BEFORE DELETE ON final_grades
WHEN old.course_id IS NOT NULL
 AND EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND course_id = old.course_id AND component = 'final')
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
-- attendance: the lesson's course by its primary key, then the lock by its primary key (SA-32)
CREATE TRIGGER IF NOT EXISTS attendance_locked_insert BEFORE INSERT ON attendance
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND component = 'attendance'
             AND course_id = (SELECT course_id FROM lessons WHERE id = new.lesson_id))
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS attendance_locked_update BEFORE UPDATE ON attendance
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND component = 'attendance'
             AND course_id = (SELECT course_id FROM lessons WHERE id = old.lesson_id))
  OR EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.user_id AND component = 'attendance'
             AND course_id = (SELECT course_id FROM lessons WHERE id = new.lesson_id))
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS attendance_locked_delete BEFORE DELETE ON attendance
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.user_id AND component = 'attendance'
             AND course_id = (SELECT course_id FROM lessons WHERE id = old.lesson_id))
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS attendance_opening_locked_insert BEFORE INSERT ON attendance_opening
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.student_id AND course_id = new.course_id AND component = 'attendance')
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS attendance_opening_locked_update BEFORE UPDATE ON attendance_opening
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.student_id AND course_id = old.course_id AND component = 'attendance')
  OR EXISTS (SELECT 1 FROM grade_locks WHERE user_id = new.student_id AND course_id = new.course_id AND component = 'attendance')
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;
CREATE TRIGGER IF NOT EXISTS attendance_opening_locked_delete BEFORE DELETE ON attendance_opening
WHEN EXISTS (SELECT 1 FROM grade_locks WHERE user_id = old.student_id AND course_id = old.course_id AND component = 'attendance')
BEGIN SELECT RAISE(ABORT, 'statement_closed'); END;

-- SA-19: a document a correction replaced says so on /verify (the new one's register number and date only)
ALTER TABLE documents ADD COLUMN superseded_doc INTEGER;
ALTER TABLE documents ADD COLUMN superseded_at TEXT;
CREATE TRIGGER IF NOT EXISTS documents_superseded_once BEFORE UPDATE OF superseded_doc, superseded_at ON documents
WHEN old.superseded_doc IS NOT NULL AND (new.superseded_doc IS NOT old.superseded_doc OR new.superseded_at IS NOT old.superseded_at)
BEGIN SELECT RAISE(ABORT, 'a superseded document stays superseded'); END;
