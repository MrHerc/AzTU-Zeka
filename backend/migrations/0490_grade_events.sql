-- Task 49 (I-02, SA-08, SA-11): the grade ledger. Every write of a score, a final grade, an attendance mark or an opening
-- balance appends one row, written only by journal.service._events; ``mac`` is an HMAC-SHA256 (core/ledger.py, key outside
-- the database) over every column of the row, ``prev`` (the previous row's mac) included, so the rows form one chain
-- and a second row on the same ``prev`` (a fork) is refused. Scores are canonical text, never floats. No IP address is
-- kept here (SA-11): the chain is never erased, so personal network data stays in the audit log with its retention.
CREATE TABLE IF NOT EXISTS grade_events(
    seq INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    actor_id INTEGER,
    actor_role TEXT,
    session TEXT,
    request_id TEXT,
    course_id INTEGER,
    user_id INTEGER,
    component TEXT,
    lesson_id INTEGER,
    old TEXT,
    new TEXT,
    reason TEXT,
    ref TEXT,
    kid TEXT NOT NULL,
    prev TEXT NOT NULL UNIQUE,
    mac TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_grade_events_user ON grade_events(user_id, seq);
CREATE INDEX IF NOT EXISTS idx_grade_events_course ON grade_events(course_id, seq);
CREATE INDEX IF NOT EXISTS idx_grade_events_actor ON grade_events(actor_id, seq);
CREATE INDEX IF NOT EXISTS idx_grade_events_kind ON grade_events(kind, seq);
CREATE INDEX IF NOT EXISTS idx_grade_events_at ON grade_events(at);
CREATE TRIGGER IF NOT EXISTS grade_events_no_update BEFORE UPDATE ON grade_events
BEGIN SELECT RAISE(ABORT, 'grade_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS grade_events_no_delete BEFORE DELETE ON grade_events
BEGIN SELECT RAISE(ABORT, 'grade_events is append-only'); END;

-- the journal of changed published scores (Task 21) was an ordinary table (prod-readiness 2.2): append-only from now on
CREATE TRIGGER IF NOT EXISTS grade_changes_no_update BEFORE UPDATE ON grade_changes
BEGIN SELECT RAISE(ABORT, 'grade_changes is append-only'); END;
CREATE TRIGGER IF NOT EXISTS grade_changes_no_delete BEFORE DELETE ON grade_changes
BEGIN SELECT RAISE(ABORT, 'grade_changes is append-only'); END;

-- The chain's anchors (SA-06, SA-07): the daily root, and an extra root at the genesis and at each closing act. A row is
-- never removed; only the moments it was e-mailed (sent_at) and written to the outside folder (sink_at) are filled in,
-- once. One daily root per day.
CREATE TABLE IF NOT EXISTS integrity_roots(
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    seq INTEGER NOT NULL,
    mac TEXT NOT NULL,
    at TEXT NOT NULL,
    sent_at TEXT,
    sink_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_integrity_roots_daily ON integrity_roots(day) WHERE kind = 'daily';
CREATE INDEX IF NOT EXISTS idx_integrity_roots_unsent ON integrity_roots(sent_at, id);
CREATE TRIGGER IF NOT EXISTS integrity_roots_no_delete BEFORE DELETE ON integrity_roots
BEGIN SELECT RAISE(ABORT, 'integrity_roots is append-only'); END;
CREATE TRIGGER IF NOT EXISTS integrity_roots_no_update BEFORE UPDATE ON integrity_roots
WHEN new.day IS NOT old.day OR new.kind IS NOT old.kind OR new.seq IS NOT old.seq OR new.mac IS NOT old.mac OR new.at IS NOT old.at
     OR (old.sent_at IS NOT NULL AND new.sent_at IS NOT old.sent_at) OR (old.sink_at IS NOT NULL AND new.sink_at IS NOT old.sink_at)
BEGIN SELECT RAISE(ABORT, 'integrity_roots is append-only'); END;
