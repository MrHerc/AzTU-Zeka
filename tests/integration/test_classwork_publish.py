"""Task 50 (CW-44; SA-07): a draft and a scheduled assignment. Until it is published nobody but its teachers sees it: the
student's list, "My work", the schedule's deadlines, its page, its files, its thread and handing in are all 404, and no
notification or reminder goes out. The job publishes a scheduled one once, at its time, and tells its students once."""
from datetime import datetime, timedelta

import pytest

from tests.integration.classfix import assignment, build_class, due, q, upload, uid
from zeka.legacy import store
from zeka.modules.classwork import service


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-441")


def told(user: str, title: str) -> int:
    return len([r for r in q("SELECT title FROM notifications WHERE user_id=?", (uid(user),)) if title in r["title"]])


def hidden_from_students(k, a: dict):
    s1, cid = k["s1"], k["course"]
    assert all(x["id"] != a["id"] for x in s1.get(f"/api/courses/{cid}/assignments").json)
    assert all(x["id"] != a["id"] for x in s1.get("/api/me/work").json["items"])
    assert all(x["id"] != a["id"] for x in s1.get("/api/me/work?from=2000-01-01&to=2100-01-01").json["items"])
    gone = s1.get(f"/api/assignments/{a['id']}")
    assert gone.status == 404 and gone.json == s1.get("/api/assignments/987654321").json, "the same as no such id (SA-03)"
    assert s1.post(f"/api/assignments/{a['id']}/submit", {"text": "x"}).status == 404
    assert s1.get(f"/api/assignments/{a['id']}/comments").status == 404
    assert s1.post(f"/api/assignments/{a['id']}/comments", {"body": "salam"}).status == 404
    for f in a["files"]:
        assert s1.get(f"/api/classwork/files/{f['id']}").status == 404


def test_a_draft_is_its_teachers_only_until_published(k):
    lead = k["lead"]
    badge = k["s1"].get("/api/badges").json["work"]
    fid = upload(lead, "tapsiriq.pdf", b"%PDF-1.4\n" + b"x" * 300).json["id"]
    a = assignment(lead, k["course"], title="Qaralama", draft=True, file_ids=[fid])
    assert a["published_at"] is None and a["publish_at"] is None
    hidden_from_students(k, a)
    assert k["s1"].get("/api/badges").json["work"] == badge, "the home page's count does not see it"
    assert told("aysel", "Qaralama") == 0
    assert lead.get(f"/api/assignments/{a['id']}").status == 200, "its teacher reads it"
    assert lead.post(f"/api/assignments/{a['id']}/remind", {"student_ids": [uid("aysel")]}).status == 409
    r = lead.post(f"/api/assignments/{a['id']}/publish")
    assert r.status == 200 and r.json["published_at"]
    assert told("aysel", "Yeni tapşırıq: Qaralama") == 1 and told("s002", "Yeni tapşırıq: Qaralama") == 1
    assert k["s1"].get(f"/api/assignments/{a['id']}").status == 200
    assert k["s1"].get(f"/api/classwork/files/{fid}").status == 200
    assert k["s1"].get("/api/badges").json["work"] == badge + 1
    assert lead.post(f"/api/assignments/{a['id']}/publish").status == 409, "once"
    assert told("aysel", "Yeni tapşırıq: Qaralama") == 1
    assert k["ta"].post(f"/api/assignments/{a['id']}/publish").status in (403, 409), "another teacher of the course does not publish it"
    assert q("SELECT 1 FROM audit WHERE action='assignment_publish' AND detail LIKE ?", (f"#{a['id']} %",))


def test_a_scheduled_assignment_is_published_once_by_the_job_and_reminds_nobody_before(k):
    lead = k["lead"]
    at = (store.now() + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M")
    a = assignment(lead, k["course"], title="Planlı", publish_at=at, due_at=due(1.2))
    assert a["published_at"] is None and a["publish_at"] == at
    hidden_from_students(k, a)
    c = store.connect()
    try:
        # its 24-hour tier (in 4.8 hours) comes before the publication: nothing goes while it is not published
        service.remind(c, store.now() + timedelta(hours=5))
        assert not q("SELECT 1 FROM classwork_reminders WHERE assignment_id=?", (a["id"],)) and told("aysel", "Planlı") == 0
        assert service.publish_due(c, store.now() + timedelta(hours=5)) == "published 0", "not yet"
        assert service.publish_due(c, datetime.strptime(at, "%Y-%m-%dT%H:%M")) == "published 1"
        assert service.publish_due(c, datetime.strptime(at, "%Y-%m-%dT%H:%M") + timedelta(minutes=5)) == "published 0", "once"
    finally:
        c.close()
    assert told("aysel", "Yeni tapşırıq: Planlı") == 1 and told("s003", "Yeni tapşırıq: Planlı") == 1
    assert k["s1"].get(f"/api/assignments/{a['id']}").status == 200
    assert q("SELECT publish_at FROM assignments WHERE id=?", (a["id"],))[0]["publish_at"] is None


def test_a_schedule_is_checked_and_changes_only_before_publication(k):
    lead, cid = k["lead"], k["course"]
    base = {"title": "Plan", "body": "x", "due_at": due(3), "max_score": 2, "component": "Sərbəst iş 2"}
    past = (store.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    for bad in ({"publish_at": past}, {"publish_at": due(4)}, {"publish_at": "sabah"}, {"draft": "yes"}, {"draft": True, "publish_at": due(1)}):
        assert lead.post(f"/api/courses/{cid}/assignments", {**base, **bad}).status == 400, bad
    a = assignment(lead, cid, title="Qaralamadan plana", draft=True)
    r = lead.put(f"/api/assignments/{a['id']}", {"publish_at": due(1)})
    assert r.status == 200 and r.json["publish_at"] == due(1) and r.json["published_at"] is None
    assert lead.put(f"/api/assignments/{a['id']}", {"due_at": due(0.5)}).status == 400, "a due time before the schedule"
    r = lead.put(f"/api/assignments/{a['id']}", {"draft": True, "publish_at": None})
    assert r.status == 200 and r.json["publish_at"] is None
    b = assignment(lead, cid, title="Dərhal")
    assert b["published_at"] and lead.put(f"/api/assignments/{b['id']}", {"draft": True}).status == 409, "never back to a draft"
