-- Task 50 (classroom, CW-02 and CW-03): Web Push subscriptions and the push outbox.
-- A subscription is one browser's push endpoint for one person: the endpoint is unique (a browser that signs in as
-- someone else moves it), and the session that made it is kept so that signing out of that session removes it.
-- The outbox holds one row per notification and subscription; store.notify writes it in the caller's transaction and the
-- job push.send delivers it. Its payload is emptied once the row ends (sent, expired, failed or dropped).
CREATE TABLE IF NOT EXISTS push_subscriptions(
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL,
  session_id INTEGER,
  endpoint TEXT NOT NULL UNIQUE,
  host TEXT NOT NULL,
  p256dh TEXT NOT NULL,
  auth TEXT NOT NULL,
  agent TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  last_ok_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_push_subscriptions_user ON push_subscriptions(user_id);
CREATE INDEX IF NOT EXISTS idx_push_subscriptions_session ON push_subscriptions(session_id);

CREATE TABLE IF NOT EXISTS push_outbox(
  id INTEGER PRIMARY KEY,
  subscription_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT,
  urgency TEXT NOT NULL DEFAULT 'normal',
  topic TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  next_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  sent_at TEXT,
  last_status INTEGER,
  last_error TEXT
);
CREATE INDEX IF NOT EXISTS idx_push_outbox_due ON push_outbox(status, next_at);
CREATE INDEX IF NOT EXISTS idx_push_outbox_subscription ON push_outbox(subscription_id);
CREATE INDEX IF NOT EXISTS idx_push_outbox_user ON push_outbox(user_id);
CREATE INDEX IF NOT EXISTS idx_push_outbox_created ON push_outbox(created_at);
