"""Step-up where it applies, write limits and the staff session's signal (Task 49, I-19, I-20, I-21; security amendments
SA-23, SA-24, SA-33).

Course SL-101 of the current term: the demo teacher's lecture for group SL-1 with thirteen students."""
import pytest

from zeka.core import config, security
from zeka.legacy import store

from .staff_accounts import code, demo_login, patch_clock, q, run, secure, uid

COMPONENTS = ["Sərbəst iş 1", "Sərbəst iş 2", "Laboratoriya / məşğələ", "Kollokvium 1", "Kollokvium 2"]
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
FIREFOX = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"


@pytest.fixture(autouse=True)
def setup(app_db, monkeypatch):
    patch_clock(monkeypatch)


@pytest.fixture(scope="module")
def world(app_db):
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    term = q("SELECT * FROM academic_terms WHERE active=1")[0]
    fid = admin.get("/api/directory/faculties").json["items"][0]["id"]
    group = admin.post("/api/directory/groups", {"name": "SL-1", "year": 2025, "faculty_id": fid}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "SL-101", "name": "Hədd sınağı", "credits": 5, "term_id": term["id"],
                                                   "teacher_id": teacher.user["id"]}).json["id"]
    unit = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    admin.put(f"/api/directory/units/{unit}/groups", {"group_ids": [group]})
    students = []
    for n in range(13):
        sid = admin.post("/api/directory/users", {"username": f"sl.{n}", "full_name": f"Hədd {n}", "role": "student", "group_id": group,
                                                  "student_no": f"SL{n:03d}"}).json["id"]
        admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": sid})
        students.append(sid)
    lesson = run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start) "
                 "VALUES(?,?,'00:00','00:30','Mühazirə',?,?,2,?,'00:00')", (course, store.now().date().isoformat(), unit, teacher.user["id"],
                                                                             store.now().date().isoformat()))
    cells = [{"student_id": s, "component": k, "score": 5} for s in students for k in COMPONENTS]
    assert teacher.put(f"/api/journal/courses/{course}/grades", {"cells": cells}).status == 200
    assert teacher.post(f"/api/journal/courses/{course}/grades/publish").status == 200
    return {"course": course, "students": students, "lesson": lesson, "teacher": teacher.user["id"]}


def score(world, sid, comp):
    return q("SELECT score FROM grades WHERE user_id=? AND course_id=? AND component=?", (sid, world["course"], comp))[0]["score"]


def teacher_session(app_db, agent=None):
    """The demo teacher's full session (from the demo login), kept when the test switches to prod."""
    mode, config.MODE = config.MODE, "demo"
    try:
        client = app_db.client()
        assert client.post("/api/auth/demo", {"role": "teacher"}, headers={"User-Agent": agent} if agent else {}).status == 200
        return client
    finally:
        config.MODE = mode


# ---------------------------------------------------------------- I-19, SA-23: step-up where the change is a published one
def test_a_draft_asks_no_code_and_a_published_score_s_change_does(app_db, world, monkeypatch):
    secret = secure(demo_login("teacher"))
    t = teacher_session(app_db)
    monkeypatch.setattr(config, "MODE", "prod")
    path = f"/api/journal/courses/{world['course']}/grades"
    s = world["students"][0]
    run("DELETE FROM grades WHERE user_id=? AND course_id=? AND component='İmtahan'", (s, world["course"]))
    assert t.put(path, {"cells": [{"student_id": s, "component": "İmtahan", "score": 30}]}).status == 200, "a new score is a draft"
    changed = {"cells": [{"student_id": s, "component": "Kollokvium 1", "score": 8}], "reason": "Yazı işi yenidən yoxlanıldı"}
    r = t.put(path, changed)
    assert r.status == 403 and r.json["code"] == "step_up_required"
    assert score(world, s, "Kollokvium 1") == 5 and q("SELECT 1 FROM audit WHERE action='step_up_asked' AND detail=?", (path,))
    assert t.post("/api/auth/step-up", {"code": code(secret)}).status == 200
    assert t.put(path, changed).status == 200 and score(world, s, "Kollokvium 1") == 8
    assert t.post(f"{path}/publish").status == 200, "publishing is a step-up route: the confirmation holds five minutes"


def test_a_step_up_route_takes_the_code_in_its_own_body(app_db, world, monkeypatch, rate_limits):
    secret = secure(demo_login("teacher"))
    t = teacher_session(app_db)
    monkeypatch.setattr(config, "MODE", "prod")
    path = f"/api/journal/courses/{world['course']}/grades/publish"
    wrong = t.post(path, {"code": "000000"})
    assert wrong.status == 403 and wrong.json["code"] == "code_required"
    assert q("SELECT stepup_failures FROM users WHERE id=?", (world["teacher"],))[0]["stepup_failures"] == 1, "a wrong code counts"
    assert t.post(path, {"code": code(secret)}).status == 200, "no separate confirmation needed"


# ---------------------------------------------------------------- I-20, SA-33: cells per account, across its sessions
def test_published_changes_are_sixty_an_hour_per_account(app_db, world, rate_limits):
    assert (rate_limits["grade_change"].limit, rate_limits["grade_change"].window) == (60, 3600)
    assert (rate_limits["grade_draft"].limit, rate_limits["grade_draft"].window) == (600, 600)
    assert (rate_limits["attendance"].limit, rate_limits["attendance"].window) == (500, 600)
    assert (rate_limits["step_up"].limit, rate_limits["step_up"].window) == (5, 300)
    teacher, other = app_db.client("teacher"), app_db.client("teacher")
    path = f"/api/journal/courses/{world['course']}/grades"
    cells = [{"student_id": s, "component": k, "score": 4} for s in world["students"] for k in COMPONENTS][:61]
    r = teacher.put(path, {"cells": cells, "reason": "Toplu yenidən yoxlama nəticəsi"})
    assert r.status == 429 and r.headers.get("Retry-After") == "3600"
    assert all(score(world, x["student_id"], x["component"]) != 4 for x in cells), "nothing written"
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='rate_limited' AND actor_id=?", (world["teacher"],))
    assert teacher.put(path, {"cells": cells[:60], "reason": "Toplu yenidən yoxlama nəticəsi"}).status == 200
    one = other.put(path, {"cells": [{**cells[60], "score": 3}], "reason": "Toplu yenidən yoxlama nəticəsi"})
    assert one.status == 429, "another session of the same account shares the count"


def test_attendance_marks_and_drafts_are_limited_and_nothing_is_written(app_db, world, rate_limits):
    rate_limits["attendance"].limit = 2
    teacher = app_db.client("teacher")
    marks = {str(s): "absent" for s in world["students"][:3]}
    r = teacher.put(f"/api/journal/lessons/{world['lesson']}/attendance", {"marks": marks})
    assert r.status == 429 and r.headers.get("Retry-After") == "600"
    assert not q("SELECT 1 FROM attendance WHERE lesson_id=?", (world["lesson"],)), "nothing written"
    rate_limits["grade_draft"].limit = 1
    s = world["students"][1]
    run("DELETE FROM grades WHERE course_id=? AND component='İmtahan'", (world["course"],))
    two = [{"student_id": s, "component": "İmtahan", "score": 20}, {"student_id": world["students"][2], "component": "İmtahan", "score": 20}]
    assert teacher.put(f"/api/journal/courses/{world['course']}/grades", {"cells": two}).status == 429


# ---------------------------------------------------------------- I-21: the staff session's network and browser
def test_a_staff_session_that_changes_browser_family_is_told_and_steps_up_again(app_db, world, monkeypatch):
    secret = secure(demo_login("teacher"))
    t = teacher_session(app_db, CHROME)
    chrome, firefox = {"User-Agent": CHROME}, {"User-Agent": FIREFOX.replace("133.0", "134.0")}
    monkeypatch.setattr(config, "MODE", "prod")
    sid = q("SELECT id FROM sessions WHERE user_id=? ORDER BY id DESC LIMIT 1", (world["teacher"],))[0]["id"]
    assert t.post("/api/auth/step-up", {"code": code(secret)}, headers=chrome).status == 200
    assert t.get("/api/me", headers={"User-Agent": CHROME.replace("131.0", "132.0")}).status == 200
    assert q("SELECT anomaly_at FROM sessions WHERE id=?", (sid,))[0]["anomaly_at"] is None, "a new version of the same browser is no change"
    assert t.get("/api/me", headers={"User-Agent": FIREFOX}).status == 200
    assert q("SELECT anomaly_at FROM sessions WHERE id=?", (sid,))[0]["anomaly_at"], "another browser family"
    assert q("SELECT 1 FROM audit WHERE action='session_anomaly' AND user_id=?", (world["teacher"],))
    assert q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security' AND title LIKE '%şəbəkəsi və ya brauzeri%'", (world["teacher"],))
    path = f"/api/journal/courses/{world['course']}/grades/publish"
    assert t.post(path, headers=firefox).json["code"] == "step_up_required", "the confirmation before the change no longer holds"
    assert t.post("/api/auth/step-up", {"code": code(secret)}, headers=firefox).status == 200
    assert t.post(path, headers=firefox).status == 200
    assert q("SELECT 1 FROM integrity_alerts WHERE rule='session_anomaly_action' AND actor_id=?", (world["teacher"],)), \
        "an act within an hour of the change is an alert"


def test_the_alert_of_an_act_after_a_change_is_kept_whatever_the_answer(app_db, world, monkeypatch, rate_limits):
    """The races audit (C6): the scores and marks are saved under the write lock, so a refusal after the step-up check
    rolls the alert back with the rest; it is written again."""
    secret = secure(demo_login("teacher"))
    t, fox = teacher_session(app_db, CHROME), {"User-Agent": FIREFOX}
    monkeypatch.setattr(config, "MODE", "prod")
    assert t.get("/api/me", headers=fox).status == 200                              # the session moves to another browser
    assert t.post("/api/auth/step-up", {"code": code(secret)}, headers=fox).status == 200

    def raised(rule):                                                               # an alert repeated in an hour is counted
        return q("SELECT COALESCE(SUM(count),0) n FROM integrity_alerts WHERE actor_id=? AND rule=?", (world["teacher"], rule))[0]["n"]
    acts, limits = raised("session_anomaly_action"), raised("rate_limited")
    cells = [{"student_id": s, "component": k, "score": 2} for s in world["students"] for k in COMPONENTS][:61]
    r = t.put(f"/api/journal/courses/{world['course']}/grades", {"cells": cells, "reason": "Toplu yenidən yoxlama nəticəsi"}, headers=fox)
    assert (r.status, raised("rate_limited"), raised("session_anomaly_action")) == (429, limits + 1, acts + 1)
    # a route that always asks the second factor: its handler refuses (no such course), the alert stays
    assert t.post("/api/journal/courses/999999/grades/publish", headers=fox).status == 404
    assert raised("session_anomaly_action") == acts + 2


def test_a_change_inside_one_network_is_no_signal_and_another_network_is(app_db, monkeypatch):
    monkeypatch.setattr(security.CFG, "proxy_hops", 1)
    t = app_db.client()
    assert t.post("/api/auth/demo", {"role": "teacher"}, headers={"X-Forwarded-For": "10.1.1.5"}).status == 200
    sid = q("SELECT id FROM sessions ORDER BY id DESC LIMIT 1")[0]["id"]
    assert t.get("/api/me", headers={"X-Forwarded-For": "10.1.1.9"}).status == 200
    assert q("SELECT anomaly_at FROM sessions WHERE id=?", (sid,))[0]["anomaly_at"] is None, "the same /24"
    assert t.get("/api/me", headers={"X-Forwarded-For": "10.1.2.5"}).status == 200
    assert q("SELECT anomaly_at, ip FROM sessions WHERE id=?", (sid,))[0]["ip"] == "10.1.2.5"
    assert q("SELECT anomaly_at FROM sessions WHERE id=?", (sid,))[0]["anomaly_at"]
    mine = next(x for x in t.get("/api/me/sessions", headers={"X-Forwarded-For": "10.1.2.5"}).json if x["current"])
    assert mine["anomaly_at"], "the profile shows it"
    s = app_db.client()
    assert s.post("/api/auth/demo", {"role": "student"}, headers={"X-Forwarded-For": "10.7.1.5"}).status == 200
    student = uid(demo_login("student"))
    assert s.get("/api/me", headers={"X-Forwarded-For": "10.8.1.5", "User-Agent": FIREFOX}).status == 200
    assert not q("SELECT 1 FROM audit WHERE action='session_anomaly' AND user_id=?", (student,)), "a student's session is not watched"
