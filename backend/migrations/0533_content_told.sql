-- Task 53 review (RB-2, SA-C37): whether this publication told the students. A retraction withdraws their notices, so the
-- once-a-day rule reads the step, never the notifications.
ALTER TABLE content_steps ADD COLUMN told INTEGER NOT NULL DEFAULT 0;
