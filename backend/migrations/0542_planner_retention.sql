-- Task 54 (B5, STA-42): «Lazım deyil» rows are dropped a year after they were made; the purge finds them by this index.
CREATE INDEX IF NOT EXISTS idx_planner_skips_created ON planner_skips(created_at);
