-- Task 51 (the tutor program, T-03; SA-T07, SA-T08): what happened in the tutor, for the course's anonymous insights.
-- A student's events only; ``terms`` holds at most 8 stems of the masked question (no number, no name: never the text).
-- kind: ask | no_source | blocked | assignment_hint | injection | practice | rating. Read only by modules/ai/repo.py
-- (the insights, the person's own export and erasure); deleted with the chats (consent withdrawn, retention).
CREATE TABLE IF NOT EXISTS ai_events(id INTEGER PRIMARY KEY, at TEXT NOT NULL, course_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
  kind TEXT NOT NULL, mode TEXT, topic TEXT, terms TEXT, ref TEXT, flag TEXT);
CREATE INDEX IF NOT EXISTS idx_ai_events_course ON ai_events(course_id, at);
CREATE INDEX IF NOT EXISTS idx_ai_events_user ON ai_events(user_id);
CREATE INDEX IF NOT EXISTS idx_ai_events_at ON ai_events(at);
