-- Task 51 (the tutor program, T-02; SA-T04, SA-T05, SA-T41): what the AI helpers used, per day, person, course, channel
-- and provider. provider '' counts the questions asked (the daily limits read it, reserved before any model is called);
-- a provider's name counts its model calls with their tokens and cost (micro-AZN). The rows of channel '*' (person 0,
-- course 0) are the day's (day = YYYY-MM-DD) and the month's (day = YYYY-MM) totals per provider, which the budget reads
-- in one lookup. «Yeni söhbət» deletes the chat, not these counts; an old row's person becomes 0 (job ai.usage_roll).
CREATE TABLE IF NOT EXISTS ai_usage(day TEXT NOT NULL, user_id INTEGER NOT NULL, course_id INTEGER NOT NULL, channel TEXT NOT NULL,
  provider TEXT NOT NULL, questions INTEGER NOT NULL DEFAULT 0, tokens_in INTEGER NOT NULL DEFAULT 0,
  tokens_out INTEGER NOT NULL DEFAULT 0, cost_micro INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(day, user_id, course_id, channel, provider)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_ai_usage_user ON ai_usage(user_id, day);
-- the questions of the chats an upgraded database still holds (the counters start from them)
INSERT INTO ai_usage(day, user_id, course_id, channel, provider, questions)
  SELECT substr(created_at, 1, 10), user_id, COALESCE(course_id, 0), channel, '', COUNT(*) FROM messages
  WHERE role = 'user' AND user_id IS NOT NULL GROUP BY 1, 2, 3, 4
  ON CONFLICT(day, user_id, course_id, channel, provider) DO UPDATE SET questions = questions + excluded.questions;
