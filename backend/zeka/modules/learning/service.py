"""Who teaches a course and who studies in it (Task 22), for the forum and the exams. Assignments: modules/classwork."""
from __future__ import annotations

from ...legacy.store import now
from . import repo


def may_teach(c, user, course_id: int) -> bool:
    return user["role"] in ("teacher", "dept_head") and repo.teaches(c, user["id"], course_id)


def enrolled(c, user, course_id: int) -> bool:
    """An active student enrolled in the course today."""
    return user["role"] == "student" and repo.enrolled(c, user["id"], course_id, now().date().isoformat())
