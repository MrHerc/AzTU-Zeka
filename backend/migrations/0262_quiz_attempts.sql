-- Races audit, 2026-12-22 (C2, C5): a test's attempt counts from its start, and the job quiz.finish ends one whose time
-- is over. Before, every opening of a test's page left an unfinished attempt that counted for nothing: those whose time is
-- over go (they hold no answers), or a student would find a single attempt used or graded 0. One still in its time stays.
-- shortcut: now is Baku's clock (UTC+4), as the times in the table are; under another ZEKA_TZ a test opened in the last
-- hours before the upgrade may go or stay wrongly.
DELETE FROM attempts WHERE finished_at IS NULL AND julianday(started_at)
  + (COALESCE((SELECT q.time_limit FROM quizzes q WHERE q.id = attempts.quiz_id), 0) + 2) / 1440.0 < julianday('now', '+4 hours');
CREATE INDEX IF NOT EXISTS idx_attempts_unfinished ON attempts(started_at) WHERE finished_at IS NULL;
