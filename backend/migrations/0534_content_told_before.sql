-- RB-2 on an upgraded database: 0533 left every earlier publication at told = 0, so one that had told the students within
-- the last day could tell them again. Their own notices say it (written with the step); the guard is lifted for this alone.
DROP TRIGGER content_steps_no_update;
UPDATE content_steps SET told = 1 WHERE action = 'publish' AND EXISTS (
  SELECT 1 FROM notifications n JOIN users u ON u.id = n.user_id AND u.role = 'student'
    JOIN content_versions v ON v.id = content_steps.version_id
   WHERE n.kind = 'content' AND n.link = '/teaching-doc/' || v.doc_id
     AND n.created_at BETWEEN content_steps.at AND strftime('%Y-%m-%dT%H:%M:%S', content_steps.at, '+1 minute'));
CREATE TRIGGER content_steps_no_update BEFORE UPDATE ON content_steps
BEGIN SELECT RAISE(ABORT, 'content_steps is append-only'); END;
