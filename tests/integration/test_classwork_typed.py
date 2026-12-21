"""CR-ACC-1 (the classroom's final acceptance): what a teacher or a student typed in classwork comes back as written in
English and Russian too, though it is spelled like a key of the interface catalogue («Əla», «Yaxşı», «Bəli», «Tam»,
«Yoxdur», «Referat»): an assignment's title, text and rubric, a work's text, feedback and notes, a comment, a post, in
every answer that carries them (the assignment, the lists, «İşlərim», «Siniflərim», the review queue, the department
head's view) and in the notifications, their e-mail and push copies. The server's own labels stay translated: course
and component names, a notification's title; a state stays a code the page translates."""
import json

import pytest

from tests.integration.classfix import assignment, due, q, run, student, uid
from tests.integration.pushfake import Browser
from zeka.core.i18n import S, T3, Lit, lit3
from zeka.legacy import store
from zeka.modules.comms import service as comms

LANGS = ("en", "ru")
WORDS = ("Əla", "Yaxşı", "Bəli", "Tam", "Yoxdur", "Referat")
COURSE = "Elektrik dövrələrinin nəzəriyyəsi"
RUBRIC = {"criteria": [{"title": "Tam", "text": "Bəli", "levels": [{"title": "Tam", "points": 2, "text": "Əla"}, {"title": "Qismən", "points": 1},
                                                                    {"title": "Yoxdur", "points": 0}]},
                       {"title": "Referat", "levels": [{"title": "Yaxşı", "points": 1}, {"title": "Yoxdur", "points": 0}]}]}
CRITERIA, LEVELS = ["Tam", "Referat"], [["Tam", "Qismən", "Yoxdur"], ["Yaxşı", "Yoxdur"]]


def test_the_words_are_catalogue_keys():
    """Otherwise this file would prove nothing: each word has a translation of its own."""
    assert all(S(w, lg) != w for w in WORDS for lg in LANGS) and all(S(COURSE, lg) != COURSE for lg in LANGS)


@pytest.fixture(scope="module")
def w(app_db):
    """In the demo's course (its name is a catalogue key): an assignment with a typed rubric, a work in two versions with a
    revision note, a feedback and a score's reason, returned; two comments; a post; a second work waiting in the queue."""
    lead, s = app_db.client("teacher"), student(app_db, "aysel")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    group = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    run("UPDATE users SET email='aysel@aztu.test', prefs=? WHERE username='aysel'", (json.dumps({"email": {"announcement": True}}),))
    assert s.post("/api/push/subscribe", Browser().json()).status == 200
    a = assignment(lead, course, title="Referat", body="Bəli", rubric=RUBRIC, due_at=due(9), targets=[{"group_id": group}])
    me = uid("aysel")
    sid = s.post(f"/api/assignments/{a['id']}/submit", {"text": "Tam"}).json["id"]
    assert s.post(f"/api/assignments/{a['id']}/comments", {"body": "Bəli"}).status == 200
    assert lead.post(f"/api/assignments/{a['id']}/comments?student={me}", {"body": "Əla"}).status == 200
    assert lead.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "rubric_marks": [0, 0], "feedback": "Əla"}).status == 200
    assert lead.post(f"/api/submissions/{sid}/revision", {"version_no": 1, "note": "Yaxşı"}).status == 200
    assert s.post(f"/api/assignments/{a['id']}/submit", {"text": "Yoxdur"}).status == 200
    r = lead.post(f"/api/submissions/{sid}/grade", {"version_no": 2, "rubric_marks": [1, 1], "score": 1.5, "score_reason": "Tam", "feedback": "Bəli"})
    assert r.status == 200, r.text
    assert lead.post(f"/api/submissions/{sid}/return").status == 200
    waiting = assignment(lead, course, title="Yaxşı", due_at=due(9), targets=[{"group_id": group}])
    assert s.post(f"/api/assignments/{waiting['id']}/submit", {"text": "Əla"}).status == 200
    post = lead.post(f"/api/courses/{course}/posts", {"body": "Əla", "targets": [{"group_id": group}]})
    assert post.status == 200, post.text
    return {"lead": lead, "s": s, "head": app_db.client("dept_head"), "course": course, "group": group, "a": a["id"], "sid": sid,
            "waiting": waiting["id"], "post": post.json["id"], "me": me}


def get(client, path: str, lang: str):
    r = client.get(path, lang=lang)
    assert r.status == 200, (path, lang, r.text)
    return r.json


def rubric_of(x) -> tuple[list, list, list]:
    x = json.loads(x) if isinstance(x, str) else x          # a teacher's list carries the rubric as stored
    return ([c["title"] for c in x["criteria"]], [[lv["title"] for lv in c["levels"]] for c in x["criteria"]],
            [c.get("text") for c in x["criteria"]] + [lv.get("text") for c in x["criteria"] for lv in c["levels"] if lv.get("text")])


def named(path: str, rows: list, key: str, value: int) -> dict:
    hit = [x for x in rows if x[key] == value]
    assert len(hit) == 1, (path, value)
    return hit[0]


def components(view: dict) -> dict:
    return {x["key"]: x["name"] for x in view["components"]}


@pytest.mark.parametrize("lang", LANGS)
def test_an_assignment_and_its_rubric_come_back_as_typed(w, lang):
    for who in ("lead", "s"):
        v = get(w[who], f"/api/assignments/{w['a']}", lang)
        assert (v["title"], v["body"]) == ("Referat", "Bəli") and rubric_of(v["rubric"]) == (CRITERIA, LEVELS, ["Bəli", None, "Əla"]), who
        assert v["course"] == S(COURSE, lang), "the course's name is the catalogue's"
        x = named("list", get(w[who], f"/api/courses/{w['course']}/assignments", lang), "id", w["a"])
        assert x["title"] == "Referat" and x.get("body", "Bəli") == "Bəli", who
        assert who == "s" or rubric_of(x["rubric"])[:2] == (CRITERIA, LEVELS)
    st = get(w["lead"], f"/api/assignments/{w['a']}/status", lang)
    assert (st["title"], st["body"]) == ("Referat", "Bəli") and rubric_of(st["rubric"])[:2] == (CRITERIA, LEVELS)
    assert components(st)["Sərbəst iş 2"] == S("Sərbəst iş 2", lang) != "Sərbəst iş 2", "a component's name is translated"
    assert named("status", st["rows"], "student_id", w["me"])["feedback"] == "Bəli"
    mine = get(w["s"], f"/api/assignments/{w['a']}", lang)
    assert mine["state"] == "returned" and mine["submission"]["feedback"] == "Bəli" and mine["submission"]["score_reason"] == "Tam"
    assert [x["text"] for x in mine["versions"]] == ["Yoxdur", "Tam"]


@pytest.mark.parametrize("lang", LANGS)
def test_a_work_its_versions_feedback_and_revision_note_come_back_as_typed(w, lang):
    for who in ("lead", "s"):
        v = get(w[who], f"/api/submissions/{w['sid']}", lang)
        assert (v["feedback"], v["score_reason"], v["revision_note"]) == ("Bəli", "Tam", "Yaxşı"), who
        assert [x["text"] for x in v["versions"]] == ["Yoxdur", "Tam"] and v["state"] == "returned", who
    v = get(w["lead"], f"/api/submissions/{w['sid']}", lang)
    assert [(x["note"], x["feedback"]) for x in v["revisions"]] == [("Yaxşı", "Əla")]
    x = named("submissions", get(w["lead"], f"/api/assignments/{w['a']}/submissions", lang), "id", w["sid"])
    assert (x["title"], x["feedback"], x["score_reason"]) == ("Referat", "Bəli", "Tam") and [v["text"] for v in x["versions"]] == ["Yoxdur", "Tam"]


@pytest.mark.parametrize("lang", LANGS)
def test_my_work_classes_the_review_queue_and_the_department_keep_the_title(w, lang):
    work = get(w["s"], "/api/me/work", lang)
    x = named("me/work", work["items"], "id", w["a"])
    assert x["title"] == "Referat" and x["submission"]["feedback"] == "Bəli" and x["course"] == S(COURSE, lang) and x["tab"] == "returned"
    assert named("me/work", work["items"], "id", w["waiting"])["title"] == "Yaxşı"
    page = get(w["lead"], f"/api/classes/{w['course']}/{w['group']}", lang)
    assert named("class", page["assignments"], "id", w["a"])["title"] == "Referat" and page["course"]["name"] == S(COURSE, lang)
    assert components(page)["Sərbəst iş 2"] == S("Sərbəst iş 2", lang)
    assert any(c["course"] == S(COURSE, lang) for c in get(w["lead"], "/api/classes", lang)["cards"])
    queue, n = [], 1
    while True:
        r = get(w["lead"], f"/api/classes/review?page={n}", lang)
        queue += r["items"]
        if n >= r["pages"]:
            break
        n += 1
    item = named("review", queue, "assignment_id", w["waiting"])
    assert item["title"] == "Yaxşı" and item["course"] == S(COURSE, lang)
    head = get(w["head"], f"/api/classes/department/{w['course']}", lang)
    assert named("department", head["assignments"], "id", w["a"])["title"] == "Referat" and head["course"] == S(COURSE, lang)
    assert named("sources", get(w["lead"], f"/api/courses/{w['course']}/assignments/sources", lang)["items"], "id", w["a"])["title"] == "Referat"


@pytest.mark.parametrize("lang", LANGS)
def test_comments_and_posts_come_back_as_typed(w, lang):
    assert [c["body"] for c in get(w["s"], f"/api/assignments/{w['a']}/comments", lang)["comments"]] == ["Bəli", "Əla"]
    assert [c["body"] for c in get(w["lead"], f"/api/assignments/{w['a']}/comments?student={w['me']}", lang)["comments"]] == ["Bəli", "Əla"]
    for who in ("lead", "s"):
        assert named("posts", get(w[who], f"/api/courses/{w['course']}/posts", lang)["items"], "id", w["post"])["body"] == "Əla", who


@pytest.mark.parametrize("lang", LANGS)
def test_a_notification_keeps_the_typed_text_and_translates_its_title(w, lang):
    """The post's text and the course's name (a bare Lit) as written; the title is the catalogue's, the course in it as written."""
    told = get(w["s"], "/api/notifications", lang)["items"]
    post = next(n for n in told if n["kind"] == "announcement" and n["link"] == f"/student/course/{w['course']}")
    assert post["body"] == "Əla" and post["title"] == S("Yeni elan: {course}", lang, course=Lit(COURSE)) != S("Yeni elan: {course}", "az", course=Lit(COURSE))
    code = q("SELECT code FROM courses WHERE id=?", (w["course"],))[0]["code"]          # MRG-SEC-8: a grade notice names the code only
    back = [n for n in told if n["title"] == S("{code} fənnində işiniz qaytarıldı", lang, code=Lit(code)) and n["link"] == f"/student/work/{w['a']}"]
    assert [n["body"] for n in back] == [S("Sistemə daxil olub baxın.", lang)] and "Referat" not in back[0]["title"]


def test_the_e_mail_and_the_push_copies_keep_the_typed_text(w, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")
    since = {t: q(f"SELECT COALESCE(MAX(id), 0) m FROM {t}")[0]["m"] for t in ("outbox", "push_outbox")}  # nosec B608
    assert w["lead"].post(f"/api/courses/{w['course']}/posts", {"body": "Yaxşı", "targets": [{"group_id": w["group"]}]}).status == 200
    mail = q("SELECT params FROM outbox WHERE id > ? AND user_id = ?", (since["outbox"], w["me"]))
    push = q("SELECT kind, topic, payload FROM push_outbox WHERE id > ? AND user_id = ?", (since["push_outbox"], w["me"]))
    assert len(mail) == 1 and len(push) == 1
    for lang in LANGS:
        subject, text = comms.render("notification", json.loads(mail[0]["params"]), lang, "https://zeka.test")
        assert subject == S("Yeni elan: {course}", lang, course=Lit(COURSE)) and text.split("\n")[2] == "Yaxşı"
        msg = json.loads(comms._message(push[0], lang))
        assert msg["body"] == "Yaxşı" and msg["title"] == subject


def test_a_crowd_told_by_the_fan_out_job_reads_the_typed_text(app_db):
    """More than FANOUT_NOW recipients: the request queues the intent, the job writes the rows: the text stays as written."""
    ids = [r["id"] for r in q("SELECT id FROM users WHERE role='student' ORDER BY id LIMIT ?", (comms.FANOUT_NOW + 1,))]
    assert len(ids) > comms.FANOUT_NOW
    c = store.connect()
    try:
        assert comms.notify_many(c, ids, "announcement", T3("Yeni elan: {course}", course=Lit("Sinif")), Lit("Bəli"), "/student/course/99999") == len(ids)
        c.commit()
        while q("SELECT 1 FROM notify_fanout"):
            comms.fanout(c)
    finally:
        c.close()
    got = q("SELECT body FROM notifications WHERE link='/student/course/99999' AND kind='announcement' AND user_id IN "
            f"({','.join('?' * len(ids))})", tuple(ids))           # nosec B608
    assert len(got) == len(ids) and {json.dumps(json.loads(r["body"]), ensure_ascii=False) for r in got} == {json.dumps(lit3("Bəli"), ensure_ascii=False)}


def test_a_title_typed_like_an_i18n_literal_stays_as_written_in_every_copy(w, monkeypatch):
    """A Lit parameter is never parsed as an i18n JSON literal: a title typed as '{"az": …}' reads the same in the
    notification's title in every language, in the e-mail and in the push (acceptance, round 2, problem 1)."""
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")
    run("UPDATE users SET prefs=? WHERE id=?", (json.dumps({"email": {"announcement": True, "assignment": True}}), w["me"]))
    typed = '{"az":"A1","en":"B1","ru":"C1"}'
    since = {t: q(f"SELECT COALESCE(MAX(id), 0) m FROM {t}")[0]["m"] for t in ("outbox", "push_outbox", "notifications")}  # nosec B608
    a = assignment(w["lead"], w["course"], title=typed, due_at=due(9), targets=[{"group_id": w["group"]}])
    assert w["lead"].post(f"/api/courses/{w['course']}/posts", {"body": typed, "targets": [{"group_id": w["group"]}]}).status == 200
    for lang in ("az", *LANGS):
        told = [n for n in get(w["s"], "/api/notifications", lang)["items"] if n["id"] > since["notifications"]]
        new = next(n for n in told if n["link"] == f"/student/work/{a['id']}")
        assert new["title"] == S("Yeni tapşırıq: {title}", lang, title=Lit(typed)) and new["title"].endswith(typed), lang
        assert next(n for n in told if n["kind"] == "announcement")["body"] == typed, lang
        mail = q("SELECT kind, params FROM outbox WHERE id > ? AND user_id = ? ORDER BY id", (since["outbox"], w["me"]))
        push = q("SELECT kind, topic, payload FROM push_outbox WHERE id > ? AND user_id = ? ORDER BY id", (since["push_outbox"], w["me"]))
        assert [m["kind"] for m in mail] == [p["kind"] for p in push] == ["assignment", "announcement"]
        subject, _ = comms.render("notification", json.loads(mail[0]["params"]), lang, "https://zeka.test")
        assert subject == new["title"] and json.loads(comms._message(push[0], lang))["title"] == new["title"]
        assert comms.render("notification", json.loads(mail[1]["params"]), lang, "https://zeka.test")[1].split("\n")[2] == typed
        assert json.loads(comms._message(push[1], lang))["body"] == typed


GONE = {"Tapşırıq tapılmadı": {"en": "Assignment not found", "ru": "Задание не найдено"},
        "Göndəriş tapılmadı": {"en": "Submission not found", "ru": "Работа не найдена"},
        "Sinif tapılmadı": {"en": "Class not found", "ru": "Класс не найден"},
        "Elan tapılmadı": {"en": "Announcement not found", "ru": "Объявление не найдено"}}


@pytest.mark.parametrize("lang", ("az", *LANGS))
def test_an_assignment_a_work_a_class_and_a_post_that_are_not_there_say_so_in_the_reader_s_language(app_db, lang):
    """CR-ACC-2: classwork's 404 messages come from the catalogue like «Fənn tapılmadı» does, not in Azerbaijani only."""
    lead, s = app_db.client("teacher"), student(app_db, "aysel")
    course = q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]
    for who, method, path, body, key in ((s, "GET", "/api/assignments/99999999", None, "Tapşırıq tapılmadı"),
                                         (lead, "GET", "/api/assignments/99999999", None, "Tapşırıq tapılmadı"),
                                         (s, "GET", "/api/submissions/99999999", None, "Göndəriş tapılmadı"),
                                         (lead, "POST", "/api/submissions/99999999/return", {}, "Göndəriş tapılmadı"),
                                         (lead, "GET", f"/api/classes/{course}/99999", None, "Sinif tapılmadı"),
                                         (lead, "PUT", "/api/posts/99999999", {"body": "Əla"}, "Elan tapılmadı"),
                                         (lead, "DELETE", "/api/posts/99999999", None, "Elan tapılmadı")):
        r = who.request(method, path, body, lang=lang)
        assert (r.status, r.json["error"]) == (404, key if lang == "az" else GONE[key][lang]), (method, path, r.text)


def test_every_message_classwork_s_code_writes_is_in_the_english_and_russian_catalogues():
    """CR-ACC-2: i18n lint does not see a message held in a constant or passed as ``missing=``, so this reads every
    Azerbaijani string of the module's code (docstrings aside) and wants each in both catalogues. The journal's
    change-log reasons are stored text in the university's language, shown as written, like a reason a teacher types."""
    import ast
    import re
    from pathlib import Path

    from zeka.modules.classwork import service as cw

    root = Path(cw.__file__).parent
    cat = {lg: json.loads((root.parents[1] / "core" / "locales" / f"{lg}.json").read_text(encoding="utf-8")) for lg in LANGS}
    az, stored = re.compile(r"[əğıöüçşƏĞİÖÜÇŞ]"), set(cw.REASONS.values())
    missing = []
    for f in sorted(root.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        missing += [f"{f.name}:{n.lineno} {n.value}" for n in ast.walk(tree)
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and n.value not in stored
                    and az.search(n.value) and " " in n.value.strip() and not all(cat[lg].get(n.value) for lg in LANGS)]
    assert not missing, missing
