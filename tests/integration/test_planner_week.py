"""Task 54 (PL-04 to PL-07): «Mənim həftəm» over the classwork tests' course (classfix.build_class: aysel in İT-25-1,
s002 in İT-25-2, s003 in KM-25-1).

PL-04  the week, today and the deadline list: real rows only, a status in classwork's words, never a score, feedback,
       rubric marks or a Radar score (STA-08), no draft work or exam, the student's own exams only (STA-06), safe links
       (STA-14), a fixed number of statements whatever the number of students;
PL-05  accepted blocks: placed, moved, deleted; the refusals with their reason; a repeat is the same block;
PL-06  «Lazım deyil» and «Təklifləri qaytar»;
PL-07  the preferences.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from zeka.core import clock
from zeka.legacy import common, store
from zeka.modules.planner import chat, service

from .classfix import assignment, build_class, due, enrol, q, run, typed_work, uid

API = "/api/planner"
FORBIDDEN = {"score", "feedback", "rubric_marks", "score_reason", "graded_by", "graded_at", "risk_before", "level_before", "drivers",
             "note", "created_by"}


def keys(v) -> set:
    if isinstance(v, dict):
        return set(v) | {k for x in v.values() for k in keys(x)}
    if isinstance(v, list):
        return {k for x in v for k in keys(x)}
    return set()


def items(week: dict, kind: str | None = None) -> list[dict]:
    return [x for d in week["days"] for x in d["items"] if kind is None or x["type"] == kind]


def exam_row(course: int, title: str, opens: datetime, status: str = "open", attempt_no: int = 1) -> int:
    utc = lambda t: (t - timedelta(hours=4)).replace(tzinfo=timezone.utc).isoformat(timespec="seconds")   # noqa: E731  (Baku: UTC+4)
    return run("INSERT INTO exams(course_id,title,opens_at,closes_at,duration_min,plan,secret,created_at,status,attempt_no) "
               "VALUES(?,?,?,?,60,'{}','s',?,?,?)", (course, title, utc(opens), utc(opens + timedelta(hours=2)), store.iso(store.now()), status, attempt_no))


def roster(eid: int, username: str, status: str):
    run("INSERT INTO exam_roster(exam_id,student_id,status,added_at) VALUES(?,?,?,?)", (eid, uid(username), status, store.iso(store.now())))


def plan_row(course: int, username: str, steps: list[dict], status: str = "open") -> int:
    t = store.iso(store.now())
    return run("INSERT INTO interventions(student_id,course_id,created_by,kind,status,plan,risk_before,level_before,drivers,note,created_at,"
               "updated_at,due_at) VALUES(?,?,?,'plan',?,?,0.81,'high','[{\"key\":\"attendance\"}]','Gizli müəllim qeydi',?,?,?)",
               (uid(username), course, uid("rauf"), status, json.dumps({"title": "Fərdi dəstək planı", "steps": steps}), t, t,
                store.iso(store.now() + timedelta(days=5))))


@pytest.fixture(scope="module")
def k(app_db):
    run("DELETE FROM planner_blocks")                                   # the demo's own two (B5, test_planner_demo.py)
    k = build_class(app_db, "PL-541")
    g1, g2, _ = k["groups"]
    k["a"] = assignment(k["lead"], k["course"], title="Həftənin işi", max_score=5, due_at=due(2))["id"]
    k["draft"] = assignment(k["lead"], k["course"], title="Qaralama iş", draft=True, due_at=due(3))["id"]
    k["other"] = assignment(k["lead"], k["course"], title="Başqa qrupun işi", due_at=due(3), targets=[{"group_id": g2}])["id"]
    k["late"] = assignment(k["lead"], k["course"], title="Gec qəbul", due_at=due(4))["id"]
    run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), k["late"]))
    k["refuse"] = assignment(k["lead"], k["course"], title="Gec qəbul olunmur", late_rule="refuse", due_at=due(4))["id"]
    run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), k["refuse"]))
    k["archived"] = assignment(k["lead"], k["course"], title="Arxiv iş", due_at=due(3))["id"]
    run("UPDATE assignments SET active=0 WHERE id=?", (k["archived"],))
    k["graded"] = typed_work(k["lead"], k["s1"], k["course"], g1)
    soon = store.now().replace(hour=9, minute=0, second=0) + timedelta(days=5)
    k["exam"] = exam_row(k["course"], "Aralıq imtahan", soon)
    roster(k["exam"], "aysel", "eligible")
    k["draft_exam"] = exam_row(k["course"], "Qaralama imtahan", soon, "draft")
    k["retake"] = exam_row(k["course"], "Təkrar imtahan", soon + timedelta(days=1), attempt_no=2)
    roster(k["retake"], "s002", "eligible")
    k["excluded"] = exam_row(k["course"], "Buraxılmadığım imtahan", soon + timedelta(days=2))
    roster(k["excluded"], "aysel", "excluded")
    k["plan"] = plan_row(k["course"], "aysel", [
        {"kind": "read", "title": "Mövzunu təkrarlayın", "text": "Oxuyun", "link": "javascript:alert(1)", "done": False},
        {"kind": "consult", "title": "Konsultasiya", "text": "Müəllimlə", "link": "https://evil.example/x", "done": False},
        {"kind": "practice", "title": "Məşq", "text": "Həll edin", "link": "/student/tutor/1", "done": True}])
    k["other_plan"] = plan_row(k["course"], "s002", [{"kind": "read", "title": "Oxu", "text": "", "link": "/x", "done": False}])
    return k


@pytest.fixture
def statements(monkeypatch):
    ran: list[str] = []
    real = common._note_write
    monkeypatch.setattr(common, "_note_write", lambda req, sql: ran.append(sql) or real(req, sql))
    return ran


def clean(sid: int):
    run("DELETE FROM planner_blocks WHERE student_id=?", (sid,))
    run("DELETE FROM planner_skips WHERE student_id=?", (sid,))
    run("DELETE FROM planner_prefs WHERE student_id=?", (sid,))


# ---------------------------------------------------------------- PL-04
def test_the_week_holds_the_student_s_rows_and_reasoned_suggestions(k):
    w = k["s1"].get(f"{API}/week").json
    assert [d["date"] for d in w["days"]][0] == "2026-11-16" and len(w["days"]) == 7 and w["today"] == "2026-11-19"
    assert items(w, "lesson")
    work = {x["ref"]: x for x in items(w, "deadline")}
    assert str(k["a"]) in work and work[str(k["a"])]["state"] == "assigned" and work[str(k["a"])]["urgency"] == "48h"
    sug = [x for x in items(w, "suggestion") if x["ref"] == str(k["a"])]
    assert len(sug) == 1 and sug[0]["of"] == 1 and "5 ballıq iş ≈ 1 saat" in sug[0]["reason"] and sug[0]["title"] == "Həftənin işi"
    late = [x for x in items(w, "suggestion") if x["ref"] == str(k["late"])]
    assert late and "Vaxtı keçib" in late[0]["reason"]
    assert not [x for x in items(w, "suggestion") if x["ref"] == str(k["refuse"])]      # refused when late: no block
    assert "Təklif qaydası" in w["rule"] and w["prefs"]["daily_max"] == 3
    en = k["s1"].get(f"{API}/week", lang="en").json
    assert [x for x in items(en, "suggestion") if x["ref"] == str(k["a"])][0]["reason"] != sug[0]["reason"]


def test_no_score_feedback_rubric_or_radar_score_leaves(k):
    for path in ("week", "today", "deadlines", "week?offset=-1"):
        body = k["s1"].get(f"{API}/{path}")
        assert body.status == 200
        assert not keys(body.json) & FORBIDDEN, (path, keys(body.json) & FORBIDDEN)
        assert "Gizli müəllim qeydi" not in body.text and "Əla" not in body.text and "0.81" not in body.text
    rows = {x["ref"]: x for x in k["s1"].get(f"{API}/deadlines").json["items"] if x["kind"] == "work"}
    assert rows[str(k["graded"])]["state"] == "returned"


def test_drafts_archived_work_and_other_students_exams_are_not_there(k):
    w, dl = k["s1"].get(f"{API}/week?offset=1").json, k["s1"].get(f"{API}/deadlines").json["items"]
    text = json.dumps([w, dl], ensure_ascii=False)
    for absent in ("Qaralama iş", "Başqa qrupun işi", "Arxiv iş", "Qaralama imtahan", "Təkrar imtahan"):
        assert absent not in text, absent
    exams = {x["ref"]: x for x in dl if x["kind"] == "exam"}
    assert set(exams) == {str(k["exam"]), str(k["excluded"])}
    assert exams[str(k["excluded"])]["state"] == "excluded" and exams[str(k["exam"])]["state"] == "open"
    sugs = items(k["s1"].get(f"{API}/week").json, "suggestion") + items(w, "suggestion")
    assert [x for x in sugs if x["kind"] == "exam" and x["ref"] == str(k["exam"])]
    assert not [x for x in sugs if x["kind"] == "exam" and x["ref"] == str(k["excluded"])]
    other = k["s2"].get(f"{API}/deadlines").json["items"]
    assert {x["ref"] for x in other if x["kind"] == "exam"} == {str(k["retake"])}          # s002 is on the retake's roster only


def test_statuses_are_classwork_s_words(k):
    dl = k["s1"].get(f"{API}/deadlines").json
    states = {x["ref"]: x for x in dl["items"] if x["kind"] == "work"}
    assert {x["state"] for x in states.values()} <= {"assigned", "revision", "missing", "submitted", "returned"}
    assert states[str(k["late"])]["state"] == "missing" and states[str(k["late"])]["accepts_late"] is True
    assert states[str(k["refuse"])]["accepts_late"] is False
    only = k["s1"].get(f"{API}/deadlines?open=1&course={k['course']}").json["items"]
    assert only and all(x["open"] and x["course_id"] == k["course"] for x in only)
    assert str(k["graded"]) not in {x["ref"] for x in only}


def test_plan_steps_are_read_as_stored_with_safe_links_and_no_write(k):
    w = k["s1"].get(f"{API}/week").json
    steps = {x["ref"]: x for x in w["steps"]}
    assert set(steps) == {f"plan:{k['plan']}:0", f"plan:{k['plan']}:1"}                    # a done step is not listed
    assert steps[f"plan:{k['plan']}:0"]["link"] == f"/student/plan/{k['plan']}" and steps[f"plan:{k['plan']}:0"]["open"]
    assert steps[f"plan:{k['plan']}:1"]["link"] == f"/student/plan/{k['plan']}" and not steps[f"plan:{k['plan']}:1"]["open"]
    assert "javascript" not in json.dumps(w) and "evil.example" not in json.dumps(w)
    assert q("SELECT plan, updated_at FROM interventions WHERE id=?", (k["plan"],))[0]["plan"].count('"done": false') == 2


def test_today_is_the_week_s_projection(k):
    t = k["s1"].get(f"{API}/today").json
    w = k["s1"].get(f"{API}/week").json
    today = next(d for d in w["days"] if d["today"])
    assert t["lessons"] == [x for x in today["items"] if x["type"] == "lesson"]
    assert str(k["a"]) in {x["ref"] for x in t["deadlines"]}
    assert t["block"] is None and t["suggestion"] == next(iter(items(w, "suggestion")), None)


def test_on_a_sunday_the_next_48_hours_are_not_cut_at_the_week_s_end(k, monkeypatch):
    """U-04: the home page's card and «Bu gün nə etməliyəm?» on Sunday name Tuesday morning's exam; the week stays seven days."""
    at = datetime(2026, 11, 22, 6, 0, tzinfo=timezone.utc)                   # Sunday 10:00 in Baku; the exam opens on Tuesday at 09:00
    monkeypatch.setattr(clock, "now", lambda: at)
    c = store.connect()
    try:
        user = store.row(c, "SELECT * FROM users WHERE id=?", (k["s1"].user["id"],))
        assert "Aralıq imtahan" in {x["title"] for x in service.today(c, user)["deadlines"]}
        assert "Aralıq imtahan" in json.dumps(chat.ask(c, user, "Bu gün nə etməliyəm?", "az"), ensure_ascii=False)
        assert len(service.week(c, user, 0)["days"]) == 7
    finally:
        c.close()


def test_a_page_is_a_fixed_number_of_statements_whatever_the_students(app_db, k, statements):
    def count(path):
        statements.clear()
        assert k["s1"].get(path).status == 200
        return len([x for x in statements if "sessions" not in x])
    base = {p: count(f"{API}/{p}") for p in ("week", "today", "deadlines", "warnings")}
    assert all(n <= 20 for n in base.values()), base              # the request's own session lookups included
    t = store.iso(store.now())
    for i in range(6):                                            # three times the course's students, each with blocks and work
        sid = run("INSERT INTO users(username,full_name,role,title,color,status,group_id) VALUES(?,?, 'student','','#333','active',?)",
                  (f"pl.s{i}", f"Tələbə {i}", k["groups"][0]))
        enrol(k["course"], f"pl.s{i}")
        run("INSERT INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (sid, "work", str(k["a"]), "2026-11-20", "18:00", "19:00", t, t))
    assert {p: count(f"{API}/{p}") for p in ("week", "today", "deadlines", "warnings")} == base


# ---------------------------------------------------------------- PL-05
def first_suggestion(client, ref: str) -> dict:
    return next(x for x in items(client.get(f"{API}/week").json, "suggestion") if x["ref"] == ref)


def test_a_suggestion_is_accepted_moved_and_deleted(k):
    s, ref = k["s1"], str(k["a"])
    clean(s.user["id"])
    x = first_suggestion(s, ref)
    body = {"kind": "work", "ref": ref, "day": x["day"], "start": x["start"]}
    r = s.post(f"{API}/blocks", body)
    assert r.status == 201 and r.json["end"] == x["end"]
    again = s.post(f"{API}/blocks", {**body, "end": x["end"]})
    assert again.status == 200 and again.json == r.json                     # a repeat is the same block, no new row
    assert q("SELECT COUNT(*) n FROM planner_blocks WHERE student_id=?", (s.user["id"],))[0]["n"] == 1
    w = s.get(f"{API}/week").json
    assert [b["id"] for b in items(w, "block")] == [r.json["id"]] and not [y for y in items(w, "suggestion") if y["ref"] == ref]
    assert items(w, "block")[0]["title"] == "Həftənin işi" and not items(w, "block")[0]["done"]
    m = s.put(f"{API}/blocks/{r.json['id']}", {"day": x["day"], "start": "20:00"})
    assert m.status == 200 and m.json["start"] == "20:00" and m.json["end"] == "21:00"
    assert s.put(f"{API}/blocks/{r.json['id']}", {"day": x["day"], "start": "20:00"}).json == m.json
    assert s.delete(f"{API}/blocks/{r.json['id']}").status == 200
    assert s.delete(f"{API}/blocks/{r.json['id']}").status == 404
    assert first_suggestion(s, ref)                                            # the item is suggested again


def test_a_late_work_still_accepted_takes_a_block_after_its_due_time(k):
    s = k["s1"]
    clean(s.user["id"])
    r = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["late"]), "day": "2026-11-22", "start": "12:00"})
    assert r.status == 201, r.text


@pytest.mark.parametrize("body,status,word", [
    ({"day": "2026-11-19", "start": "08:00"}, 400, "Keçmiş"),
    ({"day": "2026-12-05", "start": "10:00"}, 400, "14 gün"),
    ({"day": "2026-11-21", "start": "10:00"}, 400, "son vaxtdan sonra"),        # the work is due 2026-11-21 10:00
    ({"day": "2026-11-20", "start": "10:00", "end": "11:30"}, 400, "60 dəqiqə"),
    ({"day": "2026-11-20", "start": "10:10"}, 400, "start"),
])
def test_a_block_s_time_is_checked(k, body, status, word):
    s = k["s1"]
    clean(s.user["id"])
    r = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["a"]), **body})
    assert r.status == status and word in r.json["error"], r.text
    assert not q("SELECT 1 FROM planner_blocks WHERE student_id=?", (s.user["id"],))


def lesson_at(course: int, day: str, start: str, end: str):
    """A lesson of the course without a unit: every enrolled student's class that day."""
    run("INSERT INTO lessons(course_id,day,start,end,kind,room,status) VALUES(?,?,?,?,'lecture','A-1','scheduled')", (course, day, start, end))


def test_a_block_over_a_class_another_block_or_the_day_s_cap_is_a_conflict(k):
    s = k["s1"]
    clean(s.user["id"])
    lesson_at(k["course"], "2026-11-23", "19:00", "20:20")
    r = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["late"]), "day": "2026-11-23", "start": "19:30"})
    assert r.status == 409 and "dərs" in r.json["error"], r.text
    assert s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["late"]), "day": "2026-11-23", "start": "21:00"}).status == 201
    r = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["a"]), "day": "2026-11-20", "start": "21:00"})
    assert r.status == 201
    clash = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["late"]), "day": "2026-11-20", "start": "21:30"})
    assert clash.status == 409 and "başqa blok" in clash.json["error"]
    t = store.iso(store.now())
    for h in range(12):
        run("INSERT INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (s.user["id"], "work", str(k["late"]), "2026-11-24", f"{h:02d}:00", f"{h + 1:02d}:00", t, t))
    cap = s.post(f"{API}/blocks", {"kind": "work", "ref": str(k["late"]), "day": "2026-11-24", "start": "18:00"})
    assert cap.status == 409 and "12" in cap.json["error"]


def test_a_closed_item_of_the_student_is_a_conflict(k):
    s = k["s1"]
    for kind, ref in (("work", str(k["graded"])), ("work", str(k["refuse"])), ("exam", str(k["excluded"])),
                      ("step", f"plan:{k['plan']}:1"), ("step", f"plan:{k['plan']}:2")):
        r = s.post(f"{API}/blocks", {"kind": kind, "ref": ref, "day": "2026-11-20", "start": "20:00"})
        assert r.status == 409, (kind, ref, r.text)
        assert s.put(f"{API}/skips", {"kind": kind, "ref": ref}).status == 409


def test_a_block_s_work_handed_in_shows_done_and_a_class_moved_over_it_shows_a_clash(k):
    s = k["s1"]
    clean(s.user["id"])
    a = assignment(k["lead"], k["course"], title="Təhvil veriləcək", due_at=due(5))["id"]
    b = s.post(f"{API}/blocks", {"kind": "work", "ref": str(a), "day": "2026-11-20", "start": "19:00"}).json
    assert s.post(f"/api/assignments/{a}/submit", {"text": "Hazırdır"}).status == 200
    blk = next(x for x in items(s.get(f"{API}/week").json, "block") if x["id"] == b["id"])
    assert blk["done"] and not blk["clash"]
    lesson_at(k["course"], "2026-11-20", "18:30", "19:30")       # a class placed over the block later: shown, never moved
    blk = next(x for x in items(s.get(f"{API}/week").json, "block") if x["id"] == b["id"])
    assert blk["clash"]


# ---------------------------------------------------------------- PL-06
def test_not_needed_turns_off_the_item_s_suggestions_and_keeps_its_blocks(k):
    s, ref = k["s1"], str(k["late"])
    clean(s.user["id"])
    b = s.post(f"{API}/blocks", {"kind": "work", "ref": ref, "day": "2026-11-22", "start": "20:00"}).json
    assert "id" in b, b
    assert s.put(f"{API}/skips", {"kind": "work", "ref": ref}).json == {"kind": "work", "ref": ref, "skipped": True}
    assert s.put(f"{API}/skips", {"kind": "work", "ref": ref}).status == 200                 # the same state again
    w = s.get(f"{API}/week").json
    assert not [x for x in items(w, "suggestion") if x["ref"] == ref] and [x for x in items(w, "block") if x["id"] == b["id"]]
    assert {"kind": "work", "ref": ref, "course": "Sinif PL-541", "title": "Gec qəbul"} in w["skipped"]    # named for «Təklifləri qaytar»
    assert s.delete(f"{API}/skips", body={"kind": "work", "ref": ref}).json["skipped"] is False
    assert s.delete(f"{API}/skips", body={"kind": "work", "ref": ref}).status == 200
    clean(s.user["id"])
    assert first_suggestion(s, ref)


# ---------------------------------------------------------------- PL-07
def test_the_preferences(k):
    s = k["s1"]
    clean(s.user["id"])
    assert s.get(f"{API}/prefs").json == {"from": "09:00", "to": "21:00", "days": [1, 2, 3, 4, 5, 6], "daily_max": 3, "mute": [],
                                          "feed_extra": False, "digest": False}
    for bad in ({"x": 1}, {"from": "20:00", "to": "10:00"}, {"from": "10:00", "to": "11:00"}, {"days": []}, {"daily_max": 7},
                {"mute": ["grades"]}, {"student_id": 1}):
        r = s.put(f"{API}/prefs", bad)
        assert r.status == 400, (bad, r.text)
    r = s.put(f"{API}/prefs", {"daily_max": 0, "mute": ["score"], "digest": True})
    assert r.status == 200 and r.json["daily_max"] == 0 and r.json["mute"] == ["score"] and r.json["digest"] is True
    assert not items(s.get(f"{API}/week").json, "suggestion")
    w = s.get(f"{API}/week").json
    assert sum(u["hours"] for u in w["unplaced"]) > 0
    clean(s.user["id"])


# ---------------------------------------------------------------- PL-02: the pass-throughs
def test_the_pass_throughs_read_and_never_write(k):
    from zeka.legacy import radar
    from zeka.modules.classwork import service as classwork
    from zeka.modules.exam import service as exam
    c = store.connect()
    try:
        before = c.total_changes
        plans = radar.open_plans(c, uid("aysel"))
        assert c.total_changes == before and not c.in_transaction
    finally:
        c.close()
    mine = next(p for p in plans if p["id"] == k["plan"])
    assert set(mine) == {"id", "course_id", "kind", "title", "due_at", "steps"}
    assert {tuple(sorted(s)) for s in mine["steps"]} == {("done", "index", "kind", "link", "text", "title")}
    assert [s["link"] for s in mine["steps"]] == ["", "", "/student/tutor/1"]
    assert [name for name, _ in classwork.reminder_tiers()] == ["48h", "24h", "2h"]
    c = store.connect()
    try:
        assert {e["id"]: e["excluded"] for e in exam.dates_for_student(c, uid("aysel"), [k["course"]])} == {k["exam"]: False, k["excluded"]: True}
        assert {e["id"] for e in exam.dates_for_student(c, uid("s003"), [k["course"]])} == set()     # on no roster drawn
    finally:
        c.close()
