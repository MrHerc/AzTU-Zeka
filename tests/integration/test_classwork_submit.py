"""Task 50 (CW-11; SA-06, SA-20): handing work in. A version holds a text and up to ten of the student's own classwork
files (50 MB together) that no other work holds; a later version may hand the same files in again. A graded work takes
no new version until it is sent back for revision; its score and feedback reach the student in no answer until it is
returned. An extension moves the due time that "late" and "refuse" use. Each version gets a receipt, the SHA-256 of
what was handed in and when; the teacher's view recomputes it, so a change made around the append-only triggers shows."""
import json
import threading

import pytest

from tests.integration.classfix import assignment, build_class, due, q, run, student, uid, upload
from zeka.legacy import store


@pytest.fixture(scope="module")
def course(app_db):
    return q("SELECT id FROM courses WHERE code='ELM-2105'")[0]["id"]


@pytest.fixture(scope="module")
def teacher(app_db):
    return app_db.client("teacher")


def pdf(tag: str, size: int = 2000) -> bytes:
    return store.demo_pdf([tag]) + b"%" * size


def fake_file(owner: int, size: int, tag: str) -> int:
    """A classwork upload's row (its size is what the limits read)."""
    return run("INSERT INTO files(owner_id,filename,mime,size,sha256,path,created_at,purpose,scan) VALUES(?,?,?,?,?,?,?,'submission','basic')",
               (owner, f"{tag}.pdf", "application/pdf", size, tag * 4, tag * 4 + ".bin", store.iso(store.now())))


def test_ten_files_at_most_fifty_megabytes_together_and_only_one_s_own(app_db, course, teacher):
    s, other = student(app_db, "aysel"), student(app_db, "s002")
    a = assignment(teacher, course, title="Çox fayl")["id"]
    me = uid("aysel")
    ids = [fake_file(me, 1000, f"{i:02x}" * 8) for i in range(11)]
    r = s.post(f"/api/assignments/{a}/submit", {"file_ids": ids})
    assert r.status == 400 and "10" in r.json["error"]
    big = [fake_file(me, 20 * 2 ** 20, f"b{i}" * 16) for i in range(3)]
    r = s.post(f"/api/assignments/{a}/submit", {"file_ids": big})
    assert r.status == 400 and "50 MB" in r.json["error"]
    theirs = upload(other, "onun.pdf", pdf("onun")).json["id"]
    assert s.post(f"/api/assignments/{a}/submit", {"file_ids": [theirs]}).status == 400
    for bad in ({"file_ids": "1"}, {"file_ids": [True]}, {"file_ids": [0]}, {"text": ["x"]}, {"text": "x" * 20001}, {}):
        assert s.post(f"/api/assignments/{a}/submit", bad).status == 400, bad
    mine = [upload(s, f"{i}.pdf", pdf(f"mine{i}")).json["id"] for i in range(2)]
    v1 = s.post(f"/api/assignments/{a}/submit", {"text": "Birinci", "file_ids": mine})
    assert v1.status == 200 and v1.json["version_no"] == 1
    third = upload(s, "3.pdf", pdf("mine3")).json["id"]
    v2 = s.post(f"/api/assignments/{a}/submit", {"text": "İkinci", "file_ids": [mine[0], third]})
    assert v2.status == 200 and v2.json["version_no"] == 2, "a later version hands the same file in again"
    b = assignment(teacher, course, title="Başqa iş")["id"]
    assert s.post(f"/api/assignments/{b}/submit", {"file_ids": [mine[0]]}).status == 400, "never with another work"
    page = s.get(f"/api/assignments/{a}").json
    assert [v["version_no"] for v in page["versions"]] == [2, 1]
    assert [f["id"] for f in page["versions"][0]["files"]] == [mine[0], third] and page["versions"][1]["text"] == "Birinci"
    assert all(f["scan"] == "basic" for v in page["versions"] for f in v["files"])


def returned(sid: int):
    run("UPDATE submissions SET returned_at=graded_at, returned_by=graded_by WHERE id=?", (sid,))


def test_an_unreturned_score_reaches_the_student_in_no_answer(app_db, course, teacher):
    """SA-06: the list, the assignment page, the submission, "My work" (with a week), the notifications and the export."""
    s = student(app_db, "aysel")
    a = assignment(teacher, course, title="Gizli bal", max_score=3)["id"]
    sid = s.post(f"/api/assignments/{a}/submit", {"text": "cavab"}).json["id"]
    assert teacher.post(f"/api/submissions/{sid}/grade", {"version_no": 1, "score": 2.75, "feedback": "Gizli rəy mətni"}).status == 200
    week = store.now().date().isoformat()
    answers = {"list": s.get(f"/api/courses/{course}/assignments"), "page": s.get(f"/api/assignments/{a}"),
               "submission": s.get(f"/api/submissions/{sid}"), "work": s.get("/api/me/work"),
               "week": s.get(f"/api/me/work?from={week}&to=2099-01-01"), "notes": s.get("/api/notifications"),
               "export": s.get("/api/me/export"), "again": s.post(f"/api/assignments/{a}/submit", {"text": "yenisi"})}
    for name, r in answers.items():
        assert r.status in (200, 400), name
        assert "2.75" not in r.text and "Gizli rəy" not in r.text, name
    assert answers["again"].status == 400, "graded: no new version"
    assert answers["page"].json["state"] == answers["submission"].json["state"] == "submitted"
    mine = [x for x in answers["work"].json["items"] if x["id"] == a][0]
    assert mine["state"] == "submitted" and set(mine["submission"]) & {"score", "feedback", "graded_at", "graded_by"} == set()
    exported = [x for x in answers["export"].json["tables"]["submissions"] if x["id"] == sid][0]
    assert exported["score"] is None and exported["feedback"] is None
    returned(sid)
    page = s.get(f"/api/assignments/{a}").json
    assert page["state"] == "returned" and page["submission"]["score"] == 2.75 and page["submission"]["feedback"] == "Gizli rəy mətni"
    assert s.post(f"/api/assignments/{a}/submit", {"text": "dəyişdim"}).status == 400, "a returned work does not change"


def test_an_unreturned_score_never_reaches_a_published_journal_cell(app_db, monkeypatch):
    """SA-06 (SEC-CW-1): once the teacher publishes the component's column, the student reads that cell in /api/grades (and
    the grades webhook hears it): a score graded and not returned stays out of it until it is returned; a draft cell
    still holds every graded work (the teacher's own view)."""
    from zeka.modules.integration import webhooks
    k = build_class(app_db, "CW-602")
    lead, s1, cid = k["lead"], k["s1"], k["course"]
    heard: list = []
    monkeypatch.setattr(webhooks, "emit", lambda c, event, data: heard.append(event))

    def published() -> float | None:
        course = next(x for x in s1.get("/api/grades").json["courses"] if x["id"] == cid)
        return next(i["score"] for i in course["items"] if i["name"] == "Sərbəst iş 2")

    first = assignment(lead, cid, title="Birinci iş", max_score=3)["id"]
    w1 = s1.post(f"/api/assignments/{first}/submit", {"text": "v"}).json["id"]
    assert lead.post(f"/api/submissions/{w1}/grade", {"version_no": 1, "score": 1}).status == 200
    assert lead.post(f"/api/submissions/{w1}/return").status == 200
    assert lead.post(f"/api/journal/courses/{cid}/grades/publish", {}).status == 200
    assert published() == 1
    second = assignment(lead, cid, title="İkinci iş", max_score=3)["id"]
    w2 = s1.post(f"/api/assignments/{second}/submit", {"text": "v"}).json["id"]
    heard.clear()
    assert lead.post(f"/api/submissions/{w2}/grade", {"version_no": 1, "score": 1.75}).status == 200
    assert published() == 1 and "1.75" not in s1.get("/api/grades").text and "2.75" not in s1.get("/api/grades").text
    assert not heard and not q("SELECT 1 FROM grade_changes WHERE user_id=? AND course_id=? AND new_score=2.75", (uid("aysel"), cid))
    s2 = k["s2"]
    w3 = s2.post(f"/api/assignments/{second}/submit", {"text": "v"}).json["id"]
    assert lead.post(f"/api/submissions/{w3}/grade", {"version_no": 1, "score": 2}).status == 200
    assert q("SELECT score, status FROM grades WHERE user_id=? AND course_id=? AND component='Sərbəst iş 2'", (uid("s002"), cid))[0] == \
        {"score": 2, "status": "draft"}, "a draft cell holds the graded work"
    assert lead.post(f"/api/assignments/{second}/grades", {"grades": [{"student_id": uid("aysel"), "version_no": 1, "score": 2}]}).status == 200
    assert published() == 1, "the bulk score too"
    assert lead.post(f"/api/submissions/{w2}/return").status == 200
    assert published() == 3 and heard == ["grade.published"], "the published total moves at the return"
    assert q("SELECT 1 FROM grade_changes WHERE user_id=? AND course_id=? AND old_score=1 AND new_score=3", (uid("aysel"), cid))


def test_an_extension_moves_the_due_time_of_late_and_refuse(app_db, course, teacher):
    s, g = student(app_db, "aysel"), student(app_db, "s002")
    a = assignment(teacher, course, title="Uzadılmış", due_at=due(-1), late_rule="refuse")["id"]
    assert s.post(f"/api/assignments/{a}/submit", {"text": "gec"}).status == 409
    t = store.iso(store.now())
    run("INSERT INTO assignment_extensions(assignment_id,student_id,due_at,granted_by,granted_at) VALUES(?,?,?,?,?)",
        (a, uid("aysel"), due(2), uid("rauf"), t))
    r = s.post(f"/api/assignments/{a}/submit", {"text": "vaxtında"})
    assert r.status == 200 and r.json["late"] == 0
    assert s.get(f"/api/assignments/{a}").json["due_at"] == due(2)[:16]
    assert g.post(f"/api/assignments/{a}/submit", {"text": "gec"}).status == 409, "one student's extension only"
    run("INSERT INTO assignment_extensions(assignment_id,group_id,due_at,granted_by,granted_at) VALUES(?,?,?,?,?)",
        (a, q("SELECT group_id FROM users WHERE username='s002'")[0]["group_id"], due(1), uid("rauf"), t))
    assert g.post(f"/api/assignments/{a}/submit", {"text": "qrupla"}).json["late"] == 0, "the group's"


def test_two_submissions_at_once_get_two_version_numbers(app_db, course, teacher):
    a = assignment(teacher, course, title="Eyni anda")["id"]
    clients = [student(app_db, "s003") for _ in range(4)]
    out: list = []
    threads = [threading.Thread(target=lambda c=c, i=i: out.append(c.post(f"/api/assignments/{a}/submit", {"text": f"v{i}"})))
               for i, c in enumerate(clients)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert sorted(r.status for r in out) == [200] * 4
    assert sorted(r.json["version_no"] for r in out) == [1, 2, 3, 4]
    assert q("SELECT COUNT(*) n FROM submission_versions v JOIN submissions s ON s.id=v.submission_id WHERE s.assignment_id=?", (a,))[0]["n"] == 4


def test_a_revision_takes_a_new_version_and_clears_itself(app_db, course, teacher):
    s = student(app_db, "aysel")
    a = assignment(teacher, course, title="Yenidən işlə")["id"]
    sid = s.post(f"/api/assignments/{a}/submit", {"text": "ilk"}).json["id"]
    run("UPDATE submissions SET revision_at=?, revision_note='Düsturları yazın', revision_due=? WHERE id=?",
        (store.iso(store.now()), due(5), sid))              # sent back for revision (CW-21)
    page = s.get(f"/api/assignments/{a}").json
    assert page["state"] == "revision" and page["submission"]["revision_note"] == "Düsturları yazın" and page["due_at"] == due(5)[:16]
    r = s.post(f"/api/assignments/{a}/submit", {"text": "düzəltdim"})
    assert r.status == 200 and r.json["version_no"] == 2 and r.json["state"] == "submitted" and r.json["revision_at"] is None


def test_the_receipt_is_the_student_s_proof_and_shows_a_change_behind_the_triggers(app_db, course, teacher):
    """SA-20: the receipt comes in the answer and in the notification; the teacher's view recomputes it."""
    s = student(app_db, "aysel")
    a = assignment(teacher, course, title="Qəbz")["id"]
    f = upload(s, "qebz.pdf", pdf("qebz")).json["id"]
    r = s.post(f"/api/assignments/{a}/submit", {"text": "R = U / I", "file_ids": [f]})
    receipt, sid = r.json["receipt"], r.json["id"]
    assert len(receipt) == 64 and receipt in json.dumps(s.get("/api/notifications").json, ensure_ascii=False)
    v = teacher.get(f"/api/submissions/{sid}").json["versions"][0]
    assert v["receipt"] == receipt and v["receipt_ok"] is True
    c = store.connect()
    try:
        c.executescript("DROP TRIGGER submission_versions_no_update;"
                        f"UPDATE submission_versions SET submitted_at='2026-01-01T00:00:00' WHERE submission_id={sid};"
                        "CREATE TRIGGER submission_versions_no_update BEFORE UPDATE ON submission_versions "
                        "BEGIN SELECT RAISE(ABORT, 'submission_versions is append-only'); END;")
    finally:
        c.close()
    assert teacher.get(f"/api/submissions/{sid}").json["versions"][0]["receipt_ok"] is False
    with pytest.raises(Exception, match="append-only"):
        run("UPDATE submission_versions SET text='başqa' WHERE submission_id=?", (sid,))
    with pytest.raises(Exception, match="append-only"):
        run("DELETE FROM submission_versions WHERE submission_id=?", (sid,))
