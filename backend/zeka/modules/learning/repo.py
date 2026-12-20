"""SQL of learning (tasks/todo.md, Task 22)."""
from __future__ import annotations

from ...legacy.store import row


def enrolled(c, uid: int, course_id: int, day: str) -> bool:
    return row(c, "SELECT 1 FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.user_id=? AND e.course_id=? AND u.status='active' "
                  "AND (e.end_date IS NULL OR e.end_date>?)", (uid, course_id, day)) is not None


def teaches(c, uid: int, course_id: int) -> bool:
    return row(c, "SELECT 1 FROM courses WHERE id=? AND teacher_id=? UNION ALL SELECT 1 FROM teaching_units WHERE course_id=? "
                  "AND teacher_id=? AND active=1 LIMIT 1", (course_id, uid, course_id, uid)) is not None
