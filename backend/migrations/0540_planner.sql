-- Task 54 (the student assistant, PL-01): what a student did in «Mənim həftəm». The planner makes no academic record:
-- it reads the timetable, classwork, the exams, office hours and Radar plans through their services; these tables
-- hold only the student's own choices and the job's warnings. A suggested study block is computed on every read and
-- never stored: planner_blocks holds the blocks the student accepted (kind 'work' | 'exam' | 'step', ref the item:
-- an assignment's or an exam's id, a plan step's 'plan:{id}:{index}'), one hour each, one per start time;
-- planner_skips the items whose remaining suggestions the student turned off («Lazım deyil»); planner_warnings the
-- attendance and score warnings the planner.warnings job keeps per student, course and kind (facts: the student's own
-- numbers, never a text; level 'ok' once the condition is gone, so a level is told once); planner_prefs the free time,
-- the muted kinds and the digest's opt-in (data: {from, to, days, daily_max, mute, feed_extra}).
CREATE TABLE IF NOT EXISTS planner_blocks(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('work', 'exam', 'step')), ref TEXT NOT NULL, day TEXT NOT NULL, start TEXT NOT NULL,
  end TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS idx_planner_blocks_slot ON planner_blocks(student_id, day, start);
CREATE INDEX IF NOT EXISTS idx_planner_blocks_day ON planner_blocks(day);

CREATE TABLE IF NOT EXISTS planner_skips(student_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('work', 'exam', 'step')),
  ref TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (student_id, kind, ref));

CREATE TABLE IF NOT EXISTS planner_warnings(student_id INTEGER NOT NULL, course_id INTEGER NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('attendance', 'score')),
  level TEXT NOT NULL CHECK (level IN ('ok', 'watch', 'critical', 'out')), facts TEXT NOT NULL DEFAULT '{}',
  first_at TEXT NOT NULL, updated_at TEXT NOT NULL, level_since TEXT NOT NULL, notified_level TEXT,
  PRIMARY KEY (student_id, course_id, kind));
CREATE INDEX IF NOT EXISTS idx_planner_warnings_course ON planner_warnings(course_id);

CREATE TABLE IF NOT EXISTS planner_prefs(student_id INTEGER PRIMARY KEY, digest INTEGER NOT NULL DEFAULT 0 CHECK (digest IN (0, 1)),
  digest_day TEXT, data TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_planner_prefs_digest ON planner_prefs(digest_day) WHERE digest = 1;
