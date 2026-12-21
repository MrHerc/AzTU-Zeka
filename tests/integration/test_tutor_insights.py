"""The course's anonymous tutor insights (Task 51, batch D: T-30; SA-T09, SA-T24, SA-T30).

A course's teachers and the staff whose scope covers it read how the tutor was used: questions per week, topics, the
stems no material answered and the practice questions most got wrong (five students each), ratings, the assignments that
limited answers to hints (the teacher's own students only) and the refused questions. Never a name, an id of a student
or a question's text; fewer than five students asking: only that. Today is not counted. Anyone else, another course and a
missing one answer the same 404.
"""
from datetime import timedelta

import pytest

from tests.integration.classfix import assignment, build_class, q, run, student as student_as, uid
from zeka.legacy import store

TRANSISTOR = "Tranzistorlu gücləndirici necə işləyir?"


def yesterday():
    """Move the events and ratings written today to yesterday: the page counts whole days only (SA-T30)."""
    start = store.iso(store.now().replace(hour=0, minute=0, second=0, microsecond=0))
    day = store.iso(store.now() - timedelta(days=1))
    run("UPDATE ai_events SET at=? WHERE at>=?", (day, start))


def insights(client, course, **kw):
    r = client.get(f"/api/courses/{course}/tutor/insights", **kw)
    assert r.status == 200, r.text
    return r.json


def event(course, user, kind, days=1, **kw):
    run("INSERT INTO ai_events(at,course_id,user_id,kind,topic,terms,ref,flag) VALUES(?,?,?,?,?,?,?,?)",
        (store.iso(store.now() - timedelta(days=days)), course, user, kind, kw.get("topic"), kw.get("terms"), kw.get("ref"), kw.get("flag")))


@pytest.fixture(scope="module")
def cls(app_db):
    """A course without material (every question is «no source»), its three classfix students and five more of İT-25-1."""
    k = build_class(app_db, "AI-301")
    g1 = k["groups"][0]
    extra = [r["username"] for r in q("SELECT username FROM users WHERE role='student' AND group_id=? AND username LIKE 's0%' "
                                       "ORDER BY id LIMIT 5", (g1,))]
    for name in extra:
        run("INSERT INTO enrollments(user_id,course_id) VALUES(?,?)", (uid(name), k["course"]))
    k["names"] = ["aysel", "s002", "s003", *extra]
    k["students"] = [k["s1"], k["s2"], k["s3"], *[student_as(app_db, n) for n in extra]]
    return k


def test_fewer_than_five_students_show_only_that_and_five_show_the_counts(cls):
    lead, cid, ss = cls["lead"], cls["course"], cls["students"]
    for s in ss[:4]:
        r = s.post(f"/api/tutor/{cid}/ask", {"message": TRANSISTOR, "mode": "explain"})
        assert r.status == 200 and r.json["answer"]["meta"].get("no_source"), r.text
    yesterday()
    few = insights(lead, cid)
    assert few["few"] is True and few["k"] == 5
    assert not {"weekly", "top_topics", "no_source", "positive_rate", "questions_total", "hints"} & set(few), few
    # the fifth student asks something else: the page opens, the transistor's four students stay below the threshold
    assert ss[4].post(f"/api/tutor/{cid}/ask", {"message": "Lazer şüası necə yaranır?", "mode": "explain"}).status == 200
    yesterday()
    five = insights(lead, cid)
    assert five["few"] is False and five["students"] == 5 and five["questions_total"] == 5 and five["no_source_rate"] == 100.0
    assert five["no_source"] == [], five["no_source"]
    assert ss[5].post(f"/api/tutor/{cid}/ask", {"message": TRANSISTOR, "mode": "explain"}).status == 200
    yesterday()
    six = insights(lead, cid)
    group = next(g for g in six["no_source"] if "tranzistor" in g["terms"])
    assert group["students"] == 5 and group["questions"] == 5 and sum(six["weekly"]) == 6


def test_today_s_questions_and_the_teacher_s_own_trials_are_not_counted(cls):
    lead, cid = cls["lead"], cls["course"]
    before = insights(lead, cid)["questions_total"]
    assert cls["students"][0].post(f"/api/tutor/{cid}/ask", {"message": TRANSISTOR, "mode": "explain"}).status == 200
    assert lead.post(f"/api/tutor/{cid}/ask", {"message": TRANSISTOR, "mode": "explain"}).status == 200
    assert insights(lead, cid)["questions_total"] == before, "SA-T30: today's question is not on the page yet"
    yesterday()
    assert insights(lead, cid)["questions_total"] == before + 1, "F4: the teacher's own trial never counts"


def test_a_rating_share_needs_five_raters(cls):
    lead, cid = cls["lead"], cls["course"]

    def rate(s, value):
        mid = next(m["id"] for m in reversed(s.get(f"/api/tutor/{cid}/history").json["messages"]) if m["role"] == "assistant")
        assert s.post(f"/api/messages/{mid}/rate", {"rating": value}).status == 200

    for s in cls["students"][:4]:
        rate(s, 1)
    yesterday()
    assert insights(lead, cid)["positive_rate"] is None
    rate(cls["students"][4], -1)
    yesterday()
    out = insights(lead, cid)
    assert out["positive_rate"] == 80 and out["ratings"] == 5


def test_no_name_id_or_question_text_reaches_the_page(cls):
    out = cls["lead"].get(f"/api/courses/{cls['course']}/tutor/insights")
    people = q(f"SELECT id, full_name, username FROM users WHERE username IN ({','.join('?' * len(cls['names']))})", tuple(cls["names"]))  # noqa: S608
    for p in people:
        assert p["full_name"] not in out.text and f'"{p["username"]}"' not in out.text
    assert TRANSISTOR not in out.text and "Tranzistorlu" not in out.text and "Lazer şüası" not in out.text
    assert "user_id" not in out.text and "student_id" not in out.text


def test_hints_only_assignments_count_the_teacher_s_own_students_only(cls, department_head):
    """SA-T24: a row when the assignment has five students in the teacher's scope and five of them asked; a teacher of
    another group sees no row; a three-student assignment is only in the total; a department head sees the total."""
    lead, ta, tb, cid = cls["lead"], cls["ta"], cls["tb"], cls["course"]
    g1 = cls["groups"][0]
    big = assignment(lead, cid, title="Tranzistor kaskadı", targets=[{"group_id": g1}])["id"]
    small = assignment(lead, cid, title="Kiçik hesabat", targets=[{"group_id": g1}])["id"]
    g1_students = [s.user["id"] for s in cls["students"] if q("SELECT group_id FROM users WHERE id=?", (s.user["id"],))[0]["group_id"] == g1]
    assert len(g1_students) >= 5, g1_students
    for u in g1_students[:5]:
        event(cid, u, "assignment_hint", ref=str(big))
    for u in g1_students[:3]:
        event(cid, u, "assignment_hint", ref=str(small))
    for who in (lead, ta):
        hints = insights(who, cid)["hints"]
        assert hints["total"] == 8 and [a["title"] for a in hints["assignments"]] == ["Tranzistor kaskadı"], hints
        assert hints["assignments"][0]["students"] == 5 and hints["other"] == 3
    other = insights(tb, cid)["hints"]
    assert other["assignments"] == [] and other["other"] == 8, "the İT-25-2 teacher sees no row of İT-25-1's students"
    head = department_head(cid).get(f"/api/courses/{cid}/tutor/insights")
    assert head.status == 200 and head.json["hints"] == {"total": 8}, head.text
    assert "Tranzistor kaskadı" not in head.text and "forwarded" not in head.json


def test_misconceptions_blocked_and_the_demo_page(teacher):
    """The demo course's seeded cohort (radar_seed.tutor_events): the practice question most got wrong with option B,
    the two stems no material answered (the third, asked by three students, stays out), the refused questions and the
    open assignments' rows (the Kirchhoff work, three students, in the total only)."""
    out = insights(teacher, 1)
    assert out["few"] is False and out["students"] >= 5 and len(out["weekly"]) == 8
    m = out["misconceptions"][0]
    assert m["option"]["letter"] == "B" and m["wrong_pct"] >= 50 and m["students"] >= 5 and m["topic"] == "Zaman sabiti"
    terms = [t for g in out["no_source"] for t in g["terms"]]
    assert "tranzistor" in terms and not any("lazer" in t for t in terms), out["no_source"]
    assert out["blocked"]["exam_open"] == 4 and out["blocked"]["quiz_open"] == 0
    titles = [a["title"] for a in out["hints"]["assignments"]]
    assert "Ev tapşırığı: Üçfazalı dövrələr" in titles and "Hesablama işi: Kirxhof qanunları" not in titles
    assert out["hints"]["other"] >= 3 and out["forwarded"]["total"] >= 0
    assert insights(teacher, 1, lang="en")["misconceptions"][0]["option"]["letter"] == "B"
    assert len(insights(teacher, 1)["weekly"]) == 8
    assert len(teacher.get("/api/courses/1/tutor/insights?weeks=4").json["weekly"]) == 4
    assert len(teacher.get("/api/courses/1/tutor/insights?weeks=99").json["weekly"]) == 26
    assert teacher.get("/api/courses/1/tutor/insights?weeks=x").status == 400


def test_the_teacher_home_reads_the_summary_and_no_integrity_signal(teacher, leader):
    """T-30: the dashboard's card is the same anonymous summary; SA-T09: no hints-only, injection or assignment key."""
    home = teacher.get("/api/teacher/home")
    assert home.status == 200
    ins = next(co for co in home.json["courses"] if co["id"] == 1)["insights"]
    assert ins["few"] is False and ins["this_week"] == ins["weekly"][-1] and "gaps" not in ins and "hints" not in ins
    for key in ('"hints_only"', '"injection"', '"assignment"', "Üçfazalı dövrələr"):
        assert key not in home.text, key
    assert "insights" not in teacher.get("/api/courses/1").json, "the course page no longer carries them"
    radar = leader.get("/api/radar").json
    for s in radar.get("students", [])[:5]:
        page = leader.get(f"/api/radar/student/{s['id']}")
        assert page.status == 200 and '"hints_only"' not in page.text and '"injection"' not in page.text
    an = leader.get("/api/analytics").json
    assert next(co for co in an["courses"] if co["id"] == 1)["positive_rate"] is not None


def test_who_reads_the_insights(app_db, teacher, cls, department_head):
    """SA-T30: the course's teachers, a department head, dean's office or academic office within scope; the
    administrator, the leadership, a student, a teacher of another course and a scope outside get the missing course's 404."""
    missing = teacher.get("/api/courses/999999/tutor/insights")
    assert missing.status == 404
    other = q("SELECT id FROM courses WHERE teacher_id<>? AND id NOT IN (SELECT course_id FROM teaching_units WHERE teacher_id=?) "
              "ORDER BY id LIMIT 1", (teacher.user["id"], teacher.user["id"]))[0]["id"]
    r = teacher.get(f"/api/courses/{other}/tutor/insights")
    assert (r.status, r.body) == (missing.status, missing.body)
    for role in ("admin", "leader", "student"):
        c = app_db.client(role)
        a, b = c.get("/api/courses/1/tutor/insights"), c.get("/api/courses/999999/tutor/insights")
        assert a.status == 404 and (a.status, a.body) == (b.status, b.body), (role, a.text)
    office = app_db.client("office")
    assert office.get("/api/courses/1/tutor/insights").status == 200
    registrar = app_db.client("office")
    assert registrar.post("/api/me/role", {"role": "academic_office"}).status == 200
    assert registrar.get(f"/api/courses/{cls['course']}/tutor/insights").status == 200
    head = department_head(1)
    assert head.get("/api/courses/1/tutor/insights").status == 200
    t = store.iso(store.now())
    fac = run("INSERT INTO faculties(code,name,created_at,updated_at) VALUES('FAR','Kənar fakültə',?,?)", (t, t))
    dep = run("INSERT INTO departments(faculty_id,code,name,created_at,updated_at) VALUES(?,'FARD','Kənar kafedra',?,?)", (fac, t, t))
    far = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'FAR-1', 'Kənar fənn', teacher_id, 5, ?, term_id, 1, ?, ? FROM courses WHERE id=2", (dep, t, t))
    for c in (office, head):
        a, b = c.get(f"/api/courses/{far}/tutor/insights"), c.get("/api/courses/999999/tutor/insights")
        assert a.status == 404 and (a.status, a.body) == (b.status, b.body), a.text


def test_the_insights_write_nothing(teacher):
    """SA-T40: a read of the page changes no row of the AI tables, the chats or the audit."""
    tables = ("ai_events", "ai_usage", "messages", "audit")
    count = lambda: {t: q(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in tables}  # noqa: E731, S608
    before = count()
    assert teacher.get("/api/courses/1/tutor/insights").status == 200
    assert count() == before
