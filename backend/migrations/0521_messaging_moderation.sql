-- Task 52 (messaging, MSG-10..15): notifications, reports and their review, restrictions, the digest.
-- message_reports: a member's report of a message, with the frozen copy of it and the messages around it (snapshot, MSA-14:
-- a channel's third members named «Üzv N», their files left out). parties are the people who may never review it
-- (MSA-11: the reporter, the author, a direct conversation's two members, a channel's teachers, every author in the copy);
-- faculties the faculties of its student parties (a faculty-scoped academic office sees those only). It goes forward only:
-- open -> reviewing (opened with a reason, audited) -> closed (an outcome). Once written, the copy only becomes NULL (the
-- purge after the decision); a closed report's decision never changes; an open one is never deleted. An incident's
-- hold_until keeps its conversation from the purge (MSA-16).
CREATE TABLE IF NOT EXISTS message_reports(id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL, conversation_id INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('direct', 'channel')), reporter_id INTEGER NOT NULL, author_id INTEGER NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('abuse', 'spam', 'threat', 'inappropriate', 'other')), note TEXT, snapshot TEXT,
  parties TEXT NOT NULL, faculties TEXT NOT NULL, author_student INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'reviewing', 'closed')),
  opened_by INTEGER, opened_at TEXT, open_reason TEXT,
  outcome TEXT CHECK (outcome IN ('unfounded', 'warning', 'restrict', 'incident')), restrict_days INTEGER,
  decided_by INTEGER, decided_at TEXT, decision_note TEXT, hold_until TEXT, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS idx_message_reports_once ON message_reports(message_id, reporter_id);
CREATE INDEX IF NOT EXISTS idx_message_reports_status ON message_reports(status, created_at);
CREATE INDEX IF NOT EXISTS idx_message_reports_reporter ON message_reports(reporter_id);
CREATE INDEX IF NOT EXISTS idx_message_reports_hold ON message_reports(hold_until) WHERE hold_until IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS message_reports_fixed BEFORE UPDATE OF id, message_id, conversation_id, kind, reporter_id, author_id,
  reason, parties, faculties, author_student, created_at ON message_reports
BEGIN SELECT RAISE(ABORT, 'a message report keeps what was reported'); END;
CREATE TRIGGER IF NOT EXISTS message_reports_snapshot BEFORE UPDATE OF snapshot ON message_reports
WHEN NEW.snapshot IS NOT NULL AND NEW.snapshot IS NOT OLD.snapshot
BEGIN SELECT RAISE(ABORT, 'a report''s copy is never rewritten'); END;
CREATE TRIGGER IF NOT EXISTS message_reports_forward BEFORE UPDATE OF status ON message_reports
WHEN NEW.status IS NOT OLD.status AND NOT ((OLD.status = 'open' AND NEW.status = 'reviewing') OR (OLD.status = 'reviewing' AND NEW.status = 'closed'))
BEGIN SELECT RAISE(ABORT, 'a report goes forward only'); END;
CREATE TRIGGER IF NOT EXISTS message_reports_decided BEFORE UPDATE ON message_reports
WHEN OLD.status = 'closed' AND (NEW.outcome IS NOT OLD.outcome OR NEW.restrict_days IS NOT OLD.restrict_days OR NEW.decided_by IS NOT OLD.decided_by
  OR NEW.decided_at IS NOT OLD.decided_at OR NEW.decision_note IS NOT OLD.decision_note OR NEW.hold_until IS NOT OLD.hold_until
  OR NEW.opened_by IS NOT OLD.opened_by OR NEW.opened_at IS NOT OLD.opened_at OR NEW.open_reason IS NOT OLD.open_reason
  OR (NEW.note IS NOT NULL AND NEW.note IS NOT OLD.note))
BEGIN SELECT RAISE(ABORT, 'a closed report''s decision never changes'); END;
CREATE TRIGGER IF NOT EXISTS message_reports_kept BEFORE DELETE ON message_reports WHEN OLD.status <> 'closed'
BEGIN SELECT RAISE(ABORT, 'a report under review is never deleted'); END;

-- A moderator's restriction of a student (outcome 'restrict', at most 30 days, MSA-18): no message is written until it
-- ends; reading, reporting, office hours and classwork comments go on.
CREATE TABLE IF NOT EXISTS messaging_restrictions(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, until TEXT NOT NULL,
  report_id INTEGER, set_by INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_messaging_restrictions_user ON messaging_restrictions(user_id, until);

-- A class conversation's new message to tell its members of (MSA-22): one row per message, whatever the number of members;
-- the job messaging.notify tells each member at most once until they read (channel_reads.notified_id).
CREATE TABLE IF NOT EXISTS channel_notices(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
  author_id INTEGER NOT NULL, mentions TEXT, teacher INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_channel_notices_conversation ON channel_notices(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_channel_notices_author ON channel_notices(author_id);

-- The daily e-mail digest (MSG-11): the day a person's last went and the newest message it counted.
CREATE TABLE IF NOT EXISTS messaging_digests(user_id INTEGER PRIMARY KEY, day TEXT NOT NULL, upto INTEGER NOT NULL DEFAULT 0);

-- The class conversations a member was told of and has not read (the digest); the purge's walks.
CREATE INDEX IF NOT EXISTS idx_channel_reads_told ON channel_reads(user_id) WHERE notified_id > last_read_id AND muted = 0;
CREATE INDEX IF NOT EXISTS idx_conversation_messages_gone ON conversation_messages(deleted_at)
  WHERE deleted_at IS NOT NULL AND (text <> '' OR first_text IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_conversation_messages_edited ON conversation_messages(edited_at) WHERE first_text IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_conversations_last ON conversations(last_at) WHERE kind = 'direct';
