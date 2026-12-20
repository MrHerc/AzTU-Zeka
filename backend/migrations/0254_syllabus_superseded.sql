-- The syllabus program, review of 2026-12 (SYL-R3, S1): before the program a course could hold two waiting versions (v1
-- submitted, then v2 submitted, approved or published). A submission now withdraws the course's earlier submitted and
-- approved versions; this does the same once for the rows written before it, so that no older version waits in a queue
-- where nobody can decide on it. Each gets the ``withdraw`` step a submission writes: by the person who wrote the later
-- version that replaced it (else its own author, else the course's head), at that version's submission.
INSERT INTO syllabus_steps(version_id, action, user_id, note, at)
SELECT v.id, 'withdraw',
       COALESCE(n.author_id, v.author_id, (SELECT co.teacher_id FROM courses co WHERE co.id = v.course_id), 0), NULL,
       COALESCE((SELECT MIN(s.at) FROM syllabus_steps s WHERE s.version_id = n.id AND s.action = 'submit'), n.decided_at, n.created_at)
FROM syllabus_versions v
JOIN syllabus_versions n ON n.id = (SELECT x.id FROM syllabus_versions x WHERE x.course_id = v.course_id AND x.version > v.version
                                    AND x.status IN ('submitted', 'approved', 'published') ORDER BY x.version LIMIT 1)
WHERE v.status IN ('submitted', 'approved');
-- the steps just written name the versions (a withdrawn version never waits again: nothing moves it back)
UPDATE syllabus_versions SET status = 'withdrawn' WHERE status IN ('submitted', 'approved')
  AND id IN (SELECT version_id FROM syllabus_steps WHERE action = 'withdraw');
