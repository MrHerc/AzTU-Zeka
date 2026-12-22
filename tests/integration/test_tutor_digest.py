"""The head teacher's weekly digest of the tutor's no-source questions (Task 51, T-52; SA-T32).

A course whose students asked more questions no material answers in the last full week than in the week before (at
least 5, from at least 5 students) tells its head teacher once a week: the course's name and the two counts, never a
term, a question or a student; the push names only the kind. Two runs tell once; a course without such questions, one
whose count fell, and one whose questions came from fewer than 5 students tell nobody.
"""
from datetime import timedelta

import pytest

from zeka.legacy import periodic, store
from zeka.modules.comms import domain as comms_domain

TERM = "zqxtermin"          # a stem planted in the events: never in a notice


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def last_week():
    """(Monday of the last full week, Monday of the week before)."""
    today = store.now().date()
    middle = today - timedelta(days=today.weekday() + 7)
    return middle, middle - timedelta(days=7)


def plant(course: int, day, students: list[int], n: int):
    c = store.connect()
    try:
        c.executemany("INSERT INTO ai_events(at,course_id,user_id,kind,mode,terms) VALUES(?,?,?,'no_source','explain',?)",
                      [(f"{day.isoformat()}T10:{i % 60:02d}:00", course, students[i % len(students)], f'["{TERM}"]') for i in range(n)])
        c.commit()
    finally:
        c.close()


def notices(course_name: str):
    return q("SELECT * FROM notifications WHERE kind='question' AND title LIKE ?", (f"%{course_name}%tutorda%",))


@pytest.fixture(scope="module")
def setup(app_db):
    c = store.connect()
    try:
        c.execute("DELETE FROM ai_events WHERE kind='no_source'")      # the demo's synthetic weeks are not these tests'
        c.commit()
        students = [r["id"] for r in store.rows(c, "SELECT id FROM users WHERE role='student' ORDER BY id LIMIT 6")]
        courses = {r["id"]: r for r in store.rows(c, "SELECT id, name, teacher_id FROM courses WHERE id IN (1,2,3,4,5)")}
    finally:
        c.close()
    middle, first = last_week()
    plant(1, middle + timedelta(days=2), students, 7)            # grew: 7 from 6 students, 2 the week before
    plant(1, first + timedelta(days=1), students, 2)
    plant(3, middle + timedelta(days=1), students, 6)            # fell: 6 now, 8 before
    plant(3, first + timedelta(days=3), students, 8)
    plant(4, middle + timedelta(days=4), students[:3], 9)        # three students only (k = 5)
    plant(5, middle + timedelta(days=5), students, 4)            # too few questions
    return courses


def test_the_head_hears_once_with_the_counts_only(setup):
    for _ in range(2):
        c = store.connect()
        try:
            periodic.ai_digest(c)
            c.commit()
        finally:
            c.close()
    (n,) = notices(setup[1]["name"])
    assert n["user_id"] == setup[1]["teacher_id"] and n["link"] == "/teacher/course/1?tab=insights"
    assert "Keçən həftə 7 sual, ondan əvvəlki həftə 2." in n["body"]
    student_names = [r["full_name"] for r in q("SELECT full_name FROM users WHERE role='student' ORDER BY id LIMIT 6")]
    assert TERM not in n["title"] + n["body"] and not any(x in n["title"] + n["body"] for x in student_names)
    assert "question" not in comms_domain.PUSH_TITLE and "question" not in comms_domain.PUSH_BODY, "a push names the kind only"


@pytest.mark.parametrize("course", [2, 3, 4, 5])
def test_no_notice_without_no_source_growth_from_five_students(setup, course):
    assert notices(setup[course]["name"]) == []
