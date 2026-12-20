-- The syllabus program's acceptance (Q-1, 2026-12-20). A course the batch found with nothing to draft from (no earlier
-- published syllabus of its code, no material, no description): its head teacher was told it needs content. ``mark`` is
-- what the job saw then (the newest material, the newest earlier publication of the code, the head). A later batch
-- queues the course again only when the mark changed, and the overview shows it as waiting for content until then.
CREATE TABLE IF NOT EXISTS syllabus_draft_waits(course_id INTEGER PRIMARY KEY, mark TEXT NOT NULL);
