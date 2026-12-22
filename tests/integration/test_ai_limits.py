"""The AI helpers' limits, usage and budget (Task 51, T-02; SA-T03, SA-T04, SA-T05, SA-T32, SA-T41, F3, F21).

A student's questions are counted before they are answered, in the database: the day's limit (50) over every course
and the campus assistant, the course's (30), whatever «Yeni söhbət» deletes. A model is used only while the
administrator's switch and budget allow; every model call, a failed one too, is counted with its tokens and cost in its
own transaction; 80 % and 100 % of the budget tell the administrators once a month. The provider is tests/aifake.py's,
on the university's own network (ZEKA_LLM_LOCAL=1), so the AI study aids' consent is enough.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.aifake import FakeLLM, close_ai, configure, open_ai
from zeka.legacy import periodic, r_learning, store
from zeka.modules.ai import provider
from zeka.modules.ai import service as ai
from zeka.modules.comms import domain as comms_domain

QUESTION = "Paralel birləşmədə ekvivalent müqavimət necə tapılır?"


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


_used: set = set()


def fresh_student(app_db, courses: int = 1):
    """A synthetic student not used by another test of this module, enrolled in at least ``courses`` courses, who asked
    nothing today in the seeded chats."""
    for r in q("SELECT u.id, u.username FROM users u WHERE u.synthetic=1 AND u.role='student' AND u.status='active' AND "
               "(SELECT COUNT(*) FROM enrollments e WHERE e.user_id=u.id) >= ? AND NOT EXISTS (SELECT 1 FROM ai_usage x "
               "WHERE x.day=? AND x.user_id=u.id) ORDER BY u.id", (courses, store.now().date().isoformat())):
        if r["id"] not in _used:
            _used.add(r["id"])
            s = app_db.client()
            res = s.post("/api/auth/demo", {"role": "student", "user": r["username"]})
            assert res.status == 200, res.text
            s.user = res.json["user"]
            return s
    raise AssertionError("no free student")


def course_ids(client) -> list[int]:
    return [x["id"] for x in client.get("/api/courses").json]


def provider_rows(uid):
    return q("SELECT * FROM ai_usage WHERE user_id=? AND provider<>''", (uid,))


@pytest.fixture
def fake(monkeypatch):
    f = FakeLLM()
    configure(monkeypatch, f, local=True)
    yield f
    f.close()
    close_ai()


def test_the_day_s_and_the_course_s_limits_hold_and_a_new_chat_does_not_reset_them(app_db):
    """F3: «Yeni söhbət» deleted the counted rows; the counters are the AI module's now. The course's limit leaves the
    other courses alone; the day's counts every course and the campus assistant."""
    s = fresh_student(app_db, 2)
    a, b = course_ids(s)[:2]
    for i in range(30):
        r = s.post(f"/api/tutor/{a}/ask", {"message": f"{QUESTION} {i}", "mode": "explain"})
        assert r.status == 200, r.text
    assert r.json["usage"] == {"used": 30, "limit": 50, "course": {"used": 30, "limit": 30}}
    r = s.post(f"/api/tutor/{a}/ask", {"message": QUESTION, "mode": "explain"})
    assert r.status == 429 and "fənn" in r.json["error"] and s.post(f"/api/tutor/{a}/ask", {"message": QUESTION}, lang="en").json["error"] != r.json["error"]
    assert s.get(f"/api/tutor/{a}/history").json["blocked"] == {"reason": "course_limit"}, "WALK-T5: this course's only"
    assert s.get(f"/api/tutor/{b}/history").json["blocked"] is None
    assert s.post(f"/api/tutor/{a}/clear").status == 200
    assert s.post(f"/api/tutor/{a}/ask", {"message": QUESTION}).status == 429, "a new chat does not reset the course's limit"
    for i in range(19):
        assert s.post(f"/api/tutor/{b}/ask", {"message": f"{QUESTION} {i}", "mode": "explain"}).status == 200
    assert s.post("/api/campus/ask", {"message": "Arayışı necə ala bilərəm?"}).status == 200          # the 50th (F21)
    assert s.post(f"/api/tutor/{b}/ask", {"message": QUESTION}).status == 429
    assert s.post("/api/campus/ask", {"message": "Arayış"}).status == 429
    assert s.post(f"/api/tutor/{b}/clear").status == 200 and s.post("/api/campus/clear").status == 200
    assert s.post(f"/api/tutor/{b}/ask", {"message": QUESTION}).status == 429, "the day's limit survives a new chat"
    h = s.get(f"/api/tutor/{b}/history").json
    assert h["messages"] == [] and h["usage"] == {"used": 50, "limit": 50, "course": {"used": 19, "limit": 30}}
    assert h["blocked"] == {"reason": "limit"}
    uid = s.user["id"]
    rows = {(r["channel"], r["course_id"]): r["questions"] for r in q("SELECT * FROM ai_usage WHERE day=? AND user_id=? AND provider=''",
                                                                       (store.now().date().isoformat(), uid))}
    assert rows == {("tutor", a): 30, ("tutor", b): 19, ("campus", 0): 1}


def test_parallel_questions_cannot_pass_the_limit(app_db):
    """SA-T05: the question is reserved in one IMMEDIATE transaction before anything else: 8 at once at limit − 1."""
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    have = s.get(f"/api/tutor/{cid}/history").json["usage"]["used"]          # the seeded chats of today count too
    run("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions) VALUES(?,?,?,?,?,?)",
        (store.now().date().isoformat(), s.user["id"], 0, "campus", "", 49 - have))
    with ThreadPoolExecutor(8) as pool:
        codes = sorted(f.result().status for f in [pool.submit(s.post, f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"})
                                                   for _ in range(8)])
    assert codes == [200] + [429] * 7, codes
    assert q("SELECT SUM(questions) n FROM ai_usage WHERE day=? AND user_id=? AND provider=''",
             (store.now().date().isoformat(), s.user["id"]))[0]["n"] == 50


def test_a_closed_budget_answers_offline_and_calls_no_model(app_db, fake):
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    for settings in (None, {"llm_enabled": True, "monthly_budget": 0.0, "monthly_tokens": 0}, {"llm_enabled": False}):
        if settings:
            open_ai(**settings)
        r = s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"})
        assert r.status == 200 and r.json["answer"]["meta"].get("engine") != "llm", r.text
        assert s.get(f"/api/tutor/{cid}/history").json["engine"]["mode"] == "demo"
    assert fake.requests == [] and provider_rows(s.user["id"]) == []
    open_ai()
    r = s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"})
    assert r.status == 200 and r.json["answer"]["meta"].get("engine") == "llm" and len(fake.requests) == 1
    assert s.get(f"/api/tutor/{cid}/history").json["engine"]["mode"] == "llm"
    (row,) = provider_rows(s.user["id"])
    assert (row["questions"], row["tokens_in"], row["tokens_out"], row["cost_micro"]) == (1, 120, 30, 120 * 2 + 30 * 6)


def test_the_budget_alerts_once_at_80_and_100_per_cent_and_then_closes(app_db, fake):
    """SA-T32: the administrators hear each threshold once a month; the text names no course, term or person."""
    open_ai(monthly_budget=0.001, daily_share=100)           # 1 000 micro-AZN; a call costs 420
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    admins = [r["id"] for r in q("SELECT id FROM users WHERE role='admin' AND status='active'")]
    before = q("SELECT COUNT(*) n FROM notifications WHERE kind='ops'")[0]["n"]
    engines = []
    for i in range(4):
        r = s.post(f"/api/tutor/{cid}/ask", {"message": f"{QUESTION} {i}", "mode": "explain"})
        assert r.status == 200
        engines.append(r.json["answer"]["meta"].get("engine"))
    assert engines == ["llm", "llm", "llm", None] and len(fake.requests) == 3, engines
    assert r.json["answer"]["meta"].get("note"), "the student is told why the offline engine answered"
    notes = q("SELECT user_id, title, body, link FROM notifications WHERE kind='ops' ORDER BY id")[before:]
    assert len(notes) == 2 * len(admins) and {n["user_id"] for n in notes} == set(admins)
    text = json.dumps(notes, ensure_ascii=False)
    assert "80%" in text and "bitdi" in text
    course = q("SELECT code, name FROM courses WHERE id=?", (cid,))[0]
    assert course["code"] not in text and course["name"] not in text and "paralel" not in text.lower()
    assert "ops" not in comms_domain.PUSH_TITLE and "ops" not in comms_domain.PUSH_BODY
    c = store.connect()
    try:
        periodic.ai_usage_roll(c)
        periodic.ai_usage_roll(c)
        c.commit()
    finally:
        c.close()
    assert q("SELECT COUNT(*) n FROM notifications WHERE kind='ops'")[0]["n"] == before + len(notes), "once a month"


def test_the_day_s_share_of_the_budget_closes_the_model_for_the_day(app_db, fake):
    open_ai(monthly_budget=0.01, daily_share=1)               # 10 000 micro a month, 100 a day: one call is over it
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    first = s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"}).json["answer"]["meta"]
    second = s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"})
    assert first.get("engine") == "llm" and second.status == 200 and second.json["answer"]["meta"].get("engine") != "llm"
    assert len(fake.requests) == 1


def test_a_teacher_has_no_question_limit_but_a_daily_cap_on_model_calls(app_db, fake):
    """SA-T04 d: 100 model calls a day, then the offline engine; never a 429, every question counted."""
    open_ai(monthly_budget=1000.0)
    t = app_db.client("teacher")
    cid = course_ids(t)[0]
    engines = [t.post(f"/api/tutor/{cid}/ask", {"message": f"{QUESTION} {i}", "mode": "explain"}).json["answer"]["meta"].get("engine")
               for i in range(101)]
    assert engines[:100] == ["llm"] * 100 and engines[100] is None and len(fake.requests) == 100
    h = t.get(f"/api/tutor/{cid}/history").json            # WALK-T6: never refused, so no limit shown and nothing locks
    assert h["blocked"] is None and h["usage"]["limit"] is None and h["usage"]["course"]["limit"] is None and h["usage"]["used"] >= 101
    day = store.now().date().isoformat()
    assert q("SELECT SUM(questions) n FROM ai_usage WHERE day=? AND user_id=? AND provider=''", (day, t.user["id"]))[0]["n"] >= 101
    assert q("SELECT SUM(questions) n FROM ai_usage WHERE day=? AND user_id=? AND provider<>''", (day, t.user["id"]))[0]["n"] == 100


def test_withdrawing_and_giving_the_consent_again_resets_no_limit(app_db, fake):
    """TUT-R1 / SEC-T-1: a withdrawal takes the person off the days before today only; today's counter stays with them
    until the daily job, so the toggle neither gives a student a fresh day nor a teacher fresh model calls."""
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    have = s.get(f"/api/tutor/{cid}/history").json["usage"]
    for i in range(3):
        assert s.post(f"/api/tutor/{cid}/ask", {"message": f"{QUESTION} {i}", "mode": "explain"}).status == 200
    uid = s.user["id"]
    run("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions) VALUES('2020-01-03',?,?,'tutor','',4)", (uid, cid))
    assert s.post("/api/consent", {"ai": False}).status == 200 and s.post("/api/consent", {"ai": True}).status == 200
    u = s.get(f"/api/tutor/{cid}/history").json["usage"]
    assert (u["used"], u["course"]["used"]) == (have["used"] + 3, have["course"]["used"] + 3)
    assert q("SELECT COUNT(*) n FROM ai_usage WHERE user_id=? AND day='2020-01-03'", (uid,))[0]["n"] == 0, "older days lose the person"

    open_ai(monthly_budget=1000.0)                                 # a teacher at the cap stays on the offline engine
    t = app_db.client("teacher")
    tcid = course_ids(t)[0]
    run("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions) VALUES(?,?,?,'tutor','fake',100)",
        (store.now().date().isoformat(), t.user["id"], tcid))
    assert t.post("/api/consent", {"ai": False}).status == 200 and t.post("/api/consent", {"ai": True}).status == 200
    r = t.post(f"/api/tutor/{tcid}/ask", {"message": QUESTION, "mode": "explain"})
    assert r.status == 200 and r.json["answer"]["meta"].get("engine") is None and fake.requests == []


def test_the_usage_job_takes_today_s_counter_off_a_withdrawn_person_the_next_day(app_db, monkeypatch):
    """TUT-R1: the day a withdrawal kept loses the person at the next day's job, unless they consented again."""
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    assert s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"}).status == 200
    assert s.post("/api/consent", {"ai": False}).status == 200
    uid, day = s.user["id"], store.now().date().isoformat()
    assert q("SELECT COUNT(*) n FROM ai_usage WHERE user_id=? AND day=?", (uid, day))[0]["n"] > 0
    import datetime

    from zeka.core import clock
    real = clock.now
    monkeypatch.setattr(clock, "now", lambda: real() + datetime.timedelta(days=1))
    c = store.connect()
    try:
        periodic.ai_usage_roll(c)
        c.commit()
    finally:
        c.close()
    assert q("SELECT COUNT(*) n FROM ai_usage WHERE user_id=?", (uid,))[0]["n"] == 0


def test_a_call_is_counted_although_the_answer_is_not_stored(app_db, fake, monkeypatch):
    """SA-T04 b: the cost is written in its own transaction as soon as the provider is done."""
    open_ai()
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    real = r_learning.save_msg

    def broken(c, uid, course_id, channel, role, *a, **k):
        if role == "assistant":
            from zeka.core.web import HTTPError
            raise HTTPError(409, "test: the message write fails")
        return real(c, uid, course_id, channel, role, *a, **k)

    monkeypatch.setattr(r_learning, "save_msg", broken)
    stored = q("SELECT COUNT(*) n FROM messages WHERE user_id=?", (s.user["id"],))[0]["n"]
    assert s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"}).status == 409
    assert q("SELECT COUNT(*) n FROM messages WHERE user_id=?", (s.user["id"],))[0]["n"] == stored
    (row,) = provider_rows(s.user["id"])
    assert row["questions"] == 1 and row["cost_micro"] > 0


def test_a_failed_or_timed_out_call_is_counted_and_the_offline_engine_answers(app_db, fake, monkeypatch):
    """SA-T04 c: the provider may bill a call that failed on our side; the input is counted as sent."""
    open_ai()
    monkeypatch.setattr(provider, "TIMEOUT_S", 0.5)
    fake.reply["delay"] = 1.5
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    r = s.post(f"/api/tutor/{cid}/ask", {"message": QUESTION, "mode": "explain"})
    assert r.status == 200 and r.json["answer"]["meta"].get("engine") != "llm" and "(vaxt bitdi)" in r.json["answer"]["meta"]["note"]      # the kind, in words (LANG-T3)
    (row,) = provider_rows(s.user["id"])
    assert row["questions"] == 1 and row["tokens_in"] > 0 and row["tokens_out"] == 0 and row["cost_micro"] > 0


def test_the_whole_outgoing_body_is_masked(app_db, fake):
    """SA-T03: the asker's names, group and number, and contacts, in the question and in both roles of the history."""
    open_ai()
    s = fresh_student(app_db)
    cid = course_ids(s)[0]
    me = q("SELECT u.full_name, u.username, u.student_no, g.name grp FROM users u LEFT JOIN study_groups g ON g.id=u.group_id "
           "WHERE u.id=?", (s.user["id"],))[0]
    first, last = me["full_name"].split()[:2]
    ask = f"{QUESTION} Mən {first} {last}, {me['grp']} qrupu, nömrəm {me['student_no']}, poçtum {me['username']}@mail.az, tel. +994 50 123 45 67"
    fake.reply["text"] = f"Salam {first}! Cavab [1]"           # the model repeats the name: the next call's history carries it
    for _ in range(2):
        assert s.post(f"/api/tutor/{cid}/ask", {"message": ask, "mode": "explain"}).status == 200
    sent = json.dumps([r["body"] for r in fake.requests], ensure_ascii=False)
    assert len(fake.requests) == 2
    for x in (first, last, me["grp"], me["student_no"], me["username"], "123 45 67"):
        assert x not in sent, x
    assert "[AD]" in sent


def test_the_leadership_dashboard_counts_from_the_counters(app_db):
    """SA-T09, SA-T41: the tutor's weekly questions are the AI module's counters (seeded from the demo chats)."""
    leader = app_db.client("leader")
    r = leader.get("/api/analytics").json
    since = (store.now().date().toordinal() - 7 * 8)
    import datetime
    first = datetime.date.fromordinal(since).isoformat()
    total = q("SELECT SUM(questions) n FROM ai_usage WHERE day>=? AND channel='tutor' AND provider=''", (first,))[0]["n"]
    assert total and 0 < sum(r["tutor_questions"]) <= total


def test_the_usage_job_takes_the_person_off_old_counts(app_db):
    s = fresh_student(app_db)
    uid = s.user["id"]
    run("INSERT INTO ai_usage(day,user_id,course_id,channel,provider,questions,tokens_in) VALUES('2020-01-02',?,1,'tutor','',3,0), "
        "('2020-01-02',?,1,'tutor','openai',2,50)", (uid, uid))
    total = q("SELECT SUM(questions) n, SUM(tokens_in) t FROM ai_usage WHERE day='2020-01-02'")[0]
    c = store.connect()
    try:
        assert periodic.ai_usage_roll(c).startswith("anonymised 2")
        c.commit()
    finally:
        c.close()
    assert q("SELECT COUNT(*) n FROM ai_usage WHERE user_id=? AND day='2020-01-02'", (uid,))[0]["n"] == 0
    assert q("SELECT SUM(questions) n, SUM(tokens_in) t FROM ai_usage WHERE day='2020-01-02'")[0] == total
    c = store.connect()
    try:
        assert ai.usage(c, {"id": uid, "role": "student"})["used"] == 0
    finally:
        c.close()
