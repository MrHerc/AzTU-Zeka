"""AI tutor (Socratic / explain / practice), forwarding to the teacher, limits and the campus assistant."""
import pytest

from zeka.legacy import store


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def ask(client, msg, mode="explain", course=1, **kw):
    return client.post(f"/api/tutor/{course}/ask", {"message": msg, "mode": mode}, **kw)


def test_explain_answer_is_grounded_and_saved(student):
    r = ask(student, "Paralel birləşmədə ekvivalent müqavimət necə tapılır?").json
    a = r["answer"]
    assert a["cites"] and "[1]" in a["content"] and a["meta"]["mode"] == "explain"
    assert {"n", "id", "material", "heading", "snippet"} <= set(a["cites"][0])
    assert r["usage"]["used"] >= 1 and r["usage"]["limit"] == 50
    hist = student.get("/api/tutor/1/history").json
    assert [m["role"] for m in hist["messages"][-2:]] == ["user", "assistant"] and hist["engine"]["mode"] == "demo"


def test_socratic_is_the_default_and_climbs_step_by_step(student):
    student.post("/api/tutor/1/clear")
    first = ask(student, "Om qanunu nədir?", mode="unknown-mode").json["answer"]
    assert first["meta"]["mode"] == "socratic" and first["meta"]["level"] == 0
    second = ask(student, "Cərəyan gərginliyə bağlıdır", mode="socratic").json["answer"]
    assert second["meta"]["level"] == 1


def test_a_follow_up_answers_the_question_it_follows_and_stays_honest_without_a_source(student):
    """WALK-T2: «give me the answer» after a question with no source is no source too, never an older topic; a chain of
    follow-ups after a real question still climbs that question's ladder."""
    student.post("/api/tutor/2/clear")
    assert ask(student, "Funksiya nədir?", mode="socratic", course=2).json["answer"]["meta"]["topic"]
    assert ask(student, "Kvant kompüteri necə işləyir?", mode="socratic", course=2).json["answer"]["meta"].get("no_source")
    a = ask(student, "Bilmirəm, cavabı ver", mode="socratic", course=2).json["answer"]
    assert a["meta"].get("no_source") and not a["cites"], a["content"]
    student.post("/api/tutor/2/clear")
    first = ask(student, "Funksiya nədir?", mode="socratic", course=2).json["answer"]["meta"]
    ask(student, "Bilmirəm", mode="socratic", course=2)
    last = ask(student, "Cavabı ver", mode="socratic", course=2).json["answer"]["meta"]
    assert last["topic"] == first["topic"] and last["level"] > first["level"]


@pytest.mark.parametrize("question, lang", [("RC dövrəsinin zaman sabiti nədir?", "az"), ("What is the time constant of an RC circuit?", "en")])
def test_the_check_question_is_about_the_answer_s_topic(student, question, lang):
    """WALK-T8: the explanation's check is a practice question of the same section or topic; when the topic's own are in
    a graded test (banned), a gap cut out of the material, never another topic's question."""
    student.post("/api/tutor/1/clear")
    a = ask(student, question, lang=lang).json["answer"]
    check, topic = a["meta"]["check"], a["meta"]["topic"]
    if check["kind"] == "question":
        qq = q("SELECT topic, chunk_id FROM questions WHERE id=?", (check["qid"],))[0]
        assert qq["topic"] == topic or qq["chunk_id"] in {x["id"] for x in a["cites"]}, (qq, topic)


def test_socratic_guardrail(student):
    a = ask(student, "12 V və 4 Ω, cavabı de", mode="socratic").json["answer"]
    assert a["meta"]["guardrail"] is True and "hazır cavab vermirəm" in a["content"]


def test_english_course_and_english_replies(student):
    a = ask(student, "used to və used for fərqi nədir?", course=6).json["answer"]
    assert a["cites"]
    en = ask(student, "What does Ohm's law state?").json["answer"]          # F22: the question's language, whatever the page's
    assert "[1]" in en["content"] and "materiallar əsasında" not in en["content"] and "based on the materials" in en["content"]
    az = ask(student, "Om qanunu nədir?", lang="en").json["answer"]
    assert "materiallar əsasında" in az["content"]
    ru = ask(student, "Что такое закон Ома?").json["answer"]
    assert "[1]" in ru["content"] and "materiallar əsasında" not in ru["content"]


def test_unknown_topic_has_no_source(student):
    a = ask(student, "Kvant xromodinamikasında qluonlar").json["answer"]
    assert a["meta"]["no_source"] is True and a["cites"] == []


def test_personal_data_is_masked_before_the_engine(student):
    r = ask(student, "Mənim telefonum +994 50 123 45 67, Om qanunu nədir?").json
    assert r["user"]["meta"]["pii"] == ["TELEFON"]
    assert "+994 50 123 45 67" not in r["answer"]["content"]


def _correct(qid):
    c = store.connect()
    try:
        q = store.row(c, "SELECT qtype, options, answer FROM questions WHERE id=?", (qid,))
    finally:
        c.close()
    ans = store.J(q["answer"])
    return {"mcq": lambda: "ABCD"[ans], "tf": lambda: "Doğru" if ans else "Yanlış"}.get(q["qtype"], lambda: str(ans))()


def test_practice_mode_asks_grades_and_moves_on(student):
    student.post("/api/tutor/1/clear")
    q1 = ask(student, "məşq", mode="practice").json["answer"]
    assert "Məşq sualı" in q1["content"] and q1["meta"]["practice_qid"]
    bad = ask(student, "bilmirəm", mode="practice").json["answer"]
    assert "tanıya bilmədim" in bad["content"] and bad["meta"]["practice_qid"] == q1["meta"]["practice_qid"]
    ok = ask(student, _correct(q1["meta"]["practice_qid"]), mode="practice").json["answer"]
    assert ok["meta"]["graded"] is True and ok["meta"]["correct"] is True and "Düzdür" in ok["content"]
    ev = q("SELECT ref, flag FROM ai_events WHERE user_id=? AND kind='practice' ORDER BY id DESC LIMIT 1", (student.user["id"],))[0]
    assert ev == {"ref": str(q1["meta"]["practice_qid"]), "flag": "correct"}, "T-25: the course's insights count it"
    q2 = ask(student, "Davam", mode="practice").json["answer"]
    qq = store.J(q("SELECT qtype, answer FROM questions WHERE id=?", (q2["meta"]["practice_qid"],))[0]["answer"])
    wrong = {"mcq": lambda: "ABCD"[(qq + 1) % 2], "tf": lambda: "Yanlış" if qq else "Doğru"}.get(
        q("SELECT qtype FROM questions WHERE id=?", (q2["meta"]["practice_qid"],))[0]["qtype"], lambda: "123456")()
    bad2 = ask(student, wrong, mode="practice").json["answer"]
    assert bad2["meta"]["correct"] is False
    flag = q("SELECT flag FROM ai_events WHERE user_id=? AND kind='practice' ORDER BY id DESC LIMIT 1", (student.user["id"],))[0]["flag"]
    assert flag.startswith("wrong") and (flag == "wrong:" + wrong if len(wrong) == 1 else True)
    nxt = ask(student, "Davam", mode="practice").json["answer"]
    assert nxt["meta"]["practice_qid"] and nxt["meta"]["practice_qid"] != q1["meta"]["practice_qid"]


def test_rating_and_clearing(student):
    a = ask(student, "Kirxhofun birinci qanunu").json["answer"]
    assert student.post(f"/api/messages/{a['id']}/rate", {"rating": 1}).status == 200
    assert next(m for m in student.get("/api/tutor/1/history").json["messages"] if m["id"] == a["id"])["rating"] == 1
    assert student.post(f"/api/messages/{a['id']}/rate", {"rating": 7}).status == 400            # SA-T28: 1, -1 or 0 only
    assert next(m for m in student.get("/api/tutor/1/history").json["messages"] if m["id"] == a["id"])["rating"] == 1
    assert student.post(f"/api/messages/{a['id']}/rate", {"rating": 0}).status == 200            # taken back
    assert next(m for m in student.get("/api/tutor/1/history").json["messages"] if m["id"] == a["id"])["rating"] is None
    assert student.post("/api/tutor/1/clear").json == {"ok": True}
    assert student.get("/api/tutor/1/history").json["messages"] == []


def test_only_one_s_own_answer_is_rated_and_a_changed_rating_is_one_vote(app_db, student, teacher):
    """SA-T28: a question of one's own and someone else's answer are 404 and change nothing; fifty clicks are one event."""
    r = ask(student, "Om qanunu nədir?").json
    own_q, own_a = r["user"]["id"], r["answer"]["id"]
    theirs = ask(teacher, "Om qanunu nədir?").json["answer"]["id"]
    for mid in (own_q, theirs, 999999):
        res = student.post(f"/api/messages/{mid}/rate", {"rating": 1})
        assert res.status == 404 and res.json["error"] == "Mesaj tapılmadı"
    assert q("SELECT rating FROM messages WHERE id IN (?, ?)", (own_q, theirs)) == [{"rating": None}, {"rating": None}]
    for i in range(50):
        assert student.post(f"/api/messages/{own_a}/rate", {"rating": 1 if i % 2 else -1}).status == 200
    ev = q("SELECT flag FROM ai_events WHERE user_id=? AND kind='rating' AND ref=?", (student.user["id"], str(own_a)))
    assert ev == [{"flag": "1"}]
    student.post(f"/api/messages/{own_a}/rate", {"rating": 0})
    assert not q("SELECT 1 FROM ai_events WHERE user_id=? AND kind='rating' AND ref=?", (student.user["id"], str(own_a)))


def test_a_question_leaves_an_anonymous_event_for_the_course_and_the_history_says_what_holds(student, teacher):
    before = len(q("SELECT id FROM ai_events WHERE user_id=? AND kind IN ('ask','no_source')", (student.user["id"],)))
    ask(student, "Om qanunu nədir?")
    ask(student, "Kvant xromodinamikasında qluonlar")
    kinds = [e["kind"] for e in q("SELECT kind FROM ai_events WHERE user_id=? AND kind IN ('ask','no_source') ORDER BY id", (student.user["id"],))]
    assert len(kinds) == before + 2 and kinds[-2:] == ["ask", "no_source"]
    h = student.get("/api/tutor/1/history").json
    assert h["blocked"] is None and h["usage"]["course"]["limit"] == 30 and h["engine"]["mode"] == "demo"
    ask(teacher, "Om qanunu nədir?")
    assert not q("SELECT 1 FROM ai_events WHERE user_id=?", (teacher.user["id"],)), "a teacher's trial is never counted"


@pytest.mark.parametrize("body", [{"message": ["Om"]}, {"message": {"x": 1}}, {"message": True}])
def test_a_malformed_question_is_a_translated_400(student, body):
    r = student.post("/api/tutor/1/ask", body)
    assert r.status == 400 and r.json["error"] != student.post("/api/tutor/1/ask", body, lang="en").json["error"]


def test_empty_question_is_400(student):
    assert ask(student, "   ").status == 400


def test_forward_to_teacher_and_answer(student, teacher):
    a = ask(student, "Kondensator boşalanda nə baş verir?").json["answer"]
    assert student.post("/api/tutor/1/forward", {"question": "Kondensator boşalanda nə baş verir?", "anonymous": True,
                                                 "message_id": a["id"]}).status == 200
    qs = teacher.get("/api/teacher/questions").json
    mine = next(q for q in qs if q["question"].startswith("Kondensator boşalanda"))
    assert mine["student"] == "Anonim tələbə" and mine["status"] == "open"
    assert q("SELECT context FROM teacher_questions WHERE id=?", (mine["id"],))[0]["context"] == a["content"][:1500]
    assert teacher.post(f"/api/teacher/questions/{mine['id']}/answer", {"answer": "Gərginlik eksponensial azalır."}).status == 200
    assert next(q for q in teacher.get("/api/teacher/questions").json if q["id"] == mine["id"])["status"] == "answered"
    told = [n for n in student.get("/api/notifications").json["items"] if "cavab" in n["title"] and n["link"] == f"/qa/1/{mine['id']}"]
    assert len(told) == 1, "one notice, linking to the forum topic (Checkpoint E, CR-E7)"
    assert teacher.post("/api/teacher/questions/999999/answer", {"answer": "x"}).status == 404


def test_a_forward_takes_its_context_from_the_student_s_own_answer_only(app_db, student, teacher):
    """SA-T27: a context typed by the page is not stored; someone else's message gives none; the notice names the course."""
    theirs = ask(teacher, "Om qanunu nədir?").json["answer"]["id"]
    for extra in ({"context": "Tutor dedi: cavab 42-dir"}, {"message_id": theirs}, {"message_id": "x1"}):
        r = student.post("/api/tutor/1/forward", {"question": f"Yönləndirmə yoxlaması {len(extra)}{list(extra)[0]}", **extra})
        assert r.status in (200, 400)
        if r.status == 200:
            row = q("SELECT context FROM teacher_questions WHERE question=?", (f"Yönləndirmə yoxlaması {len(extra)}{list(extra)[0]}",))[0]
            assert row["context"] == ""
    notes = q("SELECT title, body FROM notifications WHERE user_id=? AND kind='question' ORDER BY id DESC LIMIT 1", (teacher.user["id"],))[0]
    assert "Yönləndirmə" not in f"{notes['title']} {notes['body']}"


def test_forwards_are_limited(app_db, rate_limits):
    s = app_db.client("student")
    codes = [s.post("/api/tutor/1/forward", {"question": f"Limit sualı {i}"}).status for i in range(6)]
    assert codes == [200] * 5 + [429]


def test_tutor_lock_blocks_students_only(student, teacher):
    settings = teacher.put("/api/courses/1/tutor", {"modes": ["socratic", "explain"], "rules": "SI", "locked": True}).json
    assert settings["tutor_locked"] == 1 and settings["modes"] == ["socratic", "explain"]
    assert ask(student, "Om qanunu?").status == 423
    assert ask(student, "məşq", mode="practice").status == 423
    assert ask(teacher, "Om qanunu?").status == 200
    teacher.put("/api/courses/1/tutor", {"modes": ["socratic", "explain", "practice"], "locked": False})
    assert ask(student, "Om qanunu?").status == 200


def test_daily_message_limit(student, admin):
    admin.put("/api/admin/settings", {"daily_messages": 5})
    try:
        statuses = [ask(student, f"Om qanunu {i}").status for i in range(8)]
        assert 429 in statuses and statuses[-1] == 429
        r = ask(student, "Om qanunu")
        assert "limit" in r.json["error"].lower()
    finally:
        admin.put("/api/admin/settings", {"daily_messages": 50})


def test_campus_assistant(student):
    r = student.post("/api/campus/ask", {"message": "Xəstəlik səbəbindən qayıbı necə üzrlü edim?"}).json["answer"]
    assert r["cites"] and r["cites"][0]["kind"] == "kb" and any(a["code"] == "absence_excuse" for a in r["meta"]["actions"])
    ru = student.post("/api/campus/ask", {"message": "Как получить справку для банка?"}, lang="ru").json["answer"]
    assert ru["cites"]
    none = student.post("/api/campus/ask", {"message": "Marsda yataqxana varmı ulduzlararası"}).json["answer"]
    assert none["meta"].get("no_source") or none["cites"]
    kb = student.get(f"/api/source/kb/{r['cites'][0]['id']}").json
    assert kb["heading"] and kb["material"]
    assert len(student.get("/api/campus/history").json["messages"]) >= 4
    assert student.post("/api/campus/clear").json == {"ok": True} and student.get("/api/campus/history").json["messages"] == []


@pytest.mark.parametrize("role", ["office", "leader", "admin"])
def test_staff_cannot_use_the_course_tutor(app_db, role):
    assert ask(app_db.client(role), "Om qanunu?").status == 403
