-- Task 50 (classroom, CW-45): a department head's read-only view of the department's classes (counts only) finds the
-- courses of the departments the head covers by this index.
CREATE INDEX IF NOT EXISTS idx_courses_department ON courses(department_id);
