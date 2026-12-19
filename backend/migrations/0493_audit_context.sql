-- Task 49 (I-08, SA-26, SA-32): each audit row names the client address, the session (the first 8 characters of its
-- hash), the role the session acted in and the server's request id, so a grade event (grade_events.request_id) finds
-- the address it came from. The audit log stays append-only (0410): these are new columns, old rows keep NULL.
ALTER TABLE audit ADD COLUMN ip TEXT;
ALTER TABLE audit ADD COLUMN session TEXT;
ALTER TABLE audit ADD COLUMN role TEXT;
ALTER TABLE audit ADD COLUMN request_id TEXT;
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit(ts);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit(user_id, id);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit(action, id);
CREATE INDEX IF NOT EXISTS idx_audit_ip ON audit(ip, id);
CREATE INDEX IF NOT EXISTS idx_audit_request ON audit(request_id);

-- Task 49 (I-10, SA-09, SA-27): the integrity alerts. One row per rule, actor, course and hour, counting repeats; the
-- university-wide academic office is told once per row. A row is never deleted; only its count and last moment grow,
-- and it is acknowledged once (by someone other than its actor: modules/integrity/service.py).
CREATE TABLE IF NOT EXISTS integrity_alerts(
    id INTEGER PRIMARY KEY,
    rule TEXT NOT NULL,
    severity TEXT NOT NULL,
    actor_id INTEGER,
    course_id INTEGER,
    subject_id INTEGER,
    detail TEXT,
    hour TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    first_at TEXT NOT NULL,
    last_at TEXT NOT NULL,
    request_id TEXT,
    ack_by INTEGER,
    ack_at TEXT,
    ack_note TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_integrity_alerts_once ON integrity_alerts(rule, IFNULL(actor_id, 0), IFNULL(course_id, 0), hour);
CREATE INDEX IF NOT EXISTS idx_integrity_alerts_open ON integrity_alerts(ack_at, severity, id);
CREATE TRIGGER IF NOT EXISTS integrity_alerts_no_delete BEFORE DELETE ON integrity_alerts
BEGIN SELECT RAISE(ABORT, 'integrity_alerts are kept'); END;
CREATE TRIGGER IF NOT EXISTS integrity_alerts_no_rewrite BEFORE UPDATE ON integrity_alerts
WHEN new.rule IS NOT old.rule OR new.severity IS NOT old.severity OR new.actor_id IS NOT old.actor_id
     OR new.course_id IS NOT old.course_id OR new.subject_id IS NOT old.subject_id OR new.detail IS NOT old.detail
     OR new.hour IS NOT old.hour OR new.first_at IS NOT old.first_at OR new.request_id IS NOT old.request_id OR new.count < old.count
     OR (old.ack_at IS NOT NULL AND (new.ack_at IS NOT old.ack_at OR new.ack_by IS NOT old.ack_by OR new.ack_note IS NOT old.ack_note))
BEGIN SELECT RAISE(ABORT, 'integrity_alerts change only by count and one acknowledgement'); END;
