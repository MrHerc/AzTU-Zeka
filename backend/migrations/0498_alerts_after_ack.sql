-- Task 49 (I-23, SA-27): an alert is one row per rule, actor, course and hour while it is open. Once someone acknowledged
-- it, the same act again in that hour is a new alert, never one more count on the acknowledged row (which nobody reads
-- again: the act would pass unseen).
DROP INDEX IF EXISTS idx_integrity_alerts_once;
CREATE UNIQUE INDEX IF NOT EXISTS idx_integrity_alerts_open_once ON integrity_alerts(rule, IFNULL(actor_id, 0), IFNULL(course_id, 0), hour)
WHERE ack_at IS NULL;
