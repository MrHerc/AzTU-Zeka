"""Task 54 (B3, A-01, A-02): the student assistant's offline answers over the classwork tests' course (classfix:
aysel in İT-25-1). Each planning question (az/en/ru) is answered from the student's own rows, every line cites an
existing row as [n] and every row has a safe link; a question that is no planning question gets the AI tutor's and the
campus assistant's links; a question longer than 500 characters, an empty one or an extra key is a 400; no score,
feedback, percent or warning number is in an answer; asking writes nothing (the model path: tests/security)."""
from __future__ import annotations

import json
import re

import pytest

from zeka.core.i18n import S
from zeka.legacy import common, store
from zeka.modules.planner import chat

from .classfix import assignment, build_class, due, q, run, typed_work, uid
from .test_planner_week import keys, plan_row

API = "/api/planner/ask"
LINK = re.compile(r"^/[a-z-]+(/[a-z0-9-]+)*(\?(to|teacher|mode|tab)=[a-z0-9]+)?$")       # STA-11's form
FORBIDDEN = {"score", "feedback", "rubric_marks", "facts", "risk_before", "drivers", "note_text", "percent"}
QUESTIONS = {"today": "Bu gün nə etməliyəm?", "tomorrow": "Sabah nə var?", "week": "Bu həftə nə var?", "next_week": "Gələn həftə nə var?", "deadlines": "Son vaxtlarım hansılardır?",
             "late": "Nəyi gecikdirmişəm?", "warnings": "Xəbərdarlıqlarım var?"}


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "PL-CHAT")
    g1 = k["groups"][0]
    k["today"] = assignment(k["lead"], k["course"], title="Bugünkü hesabat", due_at=due(0.5))["id"]
    k["next"] = assignment(k["lead"], k["course"], title="Gələn həftənin işi", due_at="2026-11-25T18:00")["id"]
    k["graded"] = typed_work(k["lead"], k["s1"], k["course"], g1)                 # scored, feedback «Əla», returned
    t = store.iso(store.now())
    run("INSERT INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since) VALUES(?,?,?,?,?,?,?,?)",
        (uid("aysel"), k["course"], "attendance", "critical",
         json.dumps({"planned_hours": 909, "missed_hours": 777, "unexcused_hours": 777, "excused_hours": 0, "allowed_hours": 888,
                     "limit_percent": 25, "per_lesson": 2, "left": 0}), t, t, t))
    return k


@pytest.fixture
def statements(monkeypatch):
    ran: list[str] = []
    real = common._note_write
    monkeypatch.setattr(common, "_note_write", lambda req, sql: ran.append(sql) or real(req, sql))
    return ran


def ask(client, question: str, lang: str | None = None):
    return client.post(API, {"question": question}, lang=lang)


# ---------------------------------------------------------------- A-01
@pytest.mark.parametrize("intent", list(QUESTIONS))
def test_each_planning_question_cites_the_student_s_own_rows(k, intent):
    r = ask(k["s1"], QUESTIONS[intent])
    assert r.status == 200, r.text
    a = r.json
    assert a["intent"] == intent and a["engine"]["mode"] == "offline" and a["engine"]["label"] and a["note"] is None
    assert a["lines"] and a["head"], a
    numbers = {x["n"] for x in a["rows"]}
    for line in a["lines"]:
        assert line["text"] and line["refs"] and set(line["refs"]) <= numbers, line
    assert {n for x in a["lines"] for n in x["refs"]} == numbers, "every row listed is cited"
    for x in a["rows"]:
        assert LINK.match(x["link"]) and (not x.get("step") or LINK.match(x["step"]["link"])), x


def test_the_rows_are_the_student_s(k):
    today = ask(k["s1"], QUESTIONS["today"]).json
    text = json.dumps(today, ensure_ascii=False)
    assert "Bugünkü hesabat" in text and f"/student/work/{k['today']}" in text
    work = next(x for x in today["rows"] if x["link"] == f"/student/work/{k['today']}")
    assert "Gözləyir" in work["text"]                    # the word of «Tapşırıqlarım» (DAY-9)
    warn = ask(k["s1"], QUESTIONS["warnings"]).json
    assert [x for x in warn["rows"] if x["type"] == "warning" and "PL-CHAT" in x["text"] and "Kritik" in x["text"]]
    other = ask(k["s3"], QUESTIONS["today"]).json                       # KM-25-1: the work is everyone's, the warning aysel's
    assert "Kritik" not in json.dumps(other, ensure_ascii=False)


def test_the_answer_speaks_the_reader_s_language(k):
    az, en, ru = (ask(k["s1"], q, lang).json for q, lang in (("Bu gün nə etməliyəm?", "az"), ("What should I do today?", "en"),
                                                             ("Что мне делать сегодня?", "ru")))
    assert az["intent"] == en["intent"] == ru["intent"] == "today"
    assert len({az["head"], en["head"], ru["head"]}) == 3 and len({az["lines"][-1]["text"], en["lines"][-1]["text"], ru["lines"][-1]["text"]}) == 3
    assert [x["link"] for x in az["rows"]] == [x["link"] for x in en["rows"]] == [x["link"] for x in ru["rows"]]


def lesson_row(course: int, start: str, end: str, room: str = "A-12") -> int:
    """A class of today without a unit: every enrolled student's."""
    return run("INSERT INTO lessons(course_id,day,start,end,kind,room,status) VALUES(?,'2026-11-19',?,?,'lecture',?,'scheduled')", (course, start, end, room))


def test_a_course_and_a_room_are_named_as_on_the_page_around(k):
    """LA-4, WALK-STU-3: a course the catalogue knows is in the reader's language, like in the week above the assistant; a
    title stays as typed, even one spelled like a catalogue key."""
    course = q("SELECT id, name FROM courses WHERE code='ELM-2105'")[0]
    name = S(course["name"], "en")
    assert name != course["name"], "the demo's course has an English name"
    lid = lesson_row(course["id"], "21:00", "21:45", "Əsas korpus, 220")
    try:
        en, ru = ([x["text"] for x in ask(k["s1"], "What should I do today?", lang).json["rows"] if x["text"].startswith("21:00")] for lang in ("en", "ru"))
        assert len(en) == 1 and name in en[0] and course["name"] not in en[0] and "Main building, 220" in en[0], en
        assert S(course["name"], "ru") in ru[0] and "Главный корпус, 220" in ru[0], ru
        assert "Bugünkü hesabat" in json.dumps(ask(k["s1"], "What should I do today?", "en").json, ensure_ascii=False)
    finally:
        run("DELETE FROM lessons WHERE id=?", (lid,))


def test_what_is_over_today_is_said_so_and_comes_last(k):
    """WALK-STU-5: at 10:00 the 08:00 class is over: not in the rest of the week, and in today's answer after what is left."""
    over, ahead = lesson_row(k["course"], "08:00", "08:45", "Z-1"), lesson_row(k["course"], "20:00", "20:45", "Z-2")
    try:
        rows = [x["text"] for x in ask(k["s1"], QUESTIONS["today"]).json["rows"]]
        i, j = (next(i for i, t in enumerate(rows) if room in t) for room in ("Z-1", "Z-2"))
        assert rows[i].endswith("bitib") and not rows[j].endswith("bitib") and j < i, rows
        assert next(i for i, t in enumerate(rows) if "Bugünkü hesabat" in t) < i, rows
        assert "over" in next(x["text"] for x in ask(k["s1"], "What should I do today?", "en").json["rows"] if "Z-1" in x["text"])
    finally:
        run("DELETE FROM lessons WHERE id IN (?,?)", (over, ahead))
    t = store.iso(store.now())
    run("INSERT INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (uid("aysel"), "work", str(k["next"]), "2026-11-19", "08:00", "09:00", t, t))
    try:
        assert not [x for x in ask(k["s1"], QUESTIONS["week"]).json["rows"] if x["type"] == "block" and "Gələn həftənin işi" in x["text"]]
    finally:
        run("DELETE FROM planner_blocks WHERE student_id=? AND start='08:00'", (uid("aysel"),))


def test_next_week_is_its_own_question(k):
    """WALK-STU-8: «Gələn həftə nə var?» is next Monday to Sunday, not the rest of this week."""
    a, w = ask(k["s1"], QUESTIONS["next_week"]).json, ask(k["s1"], QUESTIONS["week"]).json
    assert "23" in a["head"] and "29" in a["head"] and a["head"] != w["head"], a["head"]
    holds = lambda r: [x["type"] for x in r["rows"] if x["link"] in (f"/student/work/{k['next']}", f"/student/work/{k['today']}")]    # noqa: E731
    assert holds(a) == ["deadline"] and holds(w) == ["deadline"]
    assert [x["link"] for x in a["rows"] if x["type"] == "deadline"].count(f"/student/work/{k['next']}") == 1


def test_a_support_plan_s_own_title_is_read_in_each_language_not_as_a_structure(k):
    """WALK-STU-1: a plan step's title is a text in every language; a row and a model's list hold it, never its dict."""
    title = {"az": "Mövzunu təkrarlayın", "en": "Review the topic", "ru": "Повторите тему"}
    x = {"type": "block", "start": "18:00", "end": "19:00", "course": "Fizika", "title": title, "link": "/student/plan/1", "done": False, "clash": False}
    row = chat._row(x, "2026-11-20", "2026-11-20")
    assert row and [title[lang] in row["text"][lang] for lang in ("az", "en", "ru")] == [True] * 3 and "{" not in str(row["text"]["az"])
    pid = plan_row(k["course"], "aysel", [{"kind": "read", "title": title, "text": "Oxuyun", "link": "", "done": False}])       # as Radar writes it
    t = store.iso(store.now())
    run("INSERT INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
        (uid("aysel"), "step", f"plan:{pid}:0", "2026-11-19", "22:00", "23:00", t, t))
    try:
        for lang, question in (("az", QUESTIONS["today"]), ("en", "What should I do today?")):
            said = next(x["text"] for x in ask(k["s1"], question, lang).json["rows"] if x["text"].startswith("22:00"))
            assert title[lang] in said and "{" not in said, said
    finally:
        run("DELETE FROM planner_blocks WHERE student_id=? AND start='22:00'", (uid("aysel"),))
        run("DELETE FROM interventions WHERE id=?", (pid,))


@pytest.mark.parametrize("question", ["İmtahan sualını izah et", "Om qanunu nədir?", "2x+3=7 tənliyini həll et", "Esseni yaz, son vaxt sabahdır", "Where is the library?"])
def test_a_question_that_is_no_planning_question_points_to_the_tutor_and_the_campus_assistant(k, question):
    a = ask(k["s1"], question).json
    assert a["intent"] is None and a["lines"] == [] and a["rows"] == [] and a["engine"]["mode"] == "offline"
    assert [x["link"] for x in a["links"]] == ["/student/tutor", "/student/campus"]
    assert "«Bu gün nə etməliyəm?»" in a["head"]


@pytest.mark.parametrize("body", [{"question": "Bu gün nə var? " + "x" * 490}, {"question": "x" * 2001}, {"question": "   "}, {},
                                  {"question": "Bu gün nə var?", "student_id": 1}, {"question": ["Bu gün"]}])
def test_a_question_too_long_empty_or_with_an_extra_key_is_refused(k, body):
    r = k["s1"].post(API, body)
    assert r.status == 400 and r.json["error"], r.text


def test_five_hundred_characters_are_a_question(k):
    q = ("Bu gün nə etməliyəm? " * 30)[:500]
    assert len(q.strip()) == 500 and ask(k["s1"], q).status == 200


# ---------------------------------------------------------------- A-02
def test_no_score_feedback_percent_or_warning_number_is_in_an_answer(k):
    for question in [*QUESTIONS.values(), "What should I do this week?", "Какие у меня дедлайны?"]:
        a = ask(k["s1"], question).json
        text = json.dumps(a, ensure_ascii=False)
        assert not keys(a) & FORBIDDEN, (question, keys(a) & FORBIDDEN)
        assert "Əla" not in text and "%" not in text, question
        assert not re.search(r"\b(777|888|909)\b", text), question


def test_asking_writes_nothing(k, statements):
    for question in [*QUESTIONS.values(), "Om qanunu nədir?"]:
        assert ask(k["s1"], question).status == 200
    writes = [x for x in statements if x.lstrip()[:7].upper().startswith(("INSERT", "UPDATE", "DELETE", "REPLACE")) and "sessions" not in x]
    assert writes == [], writes
