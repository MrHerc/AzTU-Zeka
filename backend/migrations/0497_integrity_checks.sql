-- Task 49 (I-23..I-26; SA-07, SA-12, SA-29, SA-30, SA-32): the nightly check's results, the leadership's hearing of an
-- alert nobody answered, the cap on alert e-mails and the audit log's filter by object.
--
-- integrity_checks: one row per run of the check (the job integrity.check at night; a command reads only), with what each
-- of its seven checks found. A row is never changed or removed: the screen and the leadership read the history.
CREATE TABLE IF NOT EXISTS integrity_checks(
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,
    head_seq INTEGER,
    summary TEXT NOT NULL,
    findings TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_integrity_checks_status ON integrity_checks(status, id);
CREATE TRIGGER IF NOT EXISTS integrity_checks_no_update BEFORE UPDATE ON integrity_checks
BEGIN SELECT RAISE(ABORT, 'integrity_checks are kept'); END;
CREATE TRIGGER IF NOT EXISTS integrity_checks_no_delete BEFORE DELETE ON integrity_checks
BEGIN SELECT RAISE(ABORT, 'integrity_checks are kept'); END;

-- an alert of high severity nobody acknowledged within three days goes to leadership, once (I-23)
ALTER TABLE integrity_alerts ADD COLUMN escalated_at TEXT;
CREATE TRIGGER IF NOT EXISTS integrity_alerts_escalated_once BEFORE UPDATE OF escalated_at ON integrity_alerts
WHEN old.escalated_at IS NOT NULL AND new.escalated_at IS NOT old.escalated_at
BEGIN SELECT RAISE(ABORT, 'an alert is escalated once'); END;
CREATE INDEX IF NOT EXISTS idx_integrity_alerts_escalate ON integrity_alerts(severity, ack_at, escalated_at, first_at);
CREATE INDEX IF NOT EXISTS idx_integrity_alerts_rule ON integrity_alerts(rule, id);

-- SA-29: each recipient gets at most ten alert e-mails an hour; the rest of that hour goes as one summary afterwards
-- (a critical alert is always sent on its own). One row per person and hour.
CREATE TABLE IF NOT EXISTS integrity_mail(
    user_id INTEGER NOT NULL,
    hour TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    held INTEGER NOT NULL DEFAULT 0,
    summary_at TEXT,
    PRIMARY KEY(user_id, hour)
);
CREATE INDEX IF NOT EXISTS idx_integrity_mail_held ON integrity_mail(summary_at, hour) WHERE held > 0;

-- the audit filter by object (SA-30, SA-32): every other filter has its index since 0493
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit(entity, id);
