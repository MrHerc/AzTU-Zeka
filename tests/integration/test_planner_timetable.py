"""Task 54 (TT-01, TT-02): a student's own week of classes.

``timetable.service.my_week`` gives the classes of the units the student attends (their group and subgroup, an
enrolment in force), never the other subgroup's lab that ``week_of`` (every row of a course) gives, and no cancelled
lesson, in two queries; ``/api/schedule`` gives a student the same classes and a teacher what it gave before.
"""
from datetime import date, timedelta

import pytest

from zeka.legacy import store
from zeka.legacy.r_learning import week_timetable
from zeka.modules.timetable import service as timetable

from .classfix import assignment, due, enrol, q, run, student, uid, unit

MONDAY = date(2026, 11, 16)            # the suite's today is Thursday 2026-11-19


def row(course: int, unit_id: int, weekday: int, start: str, end: str) -> int:
    return run("INSERT INTO timetable(course_id,weekday,start,end,kind,room,unit_id,weeks,active) VALUES(?,?,?,?,'lab','L-1',?,'all',1)",
               (course, weekday, start, end, unit_id))


def lesson(course: int, unit_id: int, rid: int, day: str, start: str, end: str, status: str = "scheduled") -> int:
    return run("INSERT INTO lessons(course_id,day,start,end,kind,room,unit_id,timetable_id,slot_day,slot_start,status) "
               "VALUES(?,?,?,?,'lab','L-1',?,?,?,?,?)", (course, day, start, end, unit_id, rid, day, start, status))


@pytest.fixture(scope="module")
def k(app_db):
    t = store.iso(store.now())
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'TT-541', 'Altqrup fənni', teacher_id, 4, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (t, t))
    g1 = q("SELECT id FROM study_groups WHERE name='İT-25-1'")[0]["id"]
    lead = q("SELECT teacher_id FROM courses WHERE id=1")[0]["teacher_id"]
    u1, u2, u3 = unit(cid, "lab", lead, [g1], 1), unit(cid, "lab", lead, [g1], 2), unit(cid, "lab", lead, [g1], 1)
    r1, r2, r3 = row(cid, u1, 5, "15:00", "16:20"), row(cid, u2, 5, "15:00", "16:20"), row(cid, u3, 3, "16:30", "17:50")
    lesson(cid, u1, r1, "2026-11-20", "15:00", "16:20")
    lesson(cid, u3, r3, "2026-11-18", "16:30", "17:50", "cancelled")
    enrol(cid, "aysel", group=g1, subgroup=1)
    enrol(cid, "s002", group=g1, subgroup=2)
    return {"course": cid, "rows": (r1, r2, r3), "s1": student(app_db, "aysel"), "s2": student(app_db, "s002")}


def mine(username: str) -> list[dict]:
    c = store.connect()
    try:
        return timetable.my_week(c, {"id": uid(username), "role": "student"}, MONDAY)
    finally:
        c.close()


def test_a_student_gets_their_own_subgroup_s_lab_and_no_cancelled_lesson(k):
    r1, r2, r3 = k["rows"]
    s1 = [x for x in mine("aysel") if x["course_id"] == k["course"]]
    assert [(x["id"], x["day"], x["lesson_id"] is not None) for x in s1] == [(r1, "2026-11-20", True)]
    s2 = [x for x in mine("s002") if x["course_id"] == k["course"]]
    assert [(x["id"], x["day"], x["lesson_id"]) for x in s2] == [(r2, "2026-11-20", None)]      # the row: no lesson made yet
    c = store.connect()
    try:
        every = [x["id"] for x in timetable.week_of(c, [k["course"]], MONDAY)]
    finally:
        c.close()
    assert r2 in every and r1 in every              # week_of: the course's every row, which the planner must not take


def test_an_enrolment_out_of_force_has_no_class(k):
    run("UPDATE enrollments SET end_date='2026-11-20' WHERE user_id=? AND course_id=?", (uid("s002"), k["course"]))
    try:
        assert not [x for x in mine("s002") if x["course_id"] == k["course"]]
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("s002"), k["course"]))


def test_my_week_is_two_queries_whatever_the_number_of_courses(k):
    c = store.connect()
    ran: list[str] = []
    c.set_trace_callback(ran.append)
    try:
        timetable.my_week(c, {"id": uid("aysel"), "role": "student"}, MONDAY)
        assert len(ran) == 2, ran
        ran.clear()
        timetable.my_lessons(c, {"id": uid("aysel"), "role": "student"}, MONDAY, date(2026, 12, 20))
        assert len(ran) == 2, ran
    finally:
        c.close()


def test_the_demo_week_is_the_same_as_week_of_where_nobody_has_a_subgroup(app_db):
    c = store.connect()
    try:
        ids = [r["course_id"] for r in store.rows(c, "SELECT course_id FROM enrollments WHERE user_id=? AND course_id<=6", (uid("aysel"),))]
        a = timetable.my_week(c, {"id": uid("aysel"), "role": "student"}, MONDAY)
        b = timetable.week_of(c, ids, MONDAY)
    finally:
        c.close()
    key = lambda x: (x["day"], x["start"], x["course_id"], x["id"])       # noqa: E731
    assert a and sorted(map(key, (x for x in a if x["course_id"] in ids))) == sorted(map(key, b))


def test_the_schedule_page_gives_a_student_the_same_classes(k):
    s = k["s1"].get("/api/schedule").json
    page = sorted((d["date"], x["start"], x["course_id"]) for d in s["days"] for x in d["items"])
    week = sorted((x["day"], x["start"], x["course_id"]) for x in mine("aysel") if x["weekday"] <= 5)
    assert page == week
    assert not [x for d in s["days"] for x in d["items"] if x["id"] == k["rows"][1]]        # the other subgroup's lab


def test_the_teacher_s_schedule_is_unchanged(app_db):
    t = app_db.client("teacher")
    s = t.get("/api/schedule").json
    c = store.connect()
    try:
        ids = [r["id"] for r in store.rows(c, "SELECT id FROM courses WHERE teacher_id=? OR id IN (SELECT course_id FROM teaching_units "
                                              "WHERE teacher_id=? AND active=1)", (t.user["id"], t.user["id"]))]
        want = sorted((x["weekday"], x["start"], x["course_id"]) for x in week_timetable(c, ids) if x["weekday"] <= 5)
    finally:
        c.close()
    assert sorted((i + 1, x["start"], x["course_id"]) for i, d in enumerate(s["days"]) for x in d["items"]) == want


# ---------------------------------------------------------------- COR-4: a lesson moved to another day
@pytest.mark.parametrize("moved", ["2026-11-19", "2026-11-26", "2026-11-13"])      # the same week, the next one, the last one
def test_a_lesson_moved_away_leaves_no_class_at_its_old_time(k, moved):
    """The class is where it was moved, whatever span is asked: the day alone (a block's check, the digest), the week, a month."""
    r1 = k["rows"][0]
    run("UPDATE lessons SET day=? WHERE timetable_id=?", (moved, r1))
    user, friday = {"id": uid("aysel"), "role": "student"}, date(2026, 11, 20)
    c = store.connect()
    try:
        for first, last in ((friday, friday), (MONDAY, date(2026, 11, 22)), (date(2026, 11, 9), date(2026, 11, 29))):
            days = {x["day"] for x in timetable.my_lessons(c, user, first, last) if x["id"] == r1}
            assert "2026-11-20" not in days, (first, last)
            assert (moved in days) == (first.isoformat() <= moved <= last.isoformat()), (first, last, days)
        # the teacher's week: the same, and the week it came to keeps its own class too
        for monday, own in ((date(2026, 11, 9), "2026-11-13"), (MONDAY, None), (date(2026, 11, 23), "2026-11-27")):
            days = {x["day"] for x in timetable.week_of(c, [k["course"]], monday) if x["id"] == r1}
            here = {moved} if monday.isoformat() <= moved <= (monday + timedelta(days=6)).isoformat() else set()
            assert days == here | ({own} if own else set()), (monday, days)
    finally:
        c.close()
        run("UPDATE lessons SET day='2026-11-20' WHERE timetable_id=?", (r1,))


def test_a_block_may_take_the_time_a_moved_class_left(app_db, k):
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    a = assignment(app_db.client("teacher"), course, title="Blok üçün iş", due_at=due(6))["id"]
    r1, body = k["rows"][0], {"kind": "work", "ref": str(a), "day": "2026-11-20", "start": "15:00"}
    assert k["s1"].post("/api/planner/blocks", body).status == 409
    run("UPDATE lessons SET day='2026-11-26' WHERE timetable_id=?", (r1,))
    try:
        r = k["s1"].post("/api/planner/blocks", body)
        assert r.status == 201, r.text
        assert k["s1"].delete(f"/api/planner/blocks/{r.json['id']}").status == 200
    finally:
        run("UPDATE lessons SET day='2026-11-20' WHERE timetable_id=?", (r1,))
        run("UPDATE assignments SET active=0 WHERE id=?", (a,))
