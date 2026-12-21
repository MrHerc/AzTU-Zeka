-- Task 49 (I-17, I-18; security amendments SA-01, SA-02, SA-03, SA-25): an administrator's act on a staff account that
-- gives a way into it or changes what it may do (a temporary password, a second-factor reset, a provider identity link,
-- the single sign-on settings, a role, an e-mail address, a department, a reactivation, a role grant) is a request a
-- second administrator approves within a day. ``user_id`` is the account the request is about (none for the settings);
-- its state is frozen in the payload when it is asked, and a change in between refuses the approval. A request is never
-- deleted and leaves 'pending' once.
CREATE TABLE IF NOT EXISTS admin_requests(
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    user_id INTEGER,
    payload TEXT NOT NULL DEFAULT '{}',
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    requested_by INTEGER NOT NULL,
    requested_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_by INTEGER,
    decided_at TEXT,
    note TEXT,
    result TEXT
);
CREATE INDEX IF NOT EXISTS idx_admin_requests_status ON admin_requests(status, id);
CREATE INDEX IF NOT EXISTS idx_admin_requests_user ON admin_requests(user_id, id);
CREATE TRIGGER IF NOT EXISTS admin_requests_no_delete BEFORE DELETE ON admin_requests
BEGIN SELECT RAISE(ABORT, 'admin_requests are kept'); END;
CREATE TRIGGER IF NOT EXISTS admin_requests_once BEFORE UPDATE ON admin_requests
WHEN old.status <> 'pending' OR new.kind IS NOT old.kind OR new.user_id IS NOT old.user_id OR new.reason IS NOT old.reason
     OR new.requested_by IS NOT old.requested_by OR new.requested_at IS NOT old.requested_at OR new.expires_at IS NOT old.expires_at
BEGIN SELECT RAISE(ABORT, 'an admin request is decided once'); END;

-- A one-time link that sets a new password: asked by the person (kind 'self', 30 minutes) or approved by two
-- administrators (kind 'admin', 24 hours). The request writes a queued row only (also for an unknown account, whose
-- row has no user and is dropped); the job makes the 256-bit token, keeps its SHA-256 and e-mails the link, so the
-- token itself is never stored. A newer link of the account voids the older ones.
CREATE TABLE IF NOT EXISTS password_resets(
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    kind TEXT NOT NULL,
    request_id INTEGER,
    token_hash TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    sent_at TEXT,
    used_at TEXT,
    failures INTEGER NOT NULL DEFAULT 0,
    ip TEXT
);
CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_password_resets_status ON password_resets(status, id);

-- SA-01, SA-03: when and by whom the account's e-mail address was last set. A link is not sent to an address set in the
-- last days, and the approving administrator sees who set it.
ALTER TABLE users ADD COLUMN email_changed_at TEXT;
ALTER TABLE users ADD COLUMN email_changed_by INTEGER;
