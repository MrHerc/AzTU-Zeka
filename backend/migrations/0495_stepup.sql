-- Task 49 (I-09, SA-20, SA-22): a step-up confirmation. A route that changes the academic record or the platform's
-- rules asks the second factor again in prod; a correct code marks the session (stepup_at) for five minutes. A session
-- whose network or browser changed (anomaly_at, Task 49 I-21) needs a newer confirmation. Wrong codes are counted per
-- account, across sessions: the tenth in a row ends the session.
ALTER TABLE sessions ADD COLUMN stepup_at TEXT;
ALTER TABLE sessions ADD COLUMN anomaly_at TEXT;
ALTER TABLE users ADD COLUMN stepup_failures INTEGER NOT NULL DEFAULT 0;
