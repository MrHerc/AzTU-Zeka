-- Task 52 (messaging, SC-01): the restrictions in force by their end, for the administrator's totals and the purge of
-- ended ones (a walk of the whole table at university scale without it).
CREATE INDEX IF NOT EXISTS idx_messaging_restrictions_until ON messaging_restrictions(until);
