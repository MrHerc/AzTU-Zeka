"""Task 50 (CW-24; SA-08, SA-33, SA-40): a class's announcements. A teacher posts to their own groups (chosen ones within
them), with their files; students only read the posts that are for them today; a file goes only to the students a post
is for and the course's teachers, checked at each download; a deleted post leaves the feed; the readers are told once,
with the post's first 140 characters, a crowd of them by the fan-out job."""
import json

import pytest

from tests.integration.classfix import build_class, q, run, student, uid, upload
from zeka.legacy import store
from zeka.modules.comms import service as comms


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-501")


def feed(client, course: int) -> list[dict]:
    r = client.get(f"/api/courses/{course}/posts")
    assert r.status == 200, r.text
    return r.json["items"]


def told(user: str, course: int) -> list[dict]:
    return q("SELECT title, body, link, kind FROM notifications WHERE user_id=? AND kind='announcement' AND link=?",
             (uid(user), f"/student/course/{course}"))


def test_students_only_read_and_a_post_goes_to_its_groups(k):
    ta, s1, s2 = k["ta"], k["s1"], k["s2"]
    assert s1.post(f"/api/courses/{k['course']}/posts", {"body": "Tələbə yaza bilməz"}).status == 403
    r = ta.post(f"/api/courses/{k['course']}/posts", {"body": "Sabahkı seminar 10:00-da başlayır."})
    assert r.status == 200 and [t["group_id"] for t in r.json["targets"]] == [k["groups"][0]], "a seminar teacher's own group"
    pid = r.json["id"]
    assert pid in {p["id"] for p in feed(s1, k["course"])}
    assert pid not in {p["id"] for p in feed(s2, k["course"])}, "another group"
    assert "targets" not in feed(s1, k["course"])[0] and not feed(s1, k["course"])[0].get("can_edit")
    assert pid in {p["id"] for p in feed(k["lead"], k["course"])}, "the course's teachers read the whole feed"
    assert len(told("aysel", k["course"])) == 1 and told("s002", k["course"]) == []
    assert s1.put(f"/api/posts/{pid}", {"body": "x"}).status == 403 and s1.delete(f"/api/posts/{pid}").status == 403


def test_the_notification_carries_at_most_140_characters_of_the_post(k):
    long = "Bu həftə laboratoriya işinin hesabatı üçün şablon əlavə olundu. " * 5
    k["lead"].post(f"/api/courses/{k['course']}/posts", {"body": long, "targets": [{"group_id": k["groups"][2]}]})
    got = told("s003", k["course"])[-1]
    body = json.loads(got["body"])                      # the post's text as written in every language (CR-ACC-1)
    assert len(body["az"]) <= 140 and body["az"].endswith("…") and body["az"] == body["en"] == body["ru"] and "Yeni elan" in got["title"]


def test_a_teacher_s_targets_stay_within_their_units(k):
    r = k["ta"].post(f"/api/courses/{k['course']}/posts", {"body": "Hamıya", "targets": [{"group_id": k["groups"][1]}]})
    assert r.status == 400
    other = q("SELECT id FROM courses WHERE id NOT IN (SELECT course_id FROM teaching_units WHERE teacher_id=?) AND teacher_id<>? "
              "ORDER BY id LIMIT 1", (uid("leyla"), uid("leyla")))[0]["id"]
    assert k["ta"].post(f"/api/courses/{other}/posts", {"body": "x"}).status == 404
    assert k["ta"].get(f"/api/courses/{other}/posts").status == 404


def test_files_go_only_to_the_post_s_readers_checked_at_each_download(app_db, k, pdf_bytes):
    ta = k["ta"]
    fid = upload(ta, "plan.pdf", pdf_bytes).json["id"]
    pid = ta.post(f"/api/courses/{k['course']}/posts", {"body": "Plan əlavədədir.", "file_ids": [fid]}).json["id"]
    assert [f["id"] for f in {x["id"]: x for x in feed(k["s1"], k["course"])}[pid]["files"]] == [fid]
    assert k["s1"].get(f"/api/classwork/files/{fid}").status == 200
    assert k["s2"].get(f"/api/classwork/files/{fid}").status == 404
    assert k["lead"].get(f"/api/classwork/files/{fid}").status == 200
    yesterday = store.now().date().isoformat()
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (yesterday, uid("aysel"), k["course"]))
    try:
        assert student(app_db, "aysel").get(f"/api/classwork/files/{fid}").status == 404, "SA-08: the enrolment has ended"
        assert student(app_db, "aysel").get(f"/api/courses/{k['course']}/posts").status == 404
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("aysel"), k["course"]))
    other = upload(k["lead"], "başqa.pdf", pdf_bytes).json["id"]
    assert ta.put(f"/api/posts/{pid}", {"file_ids": [fid, other]}).status == 400, "someone else's file"
    assert ta.put(f"/api/posts/{pid}", {"file_ids": []}).json["files"] == []
    assert k["s1"].get(f"/api/classwork/files/{fid}").status == 404, "taken off the post"


def test_only_the_author_and_the_course_s_lead_change_a_post_and_a_deleted_one_leaves_the_feed(k):
    pid = k["ta"].post(f"/api/courses/{k['course']}/posts", {"body": "Dəyişəcək"}).json["id"]
    assert k["tb"].put(f"/api/posts/{pid}", {"body": "Başqası"}).status == 403
    r = k["ta"].put(f"/api/posts/{pid}", {"body": "Dəyişdi"})
    assert r.status == 200 and r.json["body"] == "Dəyişdi" and r.json["edited_at"]
    assert k["lead"].put(f"/api/posts/{pid}", {"body": "Rəhbər düzəltdi"}).status == 200
    assert k["ta"].delete(f"/api/posts/{pid}").json == {"deleted": True}
    assert pid not in {p["id"] for p in feed(k["s1"], k["course"])} and pid not in {p["id"] for p in feed(k["lead"], k["course"])}
    assert k["ta"].delete(f"/api/posts/{pid}").status == 404 and k["ta"].put(f"/api/posts/{pid}", {"body": "x"}).status == 404
    assert q("SELECT 1 FROM audit WHERE action='post_delete' AND detail LIKE ?", (f"% post #{pid}",))


def test_markup_stays_text(k):
    body = '<img src=x onerror="alert(1)"> [x](javascript:alert(1))'
    pid = k["lead"].post(f"/api/courses/{k['course']}/posts", {"body": body}).json["id"]
    assert {p["id"]: p for p in feed(k["s1"], k["course"])}[pid]["body"] == body, "stored as written; the page shows it as text"


def test_a_post_to_300_students_is_told_by_the_fan_out_once_each(app_db):
    """SA-40: the request writes the intent only (within the TX guard); the job tells everyone, nobody twice."""
    stamp = store.iso(store.now())
    lead = app_db.client("teacher")
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'CW-300', 'Böyük axın', ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (uid("rauf"), stamp, stamp))
    g = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO users(username,full_name,role,title,group_id,status,student_no) VALUES(?,?,'student','',?,'active',?)",
                      [(f"cw300_{i}", f"Axın tələbəsi {i}", g, f"CW{i:05d}") for i in range(300)])
        c.execute("INSERT INTO enrollments(user_id,course_id) SELECT id, ? FROM users WHERE username LIKE 'cw300_%'", (cid,))
        c.commit()
    finally:
        c.close()
    r = lead.post(f"/api/courses/{cid}/posts", {"body": "Mühazirə auditoriyası dəyişdi."})
    assert r.status == 200
    assert q("SELECT COUNT(*) n FROM notifications WHERE link=?", (f"/student/course/{cid}",))[0]["n"] == 0, "only the intent"
    c = store.connect()
    try:
        runs = 0
        while q("SELECT 1 FROM notify_fanout"):
            comms.fanout(c)
            runs += 1
        assert runs <= 2
        comms.fanout(c)
    finally:
        c.close()
    got = q("SELECT user_id, COUNT(*) n FROM notifications WHERE link=? GROUP BY user_id", (f"/student/course/{cid}",))
    assert len(got) == 300 and {r["n"] for r in got} == {1}


def test_posting_is_rate_limited_per_course(k, rate_limits):
    codes = [k["tb"].post(f"/api/courses/{k['course']}/posts", {"body": f"Elan {i}"}).status for i in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429
    assert k["tb"].post(f"/api/courses/{k['course']}/posts", {"body": ""}).status == 400, "an invalid post is answered as such, not as a limit"

    other = k["tb"].post(f"/api/courses/{k['course']}/assignments", {"title": "Ayrı hədd", "body": "x", "due_at": "2099-01-01T10:00",
                                                                     "max_score": 1, "component": "Sərbəst iş 2"})
    assert other.status == 200, "an assignment counts against its own limit"
