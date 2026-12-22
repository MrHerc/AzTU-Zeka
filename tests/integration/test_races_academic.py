"""Two requests at the same moment on the academic record (the audit of check-then-write races, 2026-12-22): timetable,
journal, orders, syllabus, exams, Radar plans, tests and availability grids. ``meanwhile`` makes the interleaving certain:
the second act runs while the first stands between its checks and its write."""
# ruff: noqa: F811  (fixtures of other modules, imported under the name they have here)
import base64
import contextlib
import json
import threading
from datetime import timedelta

import pytest

from tests.integration import test_statements as SM
from tests.integration import test_timetable as TT
from tests.integration.test_exam_core import make_exam
from tests.integration.test_exam_core import world as exams  # noqa: F401
from tests.integration.test_statements import q, run
from tests.integration.test_syllabus import course, first, save  # noqa: F401
from tests.integration.test_timetable import world as slots  # noqa: F401
from tests.integration.test_tt_builder import B
from tests.integration.test_tt_builder import world as grids  # noqa: F401
from zeka.legacy import engine, periodic, r_learning, r_radar, radar, store
from zeka.modules.exam import repo as exam_repo
from zeka.modules.journal import repo as journal_repo
from zeka.modules.journal import service as journal
from zeka.modules.journal import statements
from zeka.modules.syllabus import repo as syllabus_repo
from zeka.modules.syllabus import service as syllabus
from zeka.modules.timetable import repo as slots_repo
from zeka.modules.timetable import service as slots_service

K = "Kollokvium 1"
REASON = "Yazılı işin yenidən yoxlanması"


@contextlib.contextmanager
def meanwhile(mod, name, act, before_lock=False):
    """``act`` starts when the request in the block first comes to ``mod.name``. Without the write lock it ends there and
    then, before that request writes; with it, it waits for the request's commit, so the pause runs out and the request
    goes on. The pause proves nothing: a test asserts only what both left behind. ``before_lock``: the request holds no
    lock at ``mod.name``, so ``act`` waits for nothing and has ended, however slow the machine, before the request goes
    on: the test may assert what the request then found. Yields the list that gets act's answer."""
    real, out, started = getattr(mod, name), [], []

    def stop(*a, **kw):
        if not started:
            started.append(threading.Thread(target=lambda: out.append(act())))
            started[0].start()
            started[0].join(30 if before_lock else 0.2)
            assert not (before_lock and started[0].is_alive()), f"the act waits for a lock the request holds before {name}"
        return real(*a, **kw)
    setattr(mod, name, stop)
    try:
        yield out
    finally:
        setattr(mod, name, real)
        assert started, f"the request never came to {name}"
        started[0].join(30)


def notices(uid: int, title: str = "%") -> int:
    return q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND title LIKE ?", (uid, title))[0]["n"]


def statuses(r, other) -> list[int]:
    return sorted((r.status, other[0].status))


# ---------------------------------------------------------------- the registry of orders (6)
def test_one_order_entered_twice_is_a_conflict_not_an_error(app_db, registrar):
    f = registrar.post("/api/files", {"filename": "emr.pdf", "content_b64": base64.b64encode(store.demo_pdf(["EMR"])).decode()}).json["id"]

    def enter():
        return registrar.post("/api/academic/orders", {"order_no": "9/R", "order_date": "2026-11-10", "kind": "grade_correction",
                                                       "subject": "Bal düzəlişi", "file_id": f})
    with meanwhile(journal_repo, "add_order", enter) as other:
        r = enter()
    assert statuses(r, other) == [200, 409], (r.text, other[0].text)
    assert len(q("SELECT 1 FROM academic_orders WHERE order_no='9/R'")) == 1


# ---------------------------------------------------------------- the timetable (7, 24)
@pytest.fixture
def free(slots):
    """No row of the module's units: each test books the room itself."""
    units = ",".join(str(u) for u in slots["units"].values())
    run(f"DELETE FROM lessons WHERE unit_id IN ({units})")
    run(f"DELETE FROM timetable WHERE unit_id IN ({units})")
    return slots["units"]


def booked(start: str) -> int:
    return len(q("SELECT 1 FROM timetable WHERE active=1 AND room='EK-224' AND weekday=6 AND start=?", (start,)))


def test_two_units_never_get_one_room_at_one_time(admin, free):
    with meanwhile(slots_repo, "insert_row", lambda: TT.row(admin, free["lab-1"], "12:00", "13:20", "EK-224")) as other:
        r = TT.row(admin, free["sem-B"], "12:00", "13:20", "EK-224")
    assert statuses(r, other) == [200, 409] and booked("12:00") == 1


def test_two_rows_changed_to_one_free_place_do_not_both_take_it(admin, free):
    a = TT.row(admin, free["sem-B"], "08:30", "09:50", "EK-224").json["id"]
    b = TT.row(admin, free["lab-1"], "10:00", "11:20", "EK-224").json["id"]
    to = {"start": "15:20", "end": "16:40"}
    with meanwhile(slots_repo, "update_row", lambda: admin.put(f"/api/timetable/{b}", to)) as other:
        r = admin.put(f"/api/timetable/{a}", to)
    assert statuses(r, other) == [200, 409] and booked("15:20") == 1


def coming_lessons(admin, unit) -> list[int]:
    assert admin.post("/api/timetable/generate", {}).status == 200
    return [x["id"] for x in q("SELECT id FROM lessons WHERE unit_id=? AND day>? ORDER BY day", (unit, store.now().date().isoformat()))]


def test_two_lessons_moved_to_one_place_do_not_both_take_it(admin, free):
    TT.row(admin, free["sem-B"], "08:30", "09:50", "EK-224")
    TT.row(admin, free["lab-1"], "10:00", "11:20", "EK-224")
    a, b = coming_lessons(admin, free["sem-B"])[0], coming_lessons(admin, free["lab-1"])[0]
    today = store.now().date()
    sunday = (today + timedelta(days=7 - today.isoweekday() or 7)).isoformat()
    to = {"day": sunday, "start": "18:00", "end": "19:20", "room": "EK-224"}
    with meanwhile(slots_repo, "set_lesson", lambda: admin.post(f"/api/lessons/{b}/move", to)) as other:
        r = admin.post(f"/api/lessons/{a}/move", to)
    assert statuses(r, other) == [200, 409], (r.text, other[0].text)
    assert len(q("SELECT 1 FROM lessons WHERE day=? AND start='18:00' AND room='EK-224'", (sunday,))) == 1


def test_a_lesson_cancelled_twice_and_a_row_removed_twice_tell_the_students_once(admin, slots, free):
    rid = TT.row(admin, free["sem-B"], "08:30", "09:50", "EK-224").json["id"]
    lesson, student = coming_lessons(admin, free["sem-B"])[0], slots["students"]["tt.s.b"]
    told = notices(student)
    with meanwhile(slots_repo, "set_lesson", lambda: admin.post(f"/api/lessons/{lesson}/cancel", {"reason": "Müəllim xəstədir"})) as other:
        r = admin.post(f"/api/lessons/{lesson}/cancel", {"reason": "Müəllim xəstədir"})
    assert statuses(r, other) == [200, 409] and notices(student) == told + 1
    with meanwhile(slots_repo, "deactivate_row", lambda: admin.post(f"/api/timetable/{rid}/deactivate")) as other:
        r = admin.post(f"/api/timetable/{rid}/deactivate")
    assert statuses(r, other) == [200, 404] and notices(student) == told + 2


def test_a_row_is_checked_against_the_unit_s_teacher_of_that_moment(admin, slots, free):
    """The unit is given to a teacher busy at that time just before the row takes the lock."""
    lab1, lab2 = free["lab-1"], free["lab-2"]
    assert TT.row(admin, lab1, "15:20", "16:40", "EK-316").status == 200
    was = q("SELECT teacher_id FROM teaching_units WHERE id=?", (lab2,))[0]["teacher_id"]
    busy = slots["teachers"]["tt.lab1"]
    try:
        with meanwhile(slots_service, "begin", lambda: run("UPDATE teaching_units SET teacher_id=? WHERE id=?", (busy, lab2)), before_lock=True):
            r = TT.row(admin, lab2, "15:20", "16:40", "EK-121")
        assert r.status == 409, r.text
    finally:
        run("UPDATE teaching_units SET teacher_id=? WHERE id=?", (was, lab2))


# ---------------------------------------------------------------- the journal (8, 23)
@pytest.fixture(scope="module")
def grades(app_db):
    return SM.build_world(app_db)


@pytest.fixture
def empty(grades):
    """The course without a score or an open statement, as at the start of the term."""
    SM.behind("DELETE FROM grades WHERE course_id=?", (grades["course"],))
    return grades


def publish(w):
    return w["teacher"].post(f"/api/journal/courses/{w['course']}/grades/publish")


def last_events(w, name, n=2) -> list[tuple]:
    return [(e["kind"], e["old"], e["new"]) for e in q("SELECT kind, old, new FROM grade_events WHERE course_id=? AND user_id=? AND component=? "
                                                       "ORDER BY seq DESC LIMIT ?", (w["course"], w["ids"][name], K, n))]


def test_a_draft_saved_while_the_course_is_published_goes_out_in_order(empty):
    assert SM.put(empty, [("vd.a", K, 5)]).status == 200
    with meanwhile(journal_repo, "put_grade", lambda: publish(empty)) as other:
        r = SM.put(empty, [("vd.a", K, 6)])
    assert r.status == other[0].status == 200
    now = SM.cell(empty, "vd.a", K)
    assert (now["score"], now["status"]) == (6, "published")
    (kind, old, new), (_, _, before) = last_events(empty, "vd.a")
    assert kind == "publish" and old == before and json.loads(new) == {"score": "6.00", "status": "published"}, "the ledger tells the same story"


def test_a_publication_takes_only_the_drafts_it_checked(empty):
    """A draft written between the publication's checks and its write stays a draft (SEC-MRG-A: it may hold a work that
    is not returned yet)."""
    assert SM.put(empty, [("vd.a", K, 5)]).status == 200
    with meanwhile(statements, "guard", lambda: SM.put(empty, [("vd.b", K, 4)])) as other:
        r = publish(empty)
    assert r.status == other[0].status == 200
    assert (SM.cell(empty, "vd.a", K)["status"], SM.cell(empty, "vd.b", K)["status"]) == ("published", "draft")


def test_a_submitted_statement_takes_no_draft(empty):
    assert SM.put(empty, [("vd.a", "İmtahan", 40), ("vd.b", "İmtahan", 30), ("vd.c", "İmtahan", 30)]).status == 200
    assert publish(empty).status == 200
    with meanwhile(journal_repo, "put_grade", lambda: SM.submit(empty)) as other:
        r = SM.put(empty, [("vd.a", K, 6)])
    sheet = q("SELECT id, status FROM grade_statements WHERE course_id=? AND group_id=?", (empty["course"], empty["ga"]))
    submitted = bool(sheet) and sheet[-1]["status"] == "submitted"
    cell = SM.cell(empty, "vd.a", K)
    if submitted:                                   # the next test writes in this group again
        assert empty["office"].post(f"/api/journal/statements/{sheet[-1]['id']}/return", {"note": "Yenidən yoxlayın"}).status == 200
    assert not (submitted and cell), (r.status, other[0].status, cell)


def test_one_change_of_a_published_score_sent_twice_is_one_change(empty):
    assert SM.put(empty, [("vd.a", K, 5)]).status == 200 and publish(empty).status == 200

    def changes():
        return q("SELECT COUNT(*) n FROM grade_changes WHERE course_id=?", (empty["course"],))[0]["n"]
    had = changes()
    with meanwhile(journal_repo, "put_grade", lambda: SM.put(empty, [("vd.a", K, 7)], REASON)) as other:
        r = SM.put(empty, [("vd.a", K, 7)], REASON)
    assert r.status == other[0].status == 200 and changes() == had + 1


def test_a_student_who_leaves_before_the_save_is_an_answer_not_an_error(empty):
    uid = empty["ids"]["vd.c"]
    try:
        with meanwhile(journal_repo, "begin", lambda: run("UPDATE users SET status='inactive' WHERE id=?", (uid,)), before_lock=True):
            r = SM.put(empty, [("vd.c", K, 5)])
    finally:
        run("UPDATE users SET status='active' WHERE id=?", (uid,))
    assert r.status == 400 and r.json["cells"][0]["student_id"] == uid, r.text


def lesson_today(w, minute: int) -> int:
    lec = q("SELECT unit_id FROM lessons WHERE id=?", (w["lessons"][0],))[0]["unit_id"]
    today = store.now().date().isoformat()
    return run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
               "VALUES(?,?,?,?,'Mühazirə',?,?,2,?,?)", (w["course"], today, f"08:{minute:02d}", f"09:{minute:02d}", lec, w["teacher"].user["id"],
                                                        today, f"08:{minute:02d}"))


def marks(lid: int) -> dict[int, str]:
    return {x["user_id"]: x["status"] for x in q("SELECT user_id, status FROM attendance WHERE lesson_id=?", (lid,))}


def test_a_lesson_s_first_list_is_saved_once(empty):
    """«Everyone else was here» of a second page never turns the first page's absence into a presence."""
    a, b, lid = empty["ids"]["vd.a"], empty["ids"]["vd.b"], lesson_today(empty, 1)

    def absent(uid):
        return empty["teacher"].put(f"/api/journal/lessons/{lid}/attendance", {"marks": {str(uid): "absent"}, "all_present": 3})
    with meanwhile(journal_repo, "write_marks", lambda: absent(b)) as other:
        r = absent(a)
    assert statuses(r, other) == [200, 400]
    kept = a if r.status == 200 else b
    assert marks(lid) == {uid: "absent" if uid == kept else "present" for uid in empty["ids"].values()}


def test_an_approved_excuse_is_not_overwritten_by_a_mark(empty):
    a, lid = empty["ids"]["vd.a"], lesson_today(empty, 2)
    url = f"/api/journal/lessons/{lid}/attendance"
    assert empty["teacher"].put(url, {"marks": {str(a): "absent"}, "all_present": 3}).status == 200

    def excuse():                                   # the effect of the approved request (r_services runs it in its own commit)
        c = store.connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            got = journal.excuse(c, empty["office"].user["id"], 1, a, [lid])
            c.commit()
            return got
        finally:
            c.close()
    with meanwhile(journal_repo, "write_marks", excuse) as other:
        r = empty["teacher"].put(url, {"marks": {str(a): "late"}})
    # the mark first: the absence is corrected and there is nothing to excuse; the excuse first: the mark leaves it alone
    assert r.status == 200 and marks(lid)[a] == ("excused" if other[0] else "late"), (other, marks(lid))


def test_two_corrections_of_an_opening_balance_are_both_kept(empty, department_head):
    head, a = department_head(empty["course"]), empty["ids"]["vd.a"]
    oid = run("INSERT INTO attendance_opening(student_id,course_id,term_id,held_hours,unexcused_hours,excused_hours,as_of,created_at,updated_at) "
              "VALUES(?,?,?,20,4,4,'2026-09-20','x','x')", (a, empty["course"], empty["term"]["id"]))

    def correct(**hours):
        return head.put(f"/api/journal/openings/{oid}", {**hours, "reason": "Köhnə sistemin kağız jurnalı"})
    with meanwhile(journal_repo, "update_opening", lambda: correct(excused_hours=2)) as other:
        r = correct(unexcused_hours=6)
    row = q("SELECT unexcused_hours u, excused_hours e FROM attendance_opening WHERE id=?", (oid,))[0]
    SM.behind("DELETE FROM attendance_opening WHERE id=?", (oid,), "attendance_opening")
    assert r.status == other[0].status == 200, (r.text, other[0].text)
    assert row == {"u": 6, "e": 2}


# ---------------------------------------------------------------- the syllabus (9, 25)
def test_two_pages_saving_one_syllabus_do_not_bury_each_other(teacher, course, first):
    assert save(teacher, course, first).status == 200

    def version():
        return q("SELECT MAX(version) v FROM syllabus_versions WHERE course_id=?", (course,))[0]["v"]
    base = version()
    with meanwhile(syllabus_repo, "add_version", lambda: save(teacher, course, {**first, "summary": "İki"}, base)) as other:
        r = save(teacher, course, {**first, "summary": "Bir"}, base)
    assert statuses(r, other) == [200, 409] and version() == base + 1, (r.text[:200], other[0].text[:200])


def test_a_course_given_to_another_head_is_not_saved_by_the_former_one(teacher, course, first):
    other_head = q("SELECT id FROM users WHERE role='teacher' AND id<>? LIMIT 1", (teacher.user["id"],))[0]["id"]
    try:
        with meanwhile(syllabus_repo, "lock", lambda: run("UPDATE courses SET teacher_id=? WHERE id=?", (other_head, course)), before_lock=True):
            r = save(teacher, course, first)
    finally:
        run("UPDATE courses SET teacher_id=? WHERE id=?", (teacher.user["id"], course))
    assert r.status in (403, 404), r.text[:200]


def test_the_drafts_of_two_terms_asked_at_once_are_both_queued(admin, teacher, registrar):
    term = q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    later = q("SELECT id FROM academic_terms WHERE id<>? ORDER BY teaching_start DESC LIMIT 1", (term,))[0]["id"]
    ids = [admin.post("/api/directory/courses", {"code": f"RQ-{t}", "name": "Növbə sınağı", "credits": 5, "term_id": t,
                                                 "teacher_id": teacher.user["id"]}).json["id"] for t in (term, later)]
    run("DELETE FROM settings WHERE key IN (?,?)", (syllabus.DRAFT_QUEUE, syllabus.DRAFT_BATCHES))
    with meanwhile(syllabus, "set_setting", lambda: registrar.post("/api/syllabi/drafts", {"term": later})) as other:
        r = registrar.post("/api/syllabi/drafts", {"term": term})
    assert r.status == other[0].status == 200, (r.text, other[0].text)
    c = store.connect()
    try:
        queue, batches = store.setting(c, syllabus.DRAFT_QUEUE, []), store.setting(c, syllabus.DRAFT_BATCHES, [])
    finally:
        c.close()
    assert set(ids) <= set(queue) and len(queue) == r.json["queued"] + other[0].json["queued"]
    assert sorted(b["term"] for b in batches) == sorted((term, later))


# ---------------------------------------------------------------- exams and their questions (13)
def test_an_exam_opened_twice_is_opened_once_in_its_log(exams):
    eid = make_exam(exams)
    with meanwhile(exam_repo, "set_exam", lambda: exams["teacher"].post(f"/api/exams/{eid}/open")) as other:
        r = exams["teacher"].post(f"/api/exams/{eid}/open")
    assert statuses(r, other) == [200, 400], (r.text[:200], other[0].text[:200])
    assert len(q("SELECT 1 FROM exam_events WHERE exam_id=? AND kind='exam.opened'", (eid,))) == 1
    assert exams["teacher"].post(f"/api/exams/{eid}/close").status == 200


@pytest.mark.parametrize("send", [lambda t, qid: t.put(f"/api/questions/{qid}", {"text": "Başqa sual: ?"}),
                                  lambda t, qid: t.delete(f"/api/questions/{qid}")], ids=["changed", "deleted"])
def test_an_open_exam_s_question_is_neither_changed_nor_deleted(exams, send, monkeypatch):
    """The exam opens right after the check: the question's change is written before the opening or refused, never after."""
    eid = make_exam(exams)
    qid = q("SELECT id FROM questions WHERE course_id=? AND purpose='exam' ORDER BY id DESC LIMIT 1", (exams["course"],))[0]["id"]
    free = r_learning._exam_question_free
    monkeypatch.setattr(r_learning, "_checked", lambda: None, raising=False)
    monkeypatch.setattr(r_learning, "_exam_question_free", lambda c, x: (free(c, x), r_learning._checked()))
    with meanwhile(r_learning, "_checked", lambda: exams["teacher"].post(f"/api/exams/{eid}/open")) as other:
        r = send(exams["teacher"], qid)
    assert r.status == other[0].status == 200, (r.text, other[0].text)
    log = [x["action"] for x in q("SELECT action FROM audit WHERE action IN ('exam_opened','exam_question_changed','exam_question_deleted') "
                                  "ORDER BY id DESC LIMIT 2")]
    assert log[0] == "exam_opened", f"the question changed while its exam was open: {log}"
    assert exams["teacher"].post(f"/api/exams/{eid}/close").status == 200


def test_two_edits_of_a_question_never_leave_an_answer_outside_its_options(teacher):
    qid = run("INSERT INTO questions(course_id,qtype,text,options,answer,unit,explanation,difficulty,topic,status,created_at) "
              "VALUES(1,'mcq','Yarış sualı?','[\"a\",\"b\",\"c\",\"d\"]','0','','izah','Asan','Om','draft','x')")
    with meanwhile(r_learning, "_check_answer", lambda: teacher.put(f"/api/questions/{qid}", {"options": ["a", "b"]})) as other:
        r = teacher.put(f"/api/questions/{qid}", {"answer": 3})
    got = q("SELECT options, answer FROM questions WHERE id=?", (qid,))[0]
    assert json.loads(got["answer"]) < len(json.loads(got["options"])), got
    assert statuses(r, other) == [200, 400]


# ---------------------------------------------------------------- Radar's support plans (14)
@pytest.fixture
def murad(app_db):
    c = app_db.client()
    assert c.post("/api/auth/demo", {"role": "student", "user": "murad"}).status == 200
    c.user = q("SELECT id FROM users WHERE username='murad'")[0]
    run("DELETE FROM interventions WHERE student_id=?", (c.user["id"],))
    return c


@pytest.fixture
def plan(teacher, murad):
    assert teacher.post(f"/api/radar/student/{murad.user['id']}/plan", {"course_id": 1, "kind": "plan", "note": "a"}).status == 200
    got = murad.get("/api/student/plans").json["items"][0]
    assert len(got["plan"]["steps"]) > 2
    return got


def test_one_support_plan_sent_twice_is_one_plan(teacher, murad):
    def send():
        return teacher.post(f"/api/radar/student/{murad.user['id']}/plan", {"course_id": 1, "kind": "plan", "note": "a"})
    with meanwhile(radar, "dump", send) as other:
        r = send()
    assert statuses(r, other) == [200, 409], (r.text[:200], other[0].text[:200])
    assert len(q("SELECT 1 FROM interventions WHERE student_id=? AND status='open'", (murad.user["id"],))) == 1


def test_two_steps_ticked_at_once_are_both_kept(murad, plan):
    def tick(i):
        return murad.post(f"/api/student/plans/{plan['id']}/steps", {"index": i, "done": True})
    with meanwhile(radar, "dump", lambda: tick(1)) as other:
        r = tick(0)
    assert r.status == other[0].status == 200
    assert [s["done"] for s in murad.get(f"/api/student/plans/{plan['id']}").json["plan"]["steps"][:2]] == [True, True]


def test_a_plan_is_closed_once(teacher, murad, plan):
    def close(status):
        return teacher.post(f"/api/interventions/{plan['id']}/status", {"status": status})
    with meanwhile(r_radar, "iso", lambda: close("cancelled")) as other:
        r = close("completed")
    assert statuses(r, other) == [200, 409]


def test_two_pages_that_find_a_plan_done_tell_its_author_once(teacher, murad, plan):
    done = {**plan["plan"], "steps": [{**s, "done": True} for s in plan["plan"]["steps"]]}
    run("UPDATE interventions SET plan=? WHERE id=?", (json.dumps(done), plan["id"]))
    told = notices(teacher.user["id"], "%tamamladı%")
    with meanwhile(r_radar, "iso", lambda: murad.get(f"/api/student/plans/{plan['id']}")) as other:
        r = murad.get(f"/api/student/plans/{plan['id']}")
    assert r.json["status"] == other[0].json["status"] == "completed"
    assert notices(teacher.user["id"], "%tamamladı%") == told + 1


@pytest.fixture
def two_plans(app_db, murad) -> list[int]:
    """Two open plans of one student in two courses (the newest first, as the pages list them); a finished test ticks the
    first step of each, so a page that shows them has something to write for both."""
    office, uid, ids = app_db.client("office"), murad.user["id"], []
    for x in q("SELECT MIN(z.id) quiz, z.course_id FROM quizzes z JOIN enrollments e ON e.course_id=z.course_id WHERE e.user_id=? AND z.published=1 "
               "GROUP BY z.course_id ORDER BY z.course_id", (uid,)):
        if len(ids) < 2 and office.post(f"/api/radar/student/{uid}/plan", {"course_id": x["course_id"], "kind": "plan", "note": "a"}).status == 200:
            pid, plan = (lambda r: (r["id"], json.loads(r["plan"])))(q("SELECT id, plan FROM interventions WHERE student_id=? ORDER BY id DESC LIMIT 1", (uid,))[0])
            plan["steps"] = [{"kind": k, "title": k, "topic": f"T{i}", "done": False} for i, k in enumerate(("quiz", "read", "read"))]
            run("UPDATE interventions SET plan=? WHERE id=?", (json.dumps(plan), pid))
            at = store.iso(store.now() + timedelta(seconds=1))
            run("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at,finished_at) VALUES(?,?,'{}','[]',1,1,?,?)",
                (x["quiz"], uid, at, at))
            ids.append(pid)
    assert len(ids) == 2
    return ids[::-1]


def steps_done(pid: int) -> list[bool]:
    return [s["done"] for s in json.loads(q("SELECT plan FROM interventions WHERE id=?", (pid,))[0]["plan"])["steps"]]


@pytest.mark.parametrize("page", ["the student's list", "Radar"])
def test_a_step_ticked_while_a_page_reads_two_plans_is_kept_in_either(app_db, murad, two_plans, page):
    """The page writes both plans, the second one inside the transaction the first one opened."""
    def tick():
        return [murad.post(f"/api/student/plans/{pid}/steps", {"index": 1, "done": True}).status for pid in two_plans]
    with meanwhile(r_radar, "iv_out", tick, before_lock=True) as other:
        r = murad.get("/api/student/plans") if page != "Radar" else app_db.client("office").get(f"/api/radar/student/{murad.user['id']}")
    assert r.status == 200 and other[0] == [200, 200]
    assert [steps_done(pid) for pid in two_plans] == [[True, True, False]] * 2, "the test's step ticked itself, the student's is kept"


def test_two_pages_that_find_two_plans_done_tell_their_author_once_each(app_db, murad, two_plans):
    author = q("SELECT created_by FROM interventions WHERE id=?", (two_plans[0],))[0]["created_by"]
    for pid in two_plans:
        plan = json.loads(q("SELECT plan FROM interventions WHERE id=?", (pid,))[0]["plan"])
        run("UPDATE interventions SET plan=? WHERE id=?", (json.dumps({**plan, "steps": [{**s, "done": True} for s in plan["steps"]]}), pid))
    told = notices(author, "%tamamladı%")
    with meanwhile(r_radar, "iv_out", lambda: murad.get("/api/student/plans"), before_lock=True) as other:
        r = murad.get("/api/student/plans")
    assert {x["status"] for page in (r, other[0]) for x in page.json["items"]} == {"completed"}
    assert notices(author, "%tamamladı%") == told + 2


def test_a_plan_erased_while_a_page_reads_it_is_no_error(murad, two_plans):
    with meanwhile(r_radar, "iv_out", lambda: run("DELETE FROM interventions WHERE id=?", (two_plans[1],)), before_lock=True):
        assert murad.get("/api/student/plans").status == 200


# ---------------------------------------------------------------- tests (22) and their attempt limit
@pytest.fixture
def quiz(student):
    """A test of the student's with one attempt, 15 minutes, and the right answers."""
    qz = q("SELECT q.id, q.question_ids FROM quizzes q JOIN enrollments e ON e.course_id=q.course_id WHERE e.user_id=? AND q.published=1 LIMIT 1",
           (student.user["id"],))[0]
    run("UPDATE quizzes SET attempts=1, time_limit=15 WHERE id=?", (qz["id"],))
    run("DELETE FROM attempts WHERE quiz_id=? AND user_id=?", (qz["id"], student.user["id"]))
    right = {str(i): json.loads(q("SELECT answer FROM questions WHERE id=?", (i,))[0]["answer"]) for i in json.loads(qz["question_ids"])}
    return {"id": qz["id"], "right": right, "start": lambda who=student: who.post(f"/api/quizzes/{qz['id']}/start"),
            "row": lambda: next(x for x in student.get("/api/quizzes").json if x["id"] == qz["id"]),
            "submit": lambda aid, answers: student.post(f"/api/attempts/{aid}/submit", {"answers": answers}),
            "keep": lambda aid, answers: student.put(f"/api/attempts/{aid}/answers", {"answers": answers})}


def started(aid: int, **ago):
    run("UPDATE attempts SET started_at=? WHERE id=?", (store.iso(store.now() - timedelta(**ago)), aid))


def finish_overdue() -> str:
    """One run of the job quiz.finish."""
    c = store.connect()
    try:
        done = periodic.quiz_finish(c)
        c.commit()
        return done
    finally:
        c.close()


def test_an_attempt_submitted_twice_is_graded_once(quiz):
    aid = quiz["start"]().json["attempt_id"]
    had = q("SELECT COUNT(*) n FROM audit WHERE action='quiz_submit'")[0]["n"]
    with meanwhile(engine, "grade", lambda: quiz["submit"](aid, {})) as other:
        r = quiz["submit"](aid, quiz["right"])
    assert r.json["percent"] == other[0].json["percent"], "both pages show the result that counts"
    assert q("SELECT COUNT(*) n FROM audit WHERE action='quiz_submit'")[0]["n"] == had + 1


def test_a_test_started_twice_is_one_attempt(quiz, student):
    with meanwhile(r_learning, "iso", quiz["start"]) as other:
        r = quiz["start"]()
    assert r.status == other[0].status == 200 and r.json["attempt_id"] == other[0].json["attempt_id"]
    assert len(q("SELECT 1 FROM attempts WHERE quiz_id=? AND user_id=?", (quiz["id"], student.user["id"]))) == 1


def test_the_answers_shown_after_the_only_attempt_are_no_help_for_a_second_one(quiz):
    one, two = quiz["start"]().json, quiz["start"]().json
    shown = quiz["submit"](one["attempt_id"], {}).json
    assert shown["percent"] == 0 and all(d["answer"] for d in shown["details"])
    assert quiz["submit"](two["attempt_id"], quiz["right"]).json["percent"] == 0, "the second page is the same attempt"
    assert quiz["start"]().status == 409 and quiz["row"]()["best"] == 0


def test_a_student_whose_browser_closed_goes_on_with_the_same_attempt(app_db, quiz, student):
    one = quiz["start"]().json
    run("UPDATE attempts SET started_at=? WHERE id=?", (store.iso(store.now() - timedelta(minutes=10)), one["attempt_id"]))
    row = quiz["row"]()
    assert (row["open"], row["used"], row["can_start"]) == (one["attempt_id"], 1, True)
    again = quiz["start"](app_db.client("student")).json                         # another sign-in, the same person
    assert (again["attempt_id"], again["questions"]) == (one["attempt_id"], one["questions"])
    left = store.datetime.fromisoformat(again["deadline"]) - store.now()
    assert timedelta(minutes=4) < left <= timedelta(minutes=5), "the time goes on from the first start"
    assert quiz["submit"](one["attempt_id"], quiz["right"]).json["percent"] == 100


def test_two_pages_of_one_attempt_share_its_answers(app_db, quiz):
    """C3: the page left open without an answer submits first when the time ends; the other page's answers are graded."""
    laptop, phone = quiz["start"]().json, quiz["start"](app_db.client("student")).json
    assert laptop["answers"] == phone["answers"] == {}
    assert quiz["keep"](laptop["attempt_id"], quiz["right"]).json == {"saved": True}
    assert quiz["start"]().json["answers"] == quiz["right"], "a page opened now goes on with them"
    assert [quiz["submit"](x["attempt_id"], {}).json["percent"] for x in (phone, laptop)] == [100, 100]


def test_answers_kept_by_two_pages_at_once_are_all_kept(quiz):
    aid, (first, *rest) = quiz["start"]().json["attempt_id"], quiz["right"]
    with meanwhile(r_learning, "_answers", lambda: quiz["keep"](aid, {first: quiz["right"][first]})) as other:
        r = quiz["keep"](aid, {k: quiz["right"][k] for k in rest})
    assert r.status == other[0].status == 200 and quiz["start"]().json["answers"] == quiz["right"]


def test_an_answer_is_in_the_submission_or_refused(quiz):
    aid, first = quiz["start"]().json["attempt_id"], next(iter(quiz["right"]))
    with meanwhile(engine, "grade", lambda: quiz["keep"](aid, {first: quiz["right"][first]})) as other:
        r = quiz["submit"](aid, {k: v for k, v in quiz["right"].items() if k != first})
    given = next(d["given"] for d in r.json["details"] if d["qid"] == int(first))
    assert (other[0].status, given) == (409, "—"), "never told it is saved and then lost"


def test_kept_answers_are_the_test_s_own_and_the_student_s_own(app_db, quiz, student):
    aid, first = quiz["start"]().json["attempt_id"], next(iter(quiz["right"]))
    assert quiz["keep"](aid, {first: quiz["right"][first], "999999": 1}).status == 200
    assert quiz["start"]().json["answers"] == {first: quiz["right"][first]}
    for bad in ([1], {"a": 1}, "x" * 2001):
        assert quiz["keep"](aid, {first: bad}).status == 400
    assert quiz["keep"](aid, {first: None}).status == 200 and quiz["start"]().json["answers"] == {}
    other = app_db.client()
    assert other.post("/api/auth/demo", {"role": "student", "user": q("SELECT username FROM users WHERE role='student' AND id<>? LIMIT 1",
                                                                      (student.user["id"],))[0]["username"]}).status == 200
    alien, missing = (other.put(f"/api/attempts/{x}/answers", {"answers": {first: 0}}) for x in (aid, 999999))
    assert alien.status == missing.status == 404 and alien.text == missing.text


def test_a_test_reopened_inside_the_grace_still_sends_its_answers(quiz):
    """C2: the browser closed before the end and opened again within QUIZ_GRACE after it: the page gets the attempt, no
    time left and its answers, and submits."""
    aid = quiz["start"]().json["attempt_id"]
    assert quiz["keep"](aid, quiz["right"]).status == 200
    started(aid, minutes=16)
    row, again = quiz["row"](), quiz["start"]()
    assert (row["open"], row["can_start"]) == (aid, True) and again.status == 200, again.text
    assert (again.json["attempt_id"], again.json["remaining_s"], again.json["answers"]) == (aid, 0, quiz["right"])
    assert quiz["submit"](aid, {}).json["percent"] == 100


def test_an_attempt_nobody_submitted_ends_with_its_time(quiz, teacher):
    """C2: graded with the answers it kept: the student gets a result and the teacher sees the attempt."""
    def results():
        return teacher.get(f"/api/quizzes/{quiz['id']}/results").json["attempts"]
    run("UPDATE courses SET teacher_id=? WHERE id=(SELECT course_id FROM quizzes WHERE id=?)", (teacher.user["id"], quiz["id"]))
    aid, had = quiz["start"]().json["attempt_id"], results()
    assert quiz["keep"](aid, quiz["right"]).status == 200
    finish_overdue()
    assert quiz["row"]()["open"] == aid, "an attempt still in its time goes on"
    started(aid, minutes=18)
    row = quiz["row"]()
    assert (row["open"], row["used"], row["can_start"], row["best"], row["last_attempt"]) == (None, 1, False, None, None)
    assert quiz["start"]().status == 409 and quiz["keep"](aid, {next(iter(quiz["right"])): None}).status == 409
    finish_overdue()
    row = quiz["row"]()
    assert (row["used"], row["can_start"], row["best"], row["last_attempt"]) == (1, False, 100, aid) and results() == had + 1
    a = q("SELECT started_at, finished_at FROM attempts WHERE id=?", (aid,))[0]
    assert store.datetime.fromisoformat(a["finished_at"]) - store.datetime.fromisoformat(a["started_at"]) == timedelta(minutes=15)
    assert "vaxt bitib" in q("SELECT detail FROM audit WHERE action='quiz_submit' ORDER BY id DESC LIMIT 1")[0]["detail"]


def test_a_late_submission_grades_what_was_kept_in_time(quiz):
    aid, (first, *_) = quiz["start"]().json["attempt_id"], quiz["right"]
    assert quiz["keep"](aid, {first: quiz["right"][first]}).status == 200
    started(aid, minutes=18)
    got = quiz["submit"](aid, quiz["right"]).json
    assert got["score"] == 1 and [d["qid"] for d in got["details"] if d["given"] != "—"] == [int(first)]


def test_a_question_deleted_from_a_test_does_not_stop_the_job(quiz):
    aid = quiz["start"]().json["attempt_id"]
    broken = run("INSERT INTO quizzes(course_id,title,kind,question_ids,time_limit,attempts,published,created_at) "
                 "VALUES(1,'Sualı silinmiş','practice','[999999]',5,1,0,'x')")
    bad = run("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at) VALUES(?,1,'{}','[]',0,1,'2026-10-01T10:00:00')", (broken,))
    started(aid, minutes=18)
    try:
        finish_overdue()
        assert quiz["row"]()["last_attempt"] == aid
    finally:
        run("DELETE FROM attempts WHERE id=?", (bad,))
        run("DELETE FROM quizzes WHERE id=?", (broken,))


# ---------------------------------------------------------------- availability grids (10) and what the dean's office looked at
@pytest.fixture
def grid(app_db, grids):
    """The demo teacher's grid page: ``put(days)`` sends a grid above the cap, which waits for the dean's office."""
    me, t, dean = grids["rauf"], app_db.client("teacher"), app_db.client("office")
    run("DELETE FROM tt_availability_status WHERE teacher_id=?", (me,))
    run("DELETE FROM tt_availability WHERE subject_type='teacher' AND subject_id=?", (me,))
    url = f"{B}/teachers/{me}/availability"
    return {"put": lambda *days: t.put(url, {"cells": [{"weekday": d, "period": p, "level": "unavailable"} for d in days for p in range(1, 6)]}),
            "seen": lambda: dean.get(url).json, "decide": lambda **body: dean.post(f"{url}/decide", {"approve": True, **body})}


def waiting_days(got: dict) -> set[int]:
    return {c["weekday"] for c in got["status"]["pending"] or []}


def test_a_grid_changed_while_the_office_approves_it_still_waits(grid):
    assert grid["put"](4, 5, 6).json["status"] == "pending"
    stamp = grid["seen"]().get("stamp")
    with meanwhile(slots_repo, "replace_availability", lambda: grid["put"](1, 2, 3)) as other:
        r = grid["decide"](stamp=stamp)
    assert r.status == other[0].status == 200
    now = grid["seen"]()
    assert waiting_days(now) == {1, 2, 3} and now["status"]["waiting"], "the teacher's newer grid is not lost"
    assert {c["weekday"] for c in now["cells"]} == {4, 5, 6}


def test_the_office_decides_only_the_grid_it_looked_at(grid):
    assert grid["put"](4, 5, 6).json["status"] == "pending"
    looked = grid["seen"]()
    assert grid["put"](1, 2, 3).json["status"] == "pending"                      # within the same second
    r = grid["decide"](stamp=looked["stamp"])
    assert r.status == 409 and r.json["code"] == "grid_changed", r.text
    assert grid["decide"](stamp=looked["stamp"], approve=False, note="Səhər saatları lazımdır").status == 409, "a return names its grid too"
    r = grid["decide"]()
    assert r.status == 400 and "stamp" in r.text, "a caller that names no grid decides nothing"
    now = grid["seen"]()
    assert waiting_days(now) == {1, 2, 3} and not now["cells"] and not now["status"]["approved_at"]
    assert grid["decide"](stamp=now["stamp"]).status == 200
    done = grid["seen"]()
    assert {c["weekday"] for c in done["cells"]} == {1, 2, 3} and done["status"]["approved_at"]


def test_a_confirmed_grid_changed_below_the_cap_has_another_stamp(app_db, grid, grids):
    """A change below the cap leaves the confirmation as it was: only the grid itself tells the two apart."""
    t, url = app_db.client("teacher"), f"{B}/teachers/{grids['rauf']}/availability"
    assert t.put(url, {"cells": [{"weekday": 1, "period": 1, "level": "unavailable"}]}).json["status"] == "saved"
    assert t.post(f"{url}/confirm", {}).status == 200
    looked = grid["seen"]()
    assert looked["status"]["waiting"]
    assert t.put(url, {"cells": [{"weekday": 2, "period": 1, "level": "unavailable"}]}).json["status"] == "saved"
    assert grid["decide"](stamp=looked["stamp"]).status == 409
    assert grid["decide"](stamp=grid["seen"]()["stamp"]).status == 200
