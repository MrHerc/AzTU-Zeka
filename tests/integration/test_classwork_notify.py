"""Task 50 (CW-31; decisions.md §4; SA-06, SA-07, SA-33): every classwork event's notification, row by row of the table:
who is told and who is not, its kind, its channels (in the portal always; push for each, e-mail only where the table
says so by default) and a link that opens a page the recipient can read. No channel ever carries a score, a feedback, a
comment, a revision note or a file name; a push stays under 3 KB. An unpublished (scheduled or draft) assignment tells
nobody: not its extension, its new due time, a comment, a reminder or the teacher's «Xatırlat»."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, uid, upload
from tests.integration.pushfake import Browser
from zeka.core import clock
from zeka.legacy import store
from zeka.modules.classwork import service as classwork

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ("2.75", "2,75", "Gizli rəy ABC", "Gizli şərh XYZ", "Gizli qeyd QRS", "gizli-tələbə", "gizli-müəllim")
PAGES = [re.compile("^" + re.sub(r":\w+", "[^/]+", p) + "$")
         for f in (ROOT / "frontend" / "js").glob("*.js") for p in re.findall(r'route\("([^"]+)"', f.read_text(encoding="utf-8"))]


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "CW-701")
    for name in ("aysel", "s002", "s003", "rauf", "leyla", "elcin"):
        run("UPDATE users SET email=?, prefs='{}' WHERE id=?", (f"{name}@aztu.test", uid(name)))
    for who in ("s1", "s2", "s3", "ta"):
        assert k[who].post("/api/push/subscribe", Browser().json()).status == 200
    return k


@pytest.fixture(autouse=True)
def relay(monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")


def mark() -> dict:
    return {t: q(f"SELECT COALESCE(MAX(id), 0) m FROM {t}")[0]["m"] for t in ("notifications", "outbox", "push_outbox")}  # nosec B608


def sent(since: dict) -> dict:
    """What the event wrote after ``since``: the notifications, and who got an e-mail and a push, by username."""
    notes = q("SELECT u.username, n.kind, n.title, n.body, n.link FROM notifications n JOIN users u ON u.id = n.user_id WHERE n.id > ?",
              (since["notifications"],))
    mails = q("SELECT u.username, o.kind, o.params FROM outbox o JOIN users u ON u.id = o.user_id WHERE o.id > ?", (since["outbox"],))
    pushes = q("SELECT u.username, p.kind, p.payload FROM push_outbox p JOIN users u ON u.id = p.user_id WHERE p.id > ?",
               (since["push_outbox"],))
    for text in [n["title"] + n["body"] for n in notes] + [m["params"] for m in mails] + [p["payload"] for p in pushes]:
        assert not [s for s in SECRETS if s in text], text            # SA-33: never a score, a text a person wrote or a file name
    assert all(len(p["payload"].encode()) <= 3072 for p in pushes)
    for n in notes:
        path = n["link"].split("?")[0]
        assert any(p.match(path) for p in PAGES), f"{n['link']} opens no page"
    return {"to": sorted(n["username"] for n in notes), "kinds": {n["kind"] for n in notes}, "links": {n["link"] for n in notes},
            "mail": sorted(m["username"] for m in mails), "push": sorted(p["username"] for p in pushes)}


def opens(client, link: str):
    """The student's link opens their own assignment page (its data answers 200)."""
    m = re.fullmatch(r"/student/work/(\d+)", link)
    assert m and client.get(f"/api/assignments/{m.group(1)}").status == 200


def test_a_new_assignment_tells_its_group_s_students_in_the_portal_and_by_push(k):
    m = mark()
    a = assignment(k["ta"], k["course"], title="Seminar işi")
    got = sent(m)
    assert got == {"to": ["aysel"], "kinds": {"assignment"}, "links": {f"/student/work/{a['id']}"}, "mail": [], "push": ["aysel"]}
    opens(k["s1"], f"/student/work/{a['id']}")
    m = mark()
    whole = assignment(k["lead"], k["course"], title="Bütün axın")
    got = sent(m)
    assert got["to"] == ["aysel", "s002", "s003"] and got["push"] == ["aysel", "s002", "s003"] and got["mail"] == []
    k["a"], k["whole"] = a, whole


def test_a_moved_due_time_and_an_extension_tell_the_students_it_moves(k):
    m = mark()
    k["due"] = due(5)
    r = k["lead"].put(f"/api/assignments/{k['whole']['id']}", {"due_at": k["due"]})
    assert r.status == 200, r.text
    got = sent(m)
    assert got["to"] == ["aysel", "s002", "s003"] and got["kinds"] == {"assignment"} and got["mail"] == [] and len(got["push"]) == 3
    m = mark()
    assert k["tb"].post(f"/api/assignments/{k['whole']['id']}/extend", {"student_id": uid("s002"), "due_at": due(8)}).status == 200
    got = sent(m)
    assert got == {"to": ["s002"], "kinds": {"assignment"}, "links": {f"/student/work/{k['whole']['id']}"}, "mail": [], "push": ["s002"]}
    opens(k["s2"], f"/student/work/{k['whole']['id']}")


def test_a_returned_score_and_a_revision_tell_the_student_by_every_channel_without_the_score(k, pdf_bytes):
    a = k["a"]
    f = upload(k["s1"], "gizli-tələbə.pdf", pdf_bytes).json
    r = k["s1"].post(f"/api/assignments/{a['id']}/submit", {"text": "Mənim işim", "file_ids": [f["id"]]})
    assert r.status == 200
    sid = r.json["id"]
    m = mark()
    assert k["ta"].post(f"/api/submissions/{sid}/grade", {"score": 2.75, "feedback": "Gizli rəy ABC", "version_no": 1}).status == 200
    assert sent(m)["to"] == [], "a score not returned yet tells nobody (SA-06)"
    m = mark()
    assert k["ta"].post(f"/api/submissions/{sid}/return").status == 200
    got = sent(m)
    assert got == {"to": ["aysel"], "kinds": {"grade"}, "links": {f"/student/work/{a['id']}"}, "mail": ["aysel"], "push": ["aysel"]}
    m = mark()
    r = k["ta"].post(f"/api/submissions/{sid}/revision", {"note": "Gizli qeyd QRS", "due_at": due(9), "version_no": 1})
    assert r.status == 200, r.text
    got = sent(m)
    assert got == {"to": ["aysel"], "kinds": {"grade"}, "links": {f"/student/work/{a['id']}"}, "mail": ["aysel"], "push": ["aysel"]}
    opens(k["s1"], f"/student/work/{a['id']}")


def test_a_comment_tells_the_other_side_only(k):
    a = k["a"]
    m = mark()
    assert k["ta"].post(f"/api/assignments/{a['id']}/comments?student={uid('aysel')}", {"body": "Gizli şərh XYZ"}).status == 200
    got = sent(m)
    assert got == {"to": ["aysel"], "kinds": {"comment"}, "links": {f"/student/work/{a['id']}"}, "mail": [], "push": ["aysel"]}
    m = mark()
    assert k["s1"].post(f"/api/assignments/{a['id']}/comments", {"body": "Gizli şərh XYZ"}).status == 200
    got = sent(m)
    link = f"/teacher/grade/{a['id']}?student={uid('aysel')}"
    assert got == {"to": ["leyla", "rauf"], "kinds": {"comment"}, "links": {link}, "mail": [], "push": ["leyla"]}, \
        "the teachers who cover the student (the seminar's and the lecturer), never the other group's"
    assert k["ta"].get(f"/api/assignments/{a['id']}/status").status == 200, "the teacher's link opens their grading page's data"


def test_an_announcement_tells_its_readers_with_a_short_text(k):
    m = mark()
    r = k["tb"].post(f"/api/courses/{k['course']}/posts", {"body": "Sabah dərs 10:00-da başlayır. " * 10})
    assert r.status == 200
    got = sent(m)
    assert got == {"to": ["s002"], "kinds": {"announcement"}, "links": {f"/student/course/{k['course']}"}, "mail": [], "push": ["s002"]}
    assert len(json.loads(q("SELECT body FROM notifications WHERE kind='announcement' ORDER BY id DESC LIMIT 1")[0]["body"])["ru"]) <= 140


def test_a_due_time_reminder_and_the_teacher_s_remind(k, monkeypatch):
    whole = k["whole"]
    when = datetime.strptime(k["due"], "%Y-%m-%dT%H:%M") - timedelta(hours=24)
    monkeypatch.setattr(clock, "now", lambda: when.replace(tzinfo=clock.zone()).astimezone(timezone.utc))
    # the demo's own assignments (CW-53) are due in the same days: out of this count, archived for the run
    demo = [r["id"] for r in q("SELECT id FROM assignments WHERE active=1 AND course_id<>?", (k["course"],))]
    run(f"UPDATE assignments SET active=0 WHERE id IN ({','.join(map(str, demo)) or 0})")  # nosec B608
    m = mark()
    c = store.connect()
    try:
        classwork.remind(c)
    finally:
        c.close()
        run(f"UPDATE assignments SET active=1 WHERE id IN ({','.join(map(str, demo)) or 0})")  # nosec B608
    got = sent(m)
    assert got == {"to": ["aysel", "s003"], "kinds": {"deadline"}, "links": {f"/student/work/{whole['id']}"}, "mail": ["aysel", "s003"],
                   "push": ["aysel", "s003"]}, "the 24-hour tier, e-mailed; s002's due time was extended"
    monkeypatch.undo()
    m = mark()
    r = k["lead"].post(f"/api/assignments/{whole['id']}/remind", {"student_ids": [uid("s003")]})
    assert r.status == 200 and r.json["sent"] == 1
    got = sent(m)
    assert got == {"to": ["s003"], "kinds": {"deadline"}, "links": {f"/student/work/{whole['id']}"}, "mail": [], "push": ["s003"]}
    opens(k["s3"], f"/student/work/{whole['id']}")


def test_an_unpublished_assignment_tells_nobody(k):
    a = assignment(k["lead"], k["course"], title="Planlı tapşırıq")
    run("UPDATE assignments SET published_at=NULL, publish_at=? WHERE id=?", (store.iso(store.now() + timedelta(days=2)), a["id"]))
    m = mark()
    assert k["lead"].post(f"/api/assignments/{a['id']}/extend", {"student_id": uid("s003"), "due_at": due(9)}).status == 200
    assert k["lead"].put(f"/api/assignments/{a['id']}", {"due_at": due(8)}).status == 200
    assert k["lead"].post(f"/api/assignments/{a['id']}/comments?student={uid('s003')}", {"body": "Qaralama haqqında"}).status == 200
    r = k["lead"].post(f"/api/assignments/{a['id']}/remind", {"student_ids": [uid("s003")]})
    assert r.status == 409
    c = store.connect()
    try:
        classwork.remind(c)
    finally:
        c.close()
    assert sent(m)["to"] == []
