"""The syllabus's approval chain and what publication configures (tasks/todo.md, Task 25; the syllabus program's batch 1):
only the next role moves a version on, only the current version is decided on (a new submission withdraws the earlier
one), a return carries a comment, nobody approves or publishes their own syllabus, the checks block a submission and a
publication, publication writes the course's components, attendance limit and tutor modes, a course with scores needs
the academic office's explicit and audited permission only when its scheme changes, who hears of each step, and
students see only the published version."""
import threading
from datetime import timedelta

import pytest

from tests.sylhelp import aligned, tamper
from zeka.legacy import store
from zeka.modules.syllabus import repo as syllabus_repo
from zeka.modules.syllabus import service


def q(sql, args=()):
    c = store.connect()
    try:
        return store.rows(c, sql, args)
    finally:
        c.close()


def run(sql, args=()):
    c = store.connect()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


@pytest.fixture(scope="module")
def actors(app_db):
    """The demo teacher heads a course of the demo department; the demo department head (its department's grant) and the
    demo academic office (university-wide) decide on it."""
    admin = app_db.client("admin")
    teacher = app_db.client("teacher")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    dep = q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
    cid = admin.post("/api/directory/courses", {"code": "SW-101", "name": "Zəncir sınağı", "credits": 4, "term_id": term["id"],
                                                "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    head, registrar = app_db.client("dept_head"), app_db.client("academic_office")
    return {"course": cid, "teacher": teacher, "head": head, "registrar": registrar, "admin": admin, "term": term, "department": dep}


def version(actors, change=None, align=True):
    """A new saved version of the course's syllabus, with AI forbidden and a 20% attendance limit; aligned (every outcome
    taught and assessed) unless ``align`` is False."""
    t, cid = actors["teacher"], actors["course"]
    d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}]
    d["plan"] = [{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1"], "activity": ""}]
    d["assessment"] = [{"name": "Davamiyyət", "kind": "attendance", "weight": 10}, {"name": "Layihə işi", "kind": "component", "weight": 40},
                       {"name": "İmtahan", "kind": "exam", "weight": 50}]
    d["rules"].update(attendance_limit=20, ai_policy="forbidden")
    if align:
        aligned(d)
    if change:
        change(d)
    r = t.put(f"/api/syllabi/{cid}", {"data": d})
    assert r.status == 200, r.text
    return r.json["latest"]["id"]


def own_course(actors, code, name="Ayrıca fənn", teacher=None):
    """A course of its own for a test that publishes (the module's tests do not depend on each other's publications)."""
    cid = actors["admin"].post("/api/directory/courses", {"code": code, "name": name, "credits": 4, "term_id": actors["term"]["id"],
                                                          "teacher_id": teacher or actors["teacher"].user["id"],
                                                          "department_id": actors["department"]}).json["id"]
    return {**actors, "course": cid}


def step(client, actors, vid, action, **body):
    return client.post(f"/api/syllabi/{actors['course']}/versions/{vid}/{action}", body)


def status(vid):
    return q("SELECT status FROM syllabus_versions WHERE id=?", (vid,))[0]["status"]


def test_only_the_next_role_moves_a_version_on_and_a_return_needs_a_comment(app_db, actors):
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    vid = version(actors)
    assert step(head, actors, vid, "approve").status == 403, "not submitted yet"
    assert step(t, actors, vid, "submit").status == 200
    assert step(t, actors, vid, "approve").status == 403 and step(reg, actors, vid, "publish").status == 403
    assert step(reg, actors, vid, "approve").status == 403, "the department head's step"
    assert step(head, actors, vid, "return").status == 400, "a return needs a comment"
    r = step(head, actors, vid, "return", note="Nəticələri ölçülə bilən edin")
    assert r.status == 200 and r.json["latest"]["status"] == "returned"
    assert step(t, actors, vid, "submit").status == 403, "a returned version is not sent again: a new one is saved"
    assert q("SELECT note FROM syllabus_steps WHERE version_id=? AND action='return'", (vid,))[0]["note"] == "Nəticələri ölçülə bilən edin"


def test_a_step_the_version_already_passed_is_409(app_db, actors):
    t, head = actors["teacher"], actors["head"]
    vid = version(actors)
    assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
    assert step(head, actors, vid, "approve").status == 409, "a second approval of a version already approved"
    assert step(head, actors, vid, "return", note="Gecikmiş qeyd").status == 403, "an approved version is the office's to return"


# ---------------------------------------------------------------- S1: only the current version is decided on
def test_a_saved_draft_does_not_stop_the_decision_on_the_submitted_version(app_db, actors):
    t, head = actors["teacher"], actors["head"]
    v3 = version(actors)
    assert step(t, actors, v3, "submit").status == 200
    version(actors, lambda d: d.update(description="Növbəti qaralama"))      # v4 only saved
    assert step(head, actors, v3, "approve").status == 200


def test_a_version_waiting_under_a_newer_draft_is_the_reviewer_s_to_decide_and_the_overview_s(app_db, actors):
    """SYL-W2, SYL-R2 (S1, E2, C7): a submitted version stays the department head's decision and the overview's waiting
    version while the head teacher saves a newer draft; the read screen's state names it and the head's steps on it."""
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    local = own_course(actors, "SW-120", "Gözləyən versiya")
    cid = local["course"]
    v1 = version(local)
    assert step(t, local, v1, "submit").status == 200
    v2 = version(local, lambda d: d.update(description="Göndərilmişdən sonrakı qaralama"))
    st = head.get(f"/api/syllabi/{cid}").json
    assert st["latest"]["id"] == v2 and st["actions"] == [] and st["pending_id"] == v1 and st["pending_actions"] == ["approve", "return"]
    assert t.get(f"/api/syllabi/{cid}").json["actions"] == ["submit"], "the head teacher submits the newer draft"
    for who in (head, reg):
        row = next(x for x in who.get("/api/syllabi/overview?q=SW-120").json["items"] if x["id"] == cid)
        assert row["state"] == "submitted" and row["status"] == "submitted" and row["waiting_days"] == 0 and row["latest"] == 2, row
    assert reg.get(f"/api/syllabi/{cid}").json["pending_actions"] == [], "the office's step comes after the approval"
    assert step(head, local, v1, "approve").status == 200
    assert reg.get(f"/api/syllabi/{cid}").json["pending_actions"] == ["publish", "return"]
    row = next(x for x in reg.get("/api/syllabi/overview?q=SW-120").json["items"] if x["id"] == cid)
    assert row["state"] == "approved" and row["waiting_days"] == 0


def test_a_new_submission_withdraws_the_submitted_one(app_db, actors):
    t, head = actors["teacher"], actors["head"]
    v3 = version(actors)
    assert step(t, actors, v3, "submit").status == 200
    v4 = version(actors, lambda d: d.update(description="Yenidən göndərilən"))
    assert step(t, actors, v4, "submit").status == 200
    assert status(v3) == "withdrawn"
    r = step(head, actors, v3, "approve")
    assert r.status == 409 and r.json["error"] == "Bu sillabusun yeni versiyası var"
    assert v3 not in [x["id"] for x in head.get("/api/syllabi/queue").json["items"]] and v4 in [x["id"] for x in head.get("/api/syllabi/queue").json["items"]]
    assert q("SELECT user_id FROM syllabus_steps WHERE version_id=? AND action='withdraw'", (v3,)) == [{"user_id": t.user["id"]}]
    assert head.get(f"/api/syllabi/{actors['course']}/versions/{v3}").status == 200, "a withdrawn version stays readable"
    assert step(t, actors, v3, "submit").status == 409, "every step on a withdrawn version is 409"
    assert step(head, actors, v4, "return", note="Bağlanır").status == 200


def test_an_approved_version_withdrawn_by_a_new_submission_is_not_published(app_db, actors):
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    v3 = version(actors)
    assert step(t, actors, v3, "submit").status == 200 and step(head, actors, v3, "approve").status == 200
    v4 = version(actors, lambda d: d.update(description="Təsdiqdən sonra"))
    assert step(t, actors, v4, "submit").status == 200
    assert step(reg, actors, v3, "publish", override=True, note="Kafedranın qərarı").status == 409
    assert v3 not in [x["id"] for x in reg.get("/api/syllabi/queue").json["items"]]
    assert step(head, actors, v4, "return", note="Bağlanır").status == 200


def test_a_return_answered_by_a_withdrawn_version_is_still_the_return(app_db):
    from zeka.modules.syllabus import domain
    decided = [{"id": 1, "version": 1, "status": "returned"}, {"id": 2, "version": 2, "status": "withdrawn"}]
    assert domain.answered_return(decided, 3)["id"] == 1, "a withdrawn version answered nothing"
    assert domain.answered_return([{"id": 2, "version": 2, "status": "withdrawn"}], 3) is None
    approved_then_withdrawn = [decided[0], {"id": 2, "version": 2, "status": "withdrawn", "approved": 1}]
    assert domain.answered_return(approved_then_withdrawn, 3) is None, "F3: its approval answered the return"


def test_a_step_that_lost_the_race_changes_nothing(app_db, actors):
    # SA-2: two publications of one version at once: the second waits for the write lock, then finds it published
    local = own_course(actors, "SW-110")
    t, head, cid = actors["teacher"], actors["head"], local["course"]
    vid = version(local, lambda d: d["rules"].update(attendance_limit=18))
    assert step(t, local, vid, "submit").status == 200 and step(head, local, vid, "approve").status == 200
    office = q("SELECT * FROM users WHERE username='tedris'")[0]
    body = {"override": True, "note": "Kafedranın qərarı №7"}

    class Body(dict):
        pass
    c1, c2 = store.connect(), store.connect()
    got = {}
    try:
        assert service.act(c1, office, cid, vid, "publish", Body(body))[0] == "ok"
        second = threading.Thread(target=lambda: got.update(r=service.act(c2, office, cid, vid, "publish", Body(body))))
        second.start()
        second.join(0.3)
        assert second.is_alive(), "the second step waits for the lock the first one holds"
        c1.commit()
        second.join(10)
        c2.rollback()
    finally:
        c1.close()
        c2.close()
    assert got["r"][0] == "stale"
    assert len(q("SELECT 1 FROM syllabus_steps WHERE version_id=? AND action='publish'", (vid,))) == 1
    assert q("SELECT attendance_limit FROM courses WHERE id=?", (cid,))[0]["attendance_limit"] == 18


def test_a_status_changed_under_the_step_writes_nothing_it_causes(app_db, actors, monkeypatch):
    # SA-2: the conditional status change comes before the publication's effects
    local = own_course(actors, "SW-111")
    t, head, cid = actors["teacher"], actors["head"], local["course"]
    vid = version(local, lambda d: d["rules"].update(attendance_limit=17))
    assert step(t, local, vid, "submit").status == 200 and step(head, local, vid, "approve").status == 200
    calls = []
    monkeypatch.setattr(syllabus_repo, "set_status", lambda *a, **k: False)
    monkeypatch.setattr(syllabus_repo, "publish_course", lambda *a: calls.append(a))
    c = store.connect()
    try:
        office = store.row(c, "SELECT * FROM users WHERE username='tedris'")
        out = service.act(c, office, cid, vid, "publish", {"override": True, "note": "Kafedranın qərarı №8"})
        c.rollback()
    finally:
        c.close()
    assert out[0] == "stale" and calls == []


# ---------------------------------------------------------------- SA-1: nobody decides on their own syllabus alone
SELF = "Öz sillabusunuzu yalnız kafedra iclasının protokolu ilə təsdiqləyə bilərsiniz: protokolun nömrəsini və tarixini yazın"


def test_the_author_does_not_approve_or_publish_their_own_syllabus(app_db, actors):
    # batch 2 (S14): a department head approves their own syllabus only with the department meeting's protocol
    t, cid, admin = actors["teacher"], actors["course"], actors["admin"]
    vid = version(actors)
    assert step(t, actors, vid, "submit").status == 200
    admin.post(f"/api/admin/users/{t.user['id']}/roles", {"role": "dept_head", "scope_type": "course", "scope_id": cid})
    own = app_db.client("teacher")
    try:
        assert own.post("/api/me/role", {"role": "dept_head"}).status == 200
        assert "approve" in own.get(f"/api/syllabi/{cid}").json["actions"], "the button opens the protocol fields"
        r = step(own, actors, vid, "approve")
        assert r.status == 400 and r.json["error"] == SELF and status(vid) == "submitted"
        assert step(own, actors, vid, "approve", protocol_no="7").status == 400, "a number without its date"
        # another teacher's syllabus of a course the grant covers: the same person approves it
        other = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (t.user["id"],))[0]["id"]
        ocid = admin.post("/api/directory/courses", {"code": "SW-102", "name": "Başqasının fənni", "credits": 4, "term_id": actors["term"]["id"],
                                                     "teacher_id": other, "department_id": actors["department"]}).json["id"]
        admin.post(f"/api/admin/users/{t.user['id']}/roles", {"role": "dept_head", "scope_type": "course", "scope_id": ocid})
        data = q("SELECT data FROM syllabus_versions WHERE id=?", (vid,))[0]["data"]
        ovid = run("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,decided_at) VALUES(?,1,'submitted',?,?,?,?)",
                   (ocid, data, other, "2026-11-18T10:00:00", "2026-11-18T10:00:00"))
        assert own.post(f"/api/syllabi/{ocid}/versions/{ovid}/approve", {}).status == 200
        assert not q("SELECT 1 FROM audit WHERE action='syllabus_self_approve' AND detail LIKE 'SW-102%'"), "another's: no self-approval"
        r = step(own, actors, vid, "approve", protocol_no="Kafedra iclası 7", protocol_date="2026-11-18")
        assert r.status == 200 and status(vid) == "approved"
        assert q("SELECT detail FROM audit WHERE action='syllabus_self_approve' ORDER BY id DESC LIMIT 1")[0]["detail"] == \
            f"SW-101 · v{r.json['latest']['version']} · protocol Kafedra iclası 7 (2026-11-18)"
        assert q("SELECT protocol_no, protocol_date FROM syllabus_versions WHERE id=?", (vid,)) == [
            {"protocol_no": "Kafedra iclası 7", "protocol_date": "2026-11-18"}]
    finally:
        for g in q("SELECT id FROM role_grants WHERE user_id=? AND role='dept_head'", (t.user["id"],)):
            admin.delete(f"/api/admin/users/{t.user['id']}/roles/{g['id']}")
    admin.post(f"/api/admin/users/{t.user['id']}/roles", {"role": "academic_office"})
    pub = app_db.client("teacher")
    try:
        assert pub.post("/api/me/role", {"role": "academic_office"}).status == 200
        r = step(pub, actors, vid, "publish", override=True, note="Öz qərarım")
        assert r.status == 403 and r.json["error"] == "Öz sillabusunuzu dərc edə bilməzsiniz"
    finally:
        for g in q("SELECT id FROM role_grants WHERE user_id=? AND role='academic_office'", (t.user["id"],)):
            admin.delete(f"/api/admin/users/{t.user['id']}/roles/{g['id']}")
    assert step(actors["registrar"], actors, vid, "return", note="Bağlanır").status == 200


# ---------------------------------------------------------------- S3 and SA-12: the gate
def test_a_version_with_a_block_is_not_submitted_and_the_answer_lists_what_to_fix(app_db, actors):
    t = actors["teacher"]
    vid = version(actors, align=False)
    r = step(t, actors, vid, "submit")
    assert r.status == 409 and {x["id"] for x in r.json["items"] if x["level"] == "block"} == {"unassessed"}, r.json
    assert all(x["where"] and x["text"] for x in r.json["items"])
    assert status(vid) == "draft"
    vid = version(actors, lambda d: d["plan"].append({"week": 2, "topic": "Mühazirə materiallarında bu həftənin mövzusu yoxdur",
                                                    "outcomes": ["N1"], "activity": ""}))
    r = step(t, actors, vid, "submit", checks={"blocked": False})
    assert r.status == 409 and [x["where"] for x in r.json["items"] if x["id"] == "placeholder"] == ["plan.1.topic"]
    en = app_db.client("teacher", lang="en")
    assert step(en, actors, vid, "submit").json["items"][0]["text"] != r.json["items"][0]["text"], "the findings are in the page's language"
    st = t.get(f"/api/syllabi/{actors['course']}").json["checks"]
    assert st["blocked"] is True and {"untaught", "unassessed", "bloom", "notes"} <= set(st), "the older keys stay"


def test_a_rule_changed_after_the_approval_blocks_the_publication(app_db, actors):
    """C2 with the grade integrity program (Task 49, I-15): the gate runs again at publication with the rules of the
    course's term. A grading change is the administrator's proposal that another academic office approves, for a term
    without a published score: a course of that term is blocked by it, while the active term, which has published scores,
    keeps the rules it froze and its course is not."""
    admin, reg = actors["admin"], actors["registrar"]
    grading = admin.get("/api/admin/settings").json["grading"]
    changed = {**grading, "components": [{**grading["components"][0], "max": grading["components"][0]["max"] + 10}, *grading["components"][1:]],
               "exam": {**grading["exam"], "max": grading["exam"]["max"] - 10}}
    r = admin.put("/api/admin/settings/grading", {"value": changed})
    assert r.status == 202, r.text                                 # a proposal: nothing is in force yet
    term = r.json["proposal"]["effective_term_id"]
    assert term != actors["term"]["id"], "the active term has published scores"
    now_, later = own_course(actors, "SW-130"), own_course({**actors, "term": {"id": term}}, "SW-131")
    vids = {}
    for local in (now_, later):
        vids[local["course"]] = vid = version(local)
        assert step(local["teacher"], local, vid, "submit").status == 200 and step(local["head"], local, vid, "approve").status == 200
    assert reg.post(f"/api/academic/schemes/{r.json['proposal']['id']}/approve").status == 200
    try:
        r = step(reg, later, vids[later["course"]], "publish")
        assert r.status == 409 and r.json["items"][0]["id"] == "rule" and r.json["items"][0]["where"].startswith("assessment"), r.json
        r = step(reg, now_, vids[now_["course"]], "publish")
        assert r.status == 200, r.text
    finally:
        back = admin.put("/api/admin/settings/grading", {"value": grading})
        assert back.status == 202 and reg.post(f"/api/academic/schemes/{back.json['proposal']['id']}/approve").status == 200
    assert step(reg, later, vids[later["course"]], "return", note="Bağlanır").status == 200


def test_the_university_sets_the_fewest_outcomes_and_sources(app_db, actors):
    t, admin, cid = actors["teacher"], actors["admin"], actors["course"]
    two = [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}, {"id": "N2", "text": "Keçid proseslərini izah edir", "bloom": "understand"}]

    def save(change):
        d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
        d["outcomes"], d["plan"] = two, [{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1", "N2"], "activity": ""}]
        d["literature"] = []
        change(d)
        return t.put(f"/api/syllabi/{cid}", {"data": d})
    assert save(lambda d: None).status == 200 and save(lambda d: d.update(literature=[])).status == 200, "the defaults: 1 and 0"
    assert admin.put("/api/admin/settings/syllabus", {"value": {"hours_per_credit": 30, "min_outcomes": 3, "min_literature": 1}}).status == 200
    try:
        r = save(lambda d: None)
        assert r.status == 400 and r.json["where"] == "outcomes" and "3" in r.json["error"]
        d3 = two + [{"id": "N3", "text": "Dövrəni layihələndirir", "bloom": "create"}]
        r = save(lambda d: d.update(outcomes=d3, plan=[{"week": 1, "topic": "Giriş mövzusu", "outcomes": ["N1"], "activity": ""}]))
        assert r.status == 400 and r.json["where"] == "literature"
        assert save(lambda d: d.update(outcomes=d3, literature=[{"title": "Dərslik", "kind": "main"}])).status == 200
        audit = q("SELECT detail FROM audit WHERE action='settings_change' AND detail LIKE 'syllabus%' ORDER BY id DESC LIMIT 1")[0]["detail"]
        assert '"min_outcomes": 1' in audit and '"min_outcomes": 3' in audit, audit
        assert actors["registrar"].put("/api/admin/settings/syllabus", {"value": {"min_outcomes": 1}}).status == 403
        for bad in ({"hours_per_credit": 0}, {"min_outcomes": 21}, {"min_literature": -1}, {"min_outcomes": 2.5}, {"other": 1}):
            assert admin.put("/api/admin/settings/syllabus", {"value": bad}).status == 400, bad
    finally:
        assert admin.put("/api/admin/settings/syllabus", {"value": {"hours_per_credit": 30, "min_outcomes": 1, "min_literature": 0}}).status == 200


def test_a_refused_save_names_the_field(app_db, actors):
    t, cid = actors["teacher"], actors["course"]
    d = t.post(f"/api/syllabi/{cid}/draft").json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Dövrəni təhlil edir və hesablayır", "bloom": "analyze"}]
    d["assessment"][0]["weight"] = d["assessment"][0]["weight"] + 1
    r = t.put(f"/api/syllabi/{cid}", {"data": d})
    assert r.status == 400 and r.json["where"] == "assessment" and r.json["error"]
    d["assessment"][0]["weight"] -= 1
    d["aim"] = "x" * 1001
    r = t.put(f"/api/syllabi/{cid}", {"data": d})
    assert r.status == 400 and r.json["where"] == "aim"


# ---------------------------------------------------------------- publication (Task 25, SA-13)
def test_publication_writes_the_components_the_tutor_and_the_limit_the_journal_applies(app_db, actors):
    t, head, reg, cid = actors["teacher"], actors["head"], actors["registrar"], actors["course"]
    student = app_db.client("student")
    sid = student.user["id"]
    actors["admin"].post(f"/api/directory/courses/{cid}/enrollments", {"user_id": sid})
    unit = actors["admin"].post("/api/directory/units", {"course_id": cid, "kind": "lecture", "teacher_id": t.user["id"]}).json["id"]
    gid = q("SELECT group_id FROM users WHERE id=?", (sid,))[0]["group_id"]
    actors["admin"].put(f"/api/directory/units/{unit}/groups", {"group_ids": [gid]})
    start = store.now().date() - timedelta(days=40)
    for k in range(100):                                                 # 100 one-hour lessons held; the student missed 21
        d = (start + timedelta(days=k % 35)).isoformat()
        lid = run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                  "VALUES(?,?,?,?,'Mühazirə',?,?,1,?,?)", (cid, d, f"0{k // 35}:{(k % 35):02d}"[:5], "23:59", unit, t.user["id"], d,
                                                           f"0{k // 35}:{(k % 35):02d}"[:5]))
        run("INSERT INTO attendance(lesson_id,user_id,status) VALUES(?,?,?)", (lid, sid, "absent" if k < 21 else "present"))

    def standing():
        return next(x for x in actors["admin"].get(f"/api/journal/courses/{cid}/standing").json if x["student_id"] == sid)
    assert standing()["status"] != "not_admitted", "21% is under the university's 25%"
    vid = version(actors)
    for client, action in ((t, "submit"), (head, "approve"), (reg, "publish")):
        assert step(client, actors, vid, action).status == 200, action
    assert standing()["status"] == "not_admitted", "the syllabus's 20% applies: min(25, 20)"
    cols = [(x["key"], x["max"], x["kind"]) for x in actors["admin"].get(f"/api/journal/courses/{cid}/grades").json["columns"]]
    assert cols == [("Davamiyyət", 10.0, "attendance"), ("Layihə işi", 40.0, "component"), ("İmtahan", 50.0, "exam")]
    co = q("SELECT tutor_modes, tutor_locked, attendance_limit FROM courses WHERE id=?", (cid,))[0]
    assert co == {"tutor_modes": '["socratic"]', "tutor_locked": 1, "attendance_limit": 20.0}, "AI forbidden: the Socratic mode only"
    page = student.get(f"/syllabus/{cid}")
    assert page.status == 200 and "Layihə işi" in page.text


def test_a_course_with_scores_is_published_only_with_the_office_s_audited_permission(app_db, actors, monkeypatch):
    from zeka.core import config
    t, head, reg, cid = actors["teacher"], actors["head"], actors["registrar"], actors["course"]
    sid = app_db.client("student").user["id"]
    run("INSERT INTO grades(user_id,course_id,component,score,max,status,source) VALUES(?,?,'Layihə işi',30,40,'published','zeka') "
        "ON CONFLICT(user_id,course_id,component) DO UPDATE SET score=30", (sid, cid))
    vid = version(actors, lambda d: d["assessment"][1].update(name="Kurs işi"))
    assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
    item = next(x for x in reg.get("/api/syllabi/queue").json["items"] if x["id"] == vid)
    assert item["graded"] is True and item["override"] is True, "the scheme changes: the window asks the permission (SYL-W1)"
    assert step(reg, actors, vid, "publish").status == 409
    assert step(reg, actors, vid, "publish", override=True).status == 409, "a reason too"
    # MRG-SEC-5 (SA-13, I-19): a new scheme over entered scores moves every final grade: in prod the second factor first
    run("UPDATE users SET totp_enabled_at=? WHERE id=?", (store.iso(store.now()), reg.user["id"]))
    monkeypatch.setattr(config, "MODE", "prod")
    try:
        r = step(reg, actors, vid, "publish", override=True, note="Kafedranın qərarı №12")
        assert r.status == 403 and r.json["code"] == "step_up_required", r.text
        assert q("SELECT 1 FROM audit WHERE user_id=? AND action='step_up_asked' AND detail=?",
                 (reg.user["id"], f"/api/syllabi/{cid}/versions/{vid}/publish")), "asked, though the step's write rolled back"
        assert status(vid) == "approved"
    finally:
        monkeypatch.setattr(config, "MODE", "demo")
        run("UPDATE users SET totp_enabled_at=NULL WHERE id=?", (reg.user["id"],))
    r = step(reg, actors, vid, "publish", override=True, note="Kafedranın qərarı №12")
    assert r.status == 200 and r.json["published"]["id"] == vid
    audit = q("SELECT detail FROM audit WHERE action='syllabus_publish_override' AND detail LIKE ?", ("%Kafedranın qərarı №12%",))
    assert audit and " → " in audit[0]["detail"] and "limit " in audit[0]["detail"] and "students " in audit[0]["detail"], audit
    # SA-8, SA-13: the reason is the audit's only
    assert not q("SELECT 1 FROM notifications WHERE title LIKE ? OR body LIKE ?", ("%qərarı №12%", "%qərarı №12%"))
    assert not q("SELECT 1 FROM outbox WHERE params LIKE ?", ("%qərarı №12%",))
    assert "qərarı №12" not in str(r.json), "nor in the answer"


def test_an_unchanged_scheme_is_published_without_a_permission_and_recomputes_nothing(app_db, actors, monkeypatch):
    # SA-13: only the literature changes; scores are there, the scheme and the limit stay
    t, head, reg, cid = actors["teacher"], actors["head"], actors["registrar"], actors["course"]
    current = q("SELECT grading, attendance_limit FROM courses WHERE id=?", (cid,))[0]
    assert current["grading"] and q("SELECT 1 FROM grades WHERE course_id=? AND score IS NOT NULL", (cid,))
    from zeka.modules.journal import service as journal
    calls = []
    real = journal.refresh_finals
    monkeypatch.setattr(journal, "refresh_finals", lambda *a: (calls.append(a), real(*a)))
    vid = version(actors, lambda d: (d["assessment"][1].update(name="Kurs işi"), d["rules"].update(attendance_limit=current["attendance_limit"]),
                                     d.update(literature=[{"title": "Yeni dərslik", "kind": "main"}])))
    assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
    item = next(x for x in reg.get("/api/syllabi/queue").json["items"] if x["id"] == vid)
    assert item["graded"] is True and item["override"] is False, "no permission is asked for a scheme that stays (SYL-W1)"
    assert step(reg, actors, vid, "publish").status == 200 and calls == []


def test_an_override_never_opens_a_block(app_db, actors):
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    vid = version(actors, lambda d: d["rules"].update(attendance_limit=16))
    assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
    tamper("UPDATE syllabus_versions SET data=json_set(data, '$.assessment[2].outcomes', json('[]')) WHERE id=?", (vid,))   # the exam assesses nothing
    r = step(reg, actors, vid, "publish", override=True, note="Kafedranın qərarı №9", checks={"blocked": False})
    assert r.status == 409 and [x["id"] for x in r.json["items"] if x["level"] == "block"] == ["unassessed"]
    assert step(reg, actors, vid, "return", note="Bağlanır").status == 200


def test_an_older_version_is_not_published_over_a_newer_one(app_db, actors):
    # Checkpoint D (CR-5): v1 approved and waiting, v2 published, then v1 published from the queue configured the
    # course from v1 while v2 stayed "published"; now v2's submission withdraws v1 (S1)
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    old = version(actors)
    assert step(t, actors, old, "submit").status == 200 and step(head, actors, old, "approve").status == 200
    new = version(actors, lambda d: d["rules"].update(attendance_limit=15, ai_policy="allowed"))
    assert step(t, actors, new, "submit").status == 200 and step(head, actors, new, "approve").status == 200
    publish = {"override": True, "note": "Kafedranın qərarı №14"}      # earlier tests of this module wrote scores
    assert step(reg, actors, new, "publish", **publish).status == 200
    assert step(reg, actors, old, "publish", **publish).status == 409
    queued = {x["id"] for x in reg.get("/api/syllabi/queue").json["items"]}
    assert q("SELECT attendance_limit FROM courses WHERE id=?", (actors["course"],))[0]["attendance_limit"] == 15
    assert new not in queued and old not in queued


# ---------------------------------------------------------------- S2 and SA-8: who hears of each step
def told(since, link=None):
    rows_ = q("SELECT user_id, title, body, link FROM notifications WHERE id>? AND kind='syllabus'" + (" AND link=?" if link else ""),
              (since, link) if link else (since,))
    return rows_


def last_note():
    return q("SELECT COALESCE(MAX(id), 0) n FROM notifications")[0]["n"]


def test_each_step_tells_who_acts_next_and_nobody_else(app_db, actors):
    t, head, reg, cid = actors["teacher"], actors["head"], actors["registrar"], actors["course"]
    me, kafedra, tedris = t.user["id"], head.user["id"], reg.user["id"]
    nigar = q("SELECT id FROM users WHERE username='nigar'")[0]["id"]          # an academic office grant without a scope
    other_fac = run("INSERT INTO faculties(code, name, created_at, updated_at) VALUES('BF', 'Başqa fakültə', '2026-11-01', '2026-11-01')")
    stranger = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id DESC LIMIT 1", (me,))[0]["id"]
    run("INSERT INTO role_grants(user_id, role, scope_type, scope_id, granted_by, granted_at) VALUES(?, 'academic_office', 'faculty', ?, 1, '2026-11-01')",
        (stranger, other_fac))
    vid = version(actors, lambda d: d["rules"].update(attendance_limit=14))
    n = last_note()
    assert step(t, actors, vid, "submit").status == 200
    got = told(n)
    assert {x["user_id"] for x in got} == {kafedra} and got[0]["link"] == "/syllabi"
    n = last_note()
    assert step(head, actors, vid, "approve", note="Təsdiq qeydi").status == 200
    got = told(n)
    assert {x["user_id"] for x in got if x["link"] == "/syllabi"} == {tedris, nigar}, "the office covering the course, not another faculty's"
    assert {x["user_id"] for x in got if x["link"] != "/syllabi"} == {me}
    assert not any("Təsdiq qeydi" in (x["title"] + x["body"]) for x in got)
    n = last_note()
    assert step(reg, actors, vid, "publish", override=True, note="Kafedranın qərarı №21").status == 200
    got = told(n)
    assert {x["user_id"] for x in got if not x["link"].startswith("/student/")} == {me}, "the author and head; the actor never"
    assert not any("№21" in (x["title"] + x["body"]) for x in got)
    back = version(actors, lambda d: d["rules"].update(attendance_limit=13))
    assert step(t, actors, back, "submit").status == 200
    n = last_note()
    assert step(head, actors, back, "return", note="Qaralama").status == 200
    got = told(n)
    assert [x["user_id"] for x in got] == [me] and '"Qaralama"' in got[0]["body"]
    en = app_db.client("teacher", lang="en")
    shown = next(x for x in en.get("/api/notifications").json["items"] if x["link"] == f"/teacher/syllabus?course={cid}")
    assert shown["body"] == "Qaralama", "a person's note is never looked up in the catalogue (SA-8)"


def test_students_hear_of_a_replacing_publication_with_a_note_only(app_db, actors):
    t, head, reg, cid, admin = actors["teacher"], actors["head"], actors["registrar"], actors["course"], actors["admin"]
    assert q("SELECT 1 FROM syllabus_versions WHERE course_id=? AND status='published'", (cid,)), "earlier tests published one"
    students = [r["id"] for r in q("SELECT id FROM users WHERE role='student' AND status='active' ORDER BY id LIMIT 3")]
    for s in students:
        admin.post(f"/api/directory/courses/{cid}/enrollments", {"user_id": s})
    run("UPDATE enrollments SET end_date='2026-01-01' WHERE course_id=? AND user_id=?", (cid, students[1]))       # ended
    run("UPDATE users SET status='disabled' WHERE id=?", (students[2],))
    try:
        vid = version(actors, lambda d: d["rules"].update(attendance_limit=12))
        assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
        n = last_note()
        assert step(reg, actors, vid, "publish", override=True, note="Kafedranın qərarı №22").status == 200
        mine = {x["user_id"] for x in told(n, f"/student/course/{cid}")}
        now_ = q("SELECT e.user_id FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=? AND e.end_date IS NULL "
                 "AND u.status='active'", (cid,))
        assert students[0] in mine and students[1] not in mine and students[2] not in mine, "an ended enrolment and a disabled account hear nothing"
        assert mine == {r["user_id"] for r in now_}
        assert not any("№22" in (x["title"] + x["body"]) for x in told(n))
        vid = version(actors, lambda d: (d.update(description="Qeydsiz dərc"), d["rules"].update(attendance_limit=12)))
        assert step(t, actors, vid, "submit").status == 200 and step(head, actors, vid, "approve").status == 200
        n = last_note()
        assert step(reg, actors, vid, "publish").status == 200
        assert told(n, f"/student/course/{cid}") == [], "no note: the students are not told"
    finally:
        run("UPDATE users SET status='active' WHERE id=?", (students[2],))


def test_a_first_publication_tells_the_staff_only(app_db, actors):
    t, head, reg, admin = actors["teacher"], actors["head"], actors["registrar"], actors["admin"]
    cid = admin.post("/api/directory/courses", {"code": "SW-103", "name": "İlk dərc", "credits": 4, "term_id": actors["term"]["id"],
                                                "teacher_id": t.user["id"], "department_id": actors["department"]}).json["id"]
    sid = app_db.client("student").user["id"]
    admin.post(f"/api/directory/courses/{cid}/enrollments", {"user_id": sid})
    unit_teacher = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (t.user["id"],))[0]["id"]
    admin.post("/api/directory/units", {"course_id": cid, "kind": "lab", "teacher_id": unit_teacher})
    local = {**actors, "course": cid}
    vid = version(local)
    assert step(t, local, vid, "submit").status == 200 and step(head, local, vid, "approve").status == 200
    n = last_note()
    assert step(reg, local, vid, "publish", note="İlk dərc qeydi").status == 200
    assert {x["user_id"] for x in told(n)} == {t.user["id"], unit_teacher}, "the author, the head and the units' teachers"


def test_a_publication_reaches_a_thousand_students_within_the_write_lock_limit(app_db, actors):
    # SA-8: the notifications of a large course are written in the publication's transaction (ZEKA_TX_GUARD is on)
    t, head, reg, admin = actors["teacher"], actors["head"], actors["registrar"], actors["admin"]
    cid = admin.post("/api/directory/courses", {"code": "SW-104", "name": "Böyük axın", "credits": 4, "term_id": actors["term"]["id"],
                                                "teacher_id": t.user["id"], "department_id": actors["department"]}).json["id"]
    c = store.connect()
    try:
        gid = store.row(c, "SELECT id FROM study_groups ORDER BY id LIMIT 1")["id"]
        ids = [c.execute("INSERT INTO users(username, full_name, role, status, group_id) VALUES(?,?,'student','active',?)",
                         (f"sw104_{k}", f"Tələbə {k}", gid)).lastrowid for k in range(1000)]
        c.executemany("INSERT INTO enrollments(user_id, course_id) VALUES(?,?)", [(u, cid) for u in ids])
        c.commit()
    finally:
        c.close()
    local = {**actors, "course": cid}
    first = version(local)
    assert step(t, local, first, "submit").status == 200 and step(head, local, first, "approve").status == 200
    assert step(reg, local, first, "publish").status == 200
    vid = version(local, lambda d: d.update(description="Yenilənmiş"))
    assert step(t, local, vid, "submit").status == 200 and step(head, local, vid, "approve").status == 200
    n = last_note()
    r = step(reg, local, vid, "publish", note="Tələbələrə xəbər")
    assert r.status == 200, r.text
    assert len(told(n, f"/student/course/{cid}")) == 1000


# ---------------------------------------------------------------- S6 and SA-18: the published AI policy binds the tutor
def test_the_published_ai_policy_binds_the_tutor(app_db, actors):
    t, head, reg, admin = actors["teacher"], actors["head"], actors["registrar"], actors["admin"]
    cid = admin.post("/api/directory/courses", {"code": "SW-105", "name": "Tutor siyasəti", "credits": 4, "term_id": actors["term"]["id"],
                                                "teacher_id": t.user["id"], "department_id": actors["department"]}).json["id"]
    local = {**actors, "course": cid}
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic", "explain"], "locked": False}).status == 200, "no publication: as before"
    assert t.get(f"/api/courses/{cid}").json["tutor_allowed"] is None
    vid = version(local, lambda d: d["rules"].update(ai_policy="limited"))
    for client, action in ((t, "submit"), (head, "approve"), (reg, "publish")):
        assert step(client, local, vid, action).status == 200, action
    assert t.get(f"/api/courses/{cid}").json["tutor_allowed"] == ["socratic", "practice"]
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic", "explain"]}).status == 400
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic", "practice"]}).status == 200
    vid = version(local, lambda d: d["rules"].update(ai_policy="forbidden"))
    for client, action in ((t, "submit"), (head, "approve"), (reg, "publish")):
        assert step(client, local, vid, action).status == 200, action
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic"], "locked": False}).status == 400
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic"], "locked": True}).status == 200
    student = app_db.client("student")
    admin.post(f"/api/directory/courses/{cid}/enrollments", {"user_id": student.user["id"]})
    run("UPDATE courses SET tutor_locked=0, tutor_modes='[\"socratic\",\"explain\"]' WHERE id=?", (cid,))   # a write past the route
    assert student.post(f"/api/tutor/{cid}/ask", {"message": "Om qanunu nədir?"}).status == 423


def test_a_publication_keeps_the_teacher_s_own_lock_and_modes_within_the_policy(app_db, actors):
    """SYL-W4: a publication does not reopen a tutor the teacher locked for a class test, nor widen the modes the teacher
    chose within the policy; the lock a policy forbidding AI forced is lifted when a later publication allows AI, and
    the student is told the real reason of a policy lock (SYL-W3)."""
    t, head, reg, admin = actors["teacher"], actors["head"], actors["registrar"], actors["admin"]
    local = own_course(actors, "SW-121", "Tutorun kilidi")
    cid = local["course"]

    def publish(policy, **change):
        vid = version(local, lambda d: (d["rules"].update(ai_policy=policy), d.update(**change)))
        for client, action in ((t, "submit"), (head, "approve"), (reg, "publish")):
            assert step(client, local, vid, action).status == 200, action

    def tutor():
        return q("SELECT tutor_modes, tutor_locked FROM courses WHERE id=?", (cid,))[0]
    publish("allowed")
    assert tutor() == {"tutor_modes": '["socratic", "explain", "practice"]', "tutor_locked": 0}
    assert t.put(f"/api/courses/{cid}/tutor", {"modes": ["socratic"], "locked": True}).status == 200     # a class test
    publish("allowed", description="Yalnız təsvir dəyişib")
    assert tutor() == {"tutor_modes": '["socratic"]', "tutor_locked": 1}, "the teacher's lock and modes stay"
    student = app_db.client("student")
    admin.post(f"/api/directory/courses/{cid}/enrollments", {"user_id": student.user["id"]})
    r = student.post(f"/api/tutor/{cid}/ask", {"message": "Om qanunu nədir?"})
    assert r.status == 423 and "müvəqqəti" in r.json["error"]
    card = next(x for x in student.get("/api/courses").json if x["id"] == cid)
    assert card["tutor_locked"] == 1 and card["tutor_policy_locked"] is False
    publish("forbidden")
    assert tutor() == {"tutor_modes": '["socratic"]', "tutor_locked": 1}
    r = student.post(f"/api/tutor/{cid}/ask", {"message": "Om qanunu nədir?"})
    assert r.status == 423 and "sillabusu" in r.json["error"] and "müvəqqəti" not in r.json["error"]
    assert next(x for x in student.get("/api/courses").json if x["id"] == cid)["tutor_policy_locked"] is True
    publish("limited")
    assert tutor() == {"tutor_modes": '["socratic", "practice"]', "tutor_locked": 0}, "the forced lock is lifted, the modes are the policy's"


# ---------------------------------------------------------------- reading
def test_a_student_sees_only_the_published_version(app_db, actors):
    t, cid = actors["teacher"], actors["course"]
    student = app_db.client("student")
    actors["admin"].post(f"/api/directory/courses/{cid}/enrollments", {"user_id": student.user["id"]})   # alone too (T-21)
    if not student.get(f"/api/courses/{cid}/syllabus").json["published"]:           # alone, no earlier test published one
        vid = version(actors)
        assert step(t, actors, vid, "submit").status == 200 and step(actors["head"], actors, vid, "approve").status == 200
        assert step(actors["registrar"], actors, vid, "publish", override=True, note="Kafedranın qərarı №15").status == 200
    pub = student.get(f"/api/courses/{cid}/syllabus").json["published"]
    draft = version(actors, lambda d: d.update(description="Hələ dərc olunmamış qaralama"))
    assert student.get(f"/api/courses/{cid}/syllabus").json["published"]["id"] == pub["id"]
    assert "Hələ dərc olunmamış qaralama" not in student.get(f"/syllabus/{cid}").text
    assert "Hələ dərc olunmamış qaralama" not in student.get(f"/syllabus/{cid}?v={draft}").text, "?v= is staff only"
    assert student.get(f"/api/syllabi/{cid}").status == 403
    assert t.get(f"/api/syllabi/{cid}/diff?a={pub['id']}&b={draft}").json[0]["section"] == "description"


def test_the_queues_hold_what_waits_for_each_role(app_db, actors):
    t, head, reg = actors["teacher"], actors["head"], actors["registrar"]
    vid = version(actors, lambda d: d.update(description="Növbə üçün"))
    assert step(t, actors, vid, "submit").status == 200
    mine = next(x for x in head.get("/api/syllabi/queue").json["items"] if x["id"] == vid)
    assert mine["waiting_days"] == 0 and mine["actions"] == ["approve", "return"]
    assert vid not in [x["id"] for x in reg.get("/api/syllabi/queue").json["items"]]
    assert step(head, actors, vid, "approve").status == 200
    assert vid in [x["id"] for x in reg.get("/api/syllabi/queue").json["items"]]
    other = app_db.client("teacher")
    assert other.get("/api/syllabi/queue").status == 403


def test_a_unit_teacher_reads_but_does_not_draft(app_db, actors):
    t, admin = actors["teacher"], actors["admin"]
    head_teacher = q("SELECT id FROM users WHERE role='teacher' AND id<>? AND status='active' ORDER BY id LIMIT 1", (t.user["id"],))[0]["id"]
    cid = admin.post("/api/directory/courses", {"code": "SW-106", "name": "Başqasının başçılığı", "credits": 4, "term_id": actors["term"]["id"],
                                                "teacher_id": head_teacher, "department_id": actors["department"]}).json["id"]
    admin.post("/api/directory/units", {"course_id": cid, "kind": "lab", "teacher_id": t.user["id"]})
    assert t.get(f"/api/syllabi/{cid}").status == 200
    r = t.post(f"/api/syllabi/{cid}/draft")
    assert r.status == 403 and r.json["error"] == "Sillabusu fənnin rəhbər müəllimi yazır"
    assert t.post("/api/syllabi/999999/draft").status == 404


def test_the_state_lists_the_newest_fifty_versions(app_db, actors):
    # SA-14: every save is a version; the answer does not grow with them
    t, admin = actors["teacher"], actors["admin"]
    cid = admin.post("/api/directory/courses", {"code": "SW-107", "name": "Çox versiya", "credits": 4, "term_id": actors["term"]["id"],
                                                "teacher_id": t.user["id"], "department_id": actors["department"]}).json["id"]
    data = q("SELECT data FROM syllabus_versions WHERE course_id=? ORDER BY id DESC LIMIT 1", (actors["course"],))[0]["data"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at) VALUES(?,?,'draft',?,?,?)",
                      [(cid, k, data, t.user["id"], "2026-11-01T10:00:00") for k in range(1, 61)])
        c.commit()
    finally:
        c.close()
    st = t.get(f"/api/syllabi/{cid}").json
    assert len(st["versions"]) == 50 and st["versions_total"] == 60 and st["versions"][0]["version"] == 60


def test_the_assistant_is_rate_limited_per_user(app_db, actors, rate_limits):
    t, cid = actors["teacher"], actors["course"]
    got = [t.post(f"/api/syllabi/{cid}/draft").status for _ in range(31)]
    assert got[:30] == [200] * 30 and got[30] == 429
    # the same per-user counter: the copy and the assistant's generator route (SA-14)
    assert t.post(f"/api/syllabi/{cid}/copy", {"from": cid}).status == 429
    assert t.post(f"/api/syllabus/{cid}/generate", {}).status == 429
    rate_limits["ai"].reset()
    assert t.post(f"/api/syllabus/{cid}/generate", {}).status == 200
