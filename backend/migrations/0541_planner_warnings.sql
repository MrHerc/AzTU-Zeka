-- Task 54 (B2, STA-12, STA-42): an attendance warning's notice waits until its level has held for 30 minutes (a whole
-- class marked absent by mistake and corrected tells nobody): notify_at is when it is due, NULL when nothing waits (told,
-- or the level fell back to one already told). The job reads the waiting ones by a partial index; the daily sweep drops
-- the 'ok' rows older than 30 days by another.
ALTER TABLE planner_warnings ADD COLUMN notify_at TEXT;
CREATE INDEX IF NOT EXISTS idx_planner_warnings_notify ON planner_warnings(notify_at) WHERE notify_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_planner_warnings_ok ON planner_warnings(updated_at) WHERE level = 'ok';
