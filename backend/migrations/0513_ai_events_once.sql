-- Task 51 (the tutor program, T-20/T-22; SA-T22, SA-T28): a refused tutor question (an open exam, an unfinished test) is an
-- event at most once per student, course, reason and hour, however often it is asked again; a rating is one event per
-- message, changed in place. Both are written with INSERT OR IGNORE / an update against these indexes.
CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_events_blocked ON ai_events(user_id, course_id, flag, substr(at, 1, 13)) WHERE kind = 'blocked';
CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_events_rating ON ai_events(user_id, ref) WHERE kind = 'rating';
