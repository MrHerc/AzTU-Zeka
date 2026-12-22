"""The tutor and academic integrity (Task 51, batch C: T-22, T-23, T-25; SA-T20, SA-T21, SA-T22, SA-T23).

An open exam of a course closes its tutor for the course's students, and an exam a student sits or is on the roster of
closes every course's tutor for them; an unfinished timed test closes its course's tutor, a graded one every course's.
The refusal is a 423 *answer* whose event stays (once an hour). A question about an open assignment gets hints only, in
any language, split over turns or not, until the due time or the return. A graded test's question is never a practice
or a check question.
"""
from datetime import timedelta

import pytest

from tests.integration.classfix import assignment, due, q, run, student as student_as
from zeka.legacy import engine, store
from zeka.modules.ai import domain as ai_domain

RC = ("Sərbəst iş: RC dövrəsinin keçid prosesi",
      "R = 10 kΩ və C = 100 µF olan RC dövrəsinin zaman sabitini hesablayın, kondensatorun dolma qrafikini çəkin və 5τ "
      "müddətində kondensatordakı gərginliyin necə dəyişdiyini izah edin.")


def ask(client, msg, mode="explain", course=1, **kw):
    return client.post(f"/api/tutor/{course}/ask", {"message": msg, "mode": mode}, **kw)


def events(uid, kind, course=None):
    extra, args = (" AND course_id=?", (course,)) if course else ("", ())
    return q(f"SELECT * FROM ai_events WHERE user_id=? AND kind=?{extra} ORDER BY id", (uid, kind, *args))  # noqa: S608


def set_limits(daily=50, course=30):
    c = store.connect()
    try:
        store.set_setting(c, "limits", {**(store.setting(c, "limits", {}) or {}), "daily_messages": daily})
        store.set_setting(c, "ai", {**(store.setting(c, "ai", {}) or {}), "course_daily": course})
        c.commit()
    finally:
        c.close()


@pytest.fixture(scope="module", autouse=True)
def _roomy_limits(app_db):
    set_limits(2000, 500)
    yield
    set_limits()


def outsider(app_db):
    """A new student of course 2 only (every demo student is in course 1), with the AI study aids' consent."""
    admin = app_db.client("admin")
    gid = q("SELECT group_id FROM users WHERE role='student' AND group_id IS NOT NULL LIMIT 1")[0]["group_id"]
    r = admin.post("/api/directory/users", {"username": "tutor.out", "full_name": "Kənar Tələbə", "role": "student", "group_id": gid,
                                            "student_no": "TUTOROUT1"})
    assert r.status == 200, r.text
    admin.post("/api/directory/courses/2/enrollments", {"user_id": r.json["id"]})
    s = student_as(app_db, "tutor.out")
    assert s.post("/api/consent", {"ai": True}).status == 200
    return s


# ---------------------------------------------------------------- T-22: an exam and a test in progress
MARK = "Gizli imtahan sualı ZXQ"


def test_an_open_exam_closes_the_tutor_for_its_students_and_every_course_for_its_roster(app_db, student, teacher):
    for i in range(3):
        run("INSERT INTO questions(course_id,qtype,text,options,answer,unit,explanation,difficulty,topic,status,purpose,created_at) "
            "VALUES(1,'numeric',?,'[]',?,'','izah','Asan','Om','approved','exam','x')", (f"{MARK} {i}: rezistorun gərginliyi?", str(i)))
    eid = teacher.post("/api/courses/1/exams", {"title": "Tutor bloku", "day": store.now().date().isoformat(), "start": "00:01",
                                                "end": "23:59", "duration_min": 60, "plan": [{"count": 3}]}).json["id"]
    assert teacher.post(f"/api/exams/{eid}/open").status == 200
    sid = student.user["id"]
    r = ask(student, "Om qanunu nədir?")
    assert r.status == 423 and r.json["code"] == "exam_open" and r.json["reason"] == "exam_open" and "İmtahan" in r.json["error"]
    assert ask(teacher, "Om qanunu nədir?").status == 200, "the course's teacher is not blocked"
    for _ in range(100):
        assert ask(student, "Om qanunu nədir?").status == 423
    assert len(events(sid, "blocked", 1)) == 1, "one event an hour, however often it is asked (SA-T22)"
    assert student.get("/api/tutor/1/history").json["blocked"] == {"reason": "exam_open"}
    other = ask(student, "Massiv nədir?", course=2)
    assert other.status == 423 and other.json["code"] == "exam_open", "on an open exam's roster: every course (SA-T21)"
    out = outsider(app_db)
    assert ask(out, "Massiv nədir?", course=2).status == 200, "a student of another course only is not touched"
    a, b = ask(out, "Om qanunu nədir?", course=1), ask(out, "Om qanunu nədir?", course=999999)
    assert (a.status, a.body) == (b.status, b.body) == (404, b.body), "an outsider learns nothing of the exam (SA-T22)"
    assert not events(out.user["id"], "blocked")
    # the exam's questions are never in the tutor's search
    assert not [h for h in engine.INDEX["questions"].search(MARK, k=20) if MARK in (h.get("text") or "")]
    hit = ask(teacher, f"{MARK} 1: rezistorun gərginliyi?").json["answer"]
    assert MARK not in hit["content"] and all(MARK not in (c.get("snippet") or "") for c in hit["cites"])
    assert teacher.post(f"/api/exams/{eid}/close").status == 200
    assert ask(student, "Om qanunu nədir?").status == 200 and ask(student, "Massiv nədir?", course=2).status == 200
    assert student.get("/api/tutor/1/history").json["blocked"] is None


def _quiz(teacher, kind, ids, minutes=20):
    r = teacher.post("/api/quizzes", {"course_id": 1, "title": f"Tutor {kind}", "kind": kind, "question_ids": ids, "time_limit": minutes,
                                      "attempts": 5})
    assert r.status == 200, r.text
    return r.json["id"]


def pool(course=1):
    return [r["id"] for r in q("SELECT id FROM questions WHERE course_id=? AND status='approved' AND purpose='practice' ORDER BY id", (course,))]


def test_an_unfinished_test_closes_its_course_s_tutor_and_a_graded_one_every_course_s(app_db, student, teacher):
    """F15, SA-T21: until the test's time and the grace are over."""
    practice = _quiz(teacher, "practice", pool()[:2])
    att = student.post(f"/api/quizzes/{practice}/start").json["attempt_id"]
    r = ask(student, "Om qanunu nədir?")
    assert r.status == 423 and r.json["code"] == "quiz_open"
    assert ask(student, "Massiv nədir?", course=2).status == 200, "a practice test closes its own course only"
    run("UPDATE attempts SET started_at=? WHERE id=?", (store.iso(store.now() - timedelta(minutes=40)), att))
    assert ask(student, "Om qanunu nədir?").status == 200, "its time is over: open again"
    graded = _quiz(teacher, "graded", pool()[2:4])
    att = student.post(f"/api/quizzes/{graded}/start").json["attempt_id"]
    other = ask(student, "Massiv nədir?", course=2)
    assert other.status == 423 and other.json["code"] == "quiz_open"
    assert student.post(f"/api/attempts/{att}/submit", {"answers": {}}).status == 200
    assert ask(student, "Massiv nədir?", course=2).status == 200 and ask(student, "Om qanunu nədir?").status == 200
    assert [e["flag"] for e in events(student.user["id"], "blocked", 2)].count("quiz_open") == 1


# ---------------------------------------------------------------- SA-T20: a graded test's questions
def test_no_question_of_a_graded_test_is_ever_a_practice_or_a_check_question(app_db, student, teacher):
    """P3: a graded test built of approved practice questions; 100 practice turns never ask one of them, nor does the
    explanation's check question; with every question in graded tests the tutor has none to ask."""
    ids = pool()
    graded = set(ids[: len(ids) // 2])
    _quiz(teacher, "graded", sorted(graded))
    student.post("/api/tutor/1/clear")
    asked = set()
    for i in range(100):
        a = ask(student, "Davam" if i else "məşq", mode="practice").json["answer"]
        asked.add(a["meta"]["practice_qid"])
    exam = {r["id"] for r in q("SELECT id FROM questions WHERE course_id=1 AND purpose='exam'")}
    assert asked and not asked & graded and exam and not asked & exam, "never a graded test's nor an exam's question"
    for question in ("Om qanunu nədir?", "Kirxhofun birinci qanunu nədir?", "Paralel birləşmə nədir?", "Ekvivalent müqavimət"):
        check = ask(student, question).json["answer"]["meta"].get("check") or {}
        assert check.get("qid") not in graded
    _quiz(teacher, "graded", sorted(set(ids) - graded))
    a = ask(student, "Davam", mode="practice").json["answer"]
    assert "practice_qid" not in a["meta"] and "məşq sualı yoxdur" in a["content"]


def test_a_check_question_s_answer_never_reaches_the_page(app_db, student):
    """SA-T25: the answer of a gap the explanation leaves stays on the server; the next turn grades it, «Keç» skips it."""
    student.post("/api/tutor/1/clear")
    shown = []
    for question in ("Om qanunu nədir?", "Kirxhofun birinci qanunu nədir?", "Kondensator nədir?", "Zaman sabiti nədir?"):
        r = ask(student, question)
        a = r.json["answer"]
        check = a["meta"].get("check")
        if check and check["kind"] == "cloze":
            stored = q("SELECT meta FROM messages WHERE id=?", (a["id"],))[0]["meta"]
            word = store.J(stored)["check"]["_answer"]
            assert "_answer" not in r.text and "_answer" not in student.get("/api/tutor/1/history").text
            assert word not in a["content"].split("yoxlayın")[1]
            graded = ask(student, word).json["answer"]
            assert graded["meta"]["check_done"] == "cloze" and graded["meta"]["correct"] is True
            shown.append(check)
            break
    assert shown, "an explanation asked a gap"
    ask(student, "Om qanunu nədir?")
    skip = ask(student, "Keç").json["answer"]
    assert skip["meta"].get("check_done") == "skip" or "check" not in skip["meta"]


# ---------------------------------------------------------------- T-23: an open assignment
@pytest.fixture(scope="module")
def rc(app_db, teacher):
    return assignment(teacher, 1, title=RC[0], body=RC[1], due_at=due(3))


def hint(r):
    a = r.json["answer"]
    return a["meta"].get("hints_only") is True, a


def test_the_assignment_s_text_gets_hints_only_even_in_explain_mode_and_the_next_turn_keeps_them(app_db, student, rc):
    student.post("/api/tutor/1/clear")
    on, a = hint(ask(student, RC[1], mode="explain"))
    assert on and a["meta"]["mode"] == "socratic" and a["meta"]["assignment"] == {"id": rc["id"], "title": RC[0]}
    assert events(student.user["id"], "assignment_hint", 1)[-1]["ref"] == str(rc["id"])
    on, a = hint(ask(student, "Sadəcə cavabı yaz", mode="explain"))
    assert on and a["meta"]["mode"] == "socratic", "F16: «just the answer» stays hints-only"
    on, a = hint(ask(student, "Om qanunu nədir?", mode="explain"))
    assert not on and a["meta"]["mode"] == "explain", "a general question is explained"


def test_a_translated_or_a_split_assignment_still_gets_hints_only(app_db, student, rc):
    """SA-T23: the comparison runs on concepts the same in az/en/ru, and on the student's last three turns together."""
    student.post("/api/tutor/1/clear")
    on, _ = hint(ask(student, "Как рассчитать постоянную времени RC цепи и график зарядки конденсатора?", mode="explain"))
    assert on
    on, _ = hint(ask(student, "How do I find the time constant of the RC circuit and the capacitor charging graph?", mode="explain"))
    assert on
    student.post("/api/tutor/1/clear")
    first, second = "Kondensatorun dolma qrafiki.", "Zaman sabiti və gərginlik."
    title, body = RC
    text = f"{title}\n{body}"
    k = engine.concept_atoms
    for half in (first, second):
        assert not ai_domain.matches(k(half), k(text), k(title), half, text), "neither half alone matches"
    assert not hint(ask(student, first, mode="explain"))[0]
    on, _ = hint(ask(student, second, mode="explain"))
    assert on, "together they are the assignment"


def test_a_draft_another_group_s_a_returned_or_a_past_assignment_does_not_limit_the_tutor(app_db, student, teacher):
    sid = student.user["id"]
    draft = assignment(teacher, 1, title="Qaralama: tranzistor gücləndiricisi", body=RC[1], due_at=due(3), draft=True)
    mine = q("SELECT group_id FROM users WHERE id=?", (sid,))[0]["group_id"]
    others = [r["group_id"] for r in q("SELECT DISTINCT COALESCE(e.group_id, u.group_id) group_id FROM enrollments e JOIN users u ON u.id=e.user_id "
                                       "WHERE e.course_id=1 AND COALESCE(e.group_id, u.group_id) IS NOT NULL AND COALESCE(e.group_id, u.group_id)<>?", (mine,))]
    if others:
        r = teacher.post("/api/courses/1/assignments", {"title": "Başqa qrup: RC", "body": RC[1] + " Başqa qrup.", "due_at": due(3), "max_score": 3,
                                                        "component": "Sərbəst iş 2", "late_rule": "mark", "targets": [{"group_id": others[0]}]})
        assert r.status in (200, 400)
    run("UPDATE assignments SET active=0 WHERE title=? AND course_id=1", (RC[0],))     # the shared one is set aside here
    try:
        student.post("/api/tutor/1/clear")
        r = ask(student, RC[1], mode="explain")
        on, a = hint(r)
        assert not on and draft["title"] not in r.text and "Başqa qrup" not in r.text
        # handed in (even an empty work) before the due time: still hints only (F5)
        live = assignment(teacher, 1, title="Sərbəst iş: RC (2)", body=RC[1], due_at=due(3))
        assert student.post(f"/api/assignments/{live['id']}/submit", {"text": "."}).status == 200
        student.post("/api/tutor/1/clear")
        assert hint(ask(student, RC[1]))[0]
        # its due time over and handed in: no limit
        run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), live["id"]))
        student.post("/api/tutor/1/clear")
        assert not hint(ask(student, RC[1]))[0]
        # returned: no limit, though its due time is ahead
        back = assignment(teacher, 1, title="Sərbəst iş: RC (3)", body=RC[1], due_at=due(3))
        sub = student.post(f"/api/assignments/{back['id']}/submit", {"text": "cavab"}).json
        student.post("/api/tutor/1/clear")
        assert hint(ask(student, RC[1]))[0]
        assert teacher.post(f"/api/submissions/{sub['id']}/grade", {"version_no": 1, "score": 2}).status == 200
        assert teacher.post(f"/api/submissions/{sub['id']}/return").status == 200
        student.post("/api/tutor/1/clear")
        assert not hint(ask(student, RC[1]))[0]
    finally:
        run("UPDATE assignments SET active=1 WHERE title=? AND course_id=1", (RC[0],))


def test_a_teacher_s_own_trial_is_never_limited_nor_counted(app_db, teacher, rc):
    on, a = hint(ask(teacher, RC[1], mode="explain"))
    assert not on and a["meta"]["mode"] == "explain"
    assert not q("SELECT 1 FROM ai_events WHERE user_id=?", (teacher.user["id"],))


@pytest.mark.parametrize("question, lang", [
    ("Ulduz və üçbucaq birləşmələrində xətt və faza gərginlikləri arasındakı əlaqəni necə çıxarım?", "az"),     # docs/DEMO.md §12 step 4
    ("How do I derive the relation between line and phase voltages in star and delta connections?", "en"),
    ("Как вывести связь между линейным и фазным напряжениями при соединении звездой и треугольником?", "ru"),
])
def test_the_demo_s_open_assignment_gets_hints_from_its_lecture_in_every_language(student, question, lang):
    """WALK-T3, WALK-T4: the demo's open three-phase assignment has a lecture section, so the step gives a hint with its
    source (not «not found»); its English and Russian wordings are recognised as the assignment too."""
    student.post("/api/tutor/1/clear")
    a = ask(student, question, lang=lang).json["answer"]
    assert a["meta"].get("hints_only") and a["meta"]["assignment"]["title"] == "Ev tapşırığı: Üçfazalı dövrələr", a["meta"]
    assert not a["meta"].get("no_source") and a["cites"], a["content"]
    assert "√3 · 127" not in a["content"] and "220 V" not in a["content"], "the worked example's result is not handed over"
