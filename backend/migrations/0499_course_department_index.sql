-- Task 49 (I-29, SA-32): a department head's list of the term's statements finds its department's courses by index; a
-- scan of every course (university: thousands) on each page was the one full scan the query-plan gate found.
CREATE INDEX IF NOT EXISTS idx_courses_department ON courses(department_id);
