"""Task 54, batch B2: the student planner's warnings, notices, morning digest, calendar feed and menu count.

A course of the term in progress («PW-101») for group PW-1 (three students, pw.s0..pw.s2) whose lecture is the demo
teacher's (rauf), with 45 lessons of 2 academic hours today: planned 90 hours, so with the university's 25 % limit 22 hours
may be missed (final-plan §1.12: 18 h is «watch», 22 h «critical», 23 h «out»). The absences are marked through the journal
(every mark a ledger event), so the job finds the course by the ledger, as it does in production.

W-03  the jobs: only the changed course, an unchanged row not written, a corrected absence 'ok', the sweep waits for an exam,
      no academic table written (STA-46), a student off the course loses the rows (STA-07);
W-02  ``returned_scores``: only returned work, never a work sent back for revision (STA-09);
W-04  the read: explained cards with one next step, no score of risk, muting, the live ``work`` card, the dean's office's
      exception (STA-13 b);
N-01  the two kinds in a student's settings only; N-02 a level told once, after 30 minutes (STA-12), the push neutral
      (STA-23), the university's switch (STA-40); N-03 the digest;
F-01  the calendar feed: unchanged until the student asks, then deadlines, exams and blocks without a status, a score or a
      plan (STA-22), a security notice for a new feed and for more in it (STA-20);
B-01  the menu count.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from zeka.core import clock
from zeka.core.i18n import S
from zeka.legacy import common, store
from zeka.modules.classwork import service as classwork
from zeka.modules.directory import service as directory
from zeka.modules.planner import warnings

from .classfix import assignment, build_class, due, q, run, student, uid

REAL = clock.now
API = "/api/planner"
FORBIDDEN = {"risk", "risk_score", "probability", "drivers", "risk_before", "level_before", "score_reason", "feedback"}


def conn():
    return store.connect()


def job(fn):
    c = conn()
    try:
        return fn(c)
    finally:
        c.close()


@pytest.fixture
def at(monkeypatch):
    """The clock at an aware UTC moment (the job, the service and the server read it); back to the suite's after."""
    def set_(t: datetime) -> datetime:
        monkeypatch.setattr(clock, "now", lambda: t)
        return t
    yield set_
    monkeypatch.setattr(clock, "now", REAL)


def later(minutes: float) -> datetime:
    return REAL() + timedelta(minutes=minutes)


@pytest.fixture(scope="module")
def w(app_db):
    admin, teacher = app_db.client("admin"), app_db.client("teacher")
    c = conn()
    try:
        term = directory.current_term(c)
    finally:
        c.close()
    fid = admin.get("/api/directory/faculties").json["items"][0]["id"]
    dep = admin.post("/api/directory/departments", {"faculty_id": fid, "code": "PWD", "name": "Planlayıcı kafedrası"}).json["id"]
    gid = admin.post("/api/directory/groups", {"name": "PW-1", "year": 2025, "faculty_id": fid}).json["id"]
    course = admin.post("/api/directory/courses", {"code": "PW-101", "name": "Planlayıcı sınağı", "credits": 5, "term_id": term["id"],
                                                   "department_id": dep, "teacher_id": teacher.user["id"]}).json["id"]
    unit = admin.post("/api/directory/units", {"course_id": course, "kind": "lecture", "teacher_id": teacher.user["id"]}).json["id"]
    assert admin.put(f"/api/directory/units/{unit}/groups", {"group_ids": [gid]}).status == 200
    sids = []
    for i in range(3):
        sid = admin.post("/api/directory/users", {"username": f"pw.s{i}", "full_name": f"Planlayıcı Tələbə {i}", "role": "student",
                                                  "group_id": gid, "student_no": f"PW-{i}"}).json["id"]
        assert admin.post(f"/api/directory/courses/{course}/enrollments", {"user_id": sid}).status == 200
        sids.append(sid)
    day = store.now().date().isoformat()
    lessons = [run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start,status) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (course, day, "00:00", "00:30", "Mühazirə", unit, teacher.user["id"], 2, day, f"00:{n:02d}", "scheduled"))
               for n in range(45)]
    job(warnings.run)                                   # the first run starts at the ledger's head
    return {"course": course, "students": sids, "lessons": lessons, "teacher": teacher, "admin": admin, "term": term,
            "s": [student(app_db, f"pw.s{i}") for i in range(3)], "marked": {sid: 0 for sid in sids}}


def mark(w, i: int, hours: int, status: str = "absent"):
    """Student ``i``'s first ``hours`` / 2 lessons marked ``status`` (from where the last call left off for 'absent')."""
    sid, teacher = w["students"][i], w["teacher"]
    have = w["marked"][sid]
    want = hours // 2
    span = range(have, want) if status == "absent" else range(want, have)
    for n in span:
        r = teacher.put(f"/api/journal/lessons/{w['lessons'][n]}/attendance", {"marks": {str(sid): status}})
        assert r.status == 200, r.text
    w["marked"][sid] = want if status == "absent" else min(have, want)


def row(sid: int, cid: int, kind: str = "attendance") -> dict | None:
    r = q("SELECT * FROM planner_warnings WHERE student_id=? AND course_id=? AND kind=?", (sid, cid, kind))
    return r[0] if r else None


def risks(sid: int) -> list[dict]:
    return q("SELECT * FROM notifications WHERE user_id=? AND kind='risk' ORDER BY id", (sid,))


# ---------------------------------------------------------------- W-03, N-02
def test_an_absence_puts_the_course_through_the_job_and_only_that_course(w, monkeypatch):
    seen: list[int] = []
    real = warnings.compute
    monkeypatch.setattr(warnings, "compute", lambda c, cid: seen.append(cid) or real(c, cid))
    sid = w["students"][0]
    mark(w, 0, 18)
    assert row(sid, w["course"]) is None                # nothing before the job runs: a request computes nothing
    job(warnings.run)
    assert seen == [w["course"]]
    r = row(sid, w["course"])
    assert r["level"] == "watch" and r["notify_at"] and r["notified_level"] is None
    facts = json.loads(r["facts"])
    assert facts["left"] == 2 and facts["missed_hours"] == 18 and facts["allowed_hours"] == 22 and set(facts) <= {
        "planned_hours", "missed_hours", "unexcused_hours", "excused_hours", "allowed_hours", "limit_percent", "per_lesson", "left"}
    assert risks(sid) == []                              # STA-12: told once the level has held 30 minutes
    before = r["updated_at"]
    seen.clear()
    job(warnings.run)
    assert seen == [] and row(sid, w["course"])["updated_at"] == before
    assert job(lambda c: warnings.refresh(c, w["course"])) == 0 and row(sid, w["course"])["updated_at"] == before   # nothing changed: no write


def test_a_level_is_told_once_after_30_minutes_and_a_worse_one_again(w, at):
    sid = w["students"][0]
    at(later(31))
    job(warnings.run)
    got = risks(sid)
    assert len(got) == 1 and json.loads(got[0]["title"])["az"] == "Davamiyyət xəbərdarlığı: Planlayıcı sınağı"
    assert json.loads(got[0]["body"])["az"] == "Ətraflı: Mənim həftəm" and got[0]["link"] == "/student/week"
    assert not re.search(r"\d", got[0]["title"] + got[0]["body"])          # §1.15: no number leaves the page
    job(warnings.run)
    assert len(risks(sid)) == 1                                              # the same level: never again
    at(REAL())
    mark(w, 0, 22)
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "critical" and len(risks(sid)) == 1
    at(later(62))
    job(warnings.run)
    assert len(risks(sid)) == 2 and row(sid, w["course"])["notified_level"] == "critical"


def test_a_mistaken_mark_corrected_within_30_minutes_tells_nobody(w, at):
    sid = w["students"][1]
    mark(w, 1, 22)
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "critical"
    at(later(10))
    mark(w, 1, 0, "present")
    job(warnings.run)
    r = row(sid, w["course"])
    assert r["level"] == "ok" and json.loads(r["facts"]) == {} and r["notify_at"] is None   # STA-10: the facts go with the condition
    at(later(45))
    job(warnings.run)
    assert risks(sid) == []


def test_ok_then_watch_again_is_not_told_twice(w, at):
    sid = w["students"][2]
    mark(w, 2, 18)
    job(warnings.run)
    at(later(31))
    job(warnings.run)
    assert len(risks(sid)) == 1
    at(REAL())
    mark(w, 2, 0, "present")
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "ok"
    mark(w, 2, 18)
    job(warnings.run)
    at(later(70))
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "watch" and len(risks(sid)) == 1


def test_the_jobs_write_no_academic_table(w):
    """STA-46: the job's trace holds the planner's tables, notifications and its pointer only."""
    written: set[str] = set()
    c = conn()
    c.set_trace_callback(lambda sql: written.update(m.group(1).lower() for m in re.finditer(
        r"^\s*(?:INSERT(?: OR \w+)? INTO|UPDATE|DELETE FROM)\s+(\w+)", sql, re.I)))
    try:
        warnings.refresh(c, w["course"], store.now() + timedelta(seconds=1))
        warnings.run(c)
        warnings.sweep(c)
    finally:
        c.close()
    assert written <= {"planner_warnings", "settings", "notifications", "push_outbox", "email_outbox", "rate_hits"}, written


def test_the_sweep_waits_while_an_exam_is_open_and_drops_a_closed_term_s_rows(w):
    t = store.now()
    utc = lambda x: (x - timedelta(hours=4)).replace(tzinfo=timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    eid = run("INSERT INTO exams(course_id,title,opens_at,closes_at,duration_min,plan,secret,created_at,status,attempt_no) "
              "VALUES(?,?,?,?,60,'{}','s',?,'open',1)", (w["course"], "Açıq imtahan", utc(t - timedelta(hours=1)), utc(t + timedelta(hours=1)), store.iso(t)))
    try:
        with pytest.raises(warnings.jobs.Wait):
            job(warnings.sweep)
    finally:
        run("DELETE FROM exams WHERE id=?", (eid,))
    run("INSERT INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since) VALUES(?,?,?,?,?,?,?,?)",
        (w["students"][0], 1_000_000, "score", "watch", "{}", "2020-01-01", "2020-01-01", "2020-01-01"))
    run("DELETE FROM settings WHERE key='planner_sweep'")
    assert job(warnings.sweep).startswith("courses ")
    assert row(w["students"][0], 1_000_000, "score") is None                 # a course of no term in progress
    assert row(w["students"][0], w["course"])["level"] == "critical"          # the term's course recomputed, nothing lost
    assert job(warnings.sweep) == "done today"


def test_a_run_cut_short_loses_no_course_and_tells_nobody_twice(w, at, monkeypatch):
    """STA-46: the pointer moves only in the transaction of the course's own rows, so a run that dies between two courses
    is taken up at the second, and the notice the finished one is due goes once."""
    other = q("SELECT id, course_id FROM lessons WHERE course_id<>? AND status='scheduled' AND day<=? ORDER BY day DESC LIMIT 1",
              (w["course"], store.now().date().isoformat()))[0]["course_id"]
    sid = w["students"][0]
    job(warnings.run)
    run("UPDATE planner_warnings SET level='watch', notified_level=NULL WHERE student_id=? AND course_id=? AND kind='attendance'",
        (sid, w["course"]))
    n, start = len(risks(sid)), q("SELECT value FROM settings WHERE key='planner_seq'")[0]["value"]
    head = int(json.loads(start))
    changed = [(w["course"], head), (other, head + 5)]
    monkeypatch.setattr(warnings.journal, "changed_courses", lambda c, after, limit: ([x for x in changed if x[1] >= after], head + 9))
    seen: list[int] = []
    real = warnings.compute

    def dies(c, cid):
        if cid == other and not seen.count(other):
            seen.append(cid)
            raise RuntimeError("the runner stops here")
        seen.append(cid)
        return real(c, cid)
    monkeypatch.setattr(warnings, "compute", dies)
    try:
        with pytest.raises(RuntimeError):
            job(warnings.run)
        assert row(sid, w["course"])["level"] == "critical", "the first course's rows are kept"
        assert json.loads(q("SELECT value FROM settings WHERE key='planner_seq'")[0]["value"]) == head + 5
        job(warnings.run)
        assert seen == [w["course"], other, other]
        assert json.loads(q("SELECT value FROM settings WHERE key='planner_seq'")[0]["value"]) == head + 9
        at(later(31))
        job(warnings.tell)
        job(warnings.tell)
        assert len(risks(sid)) == n + 1
    finally:
        run("UPDATE settings SET value=? WHERE key='planner_seq'", (start,))


def test_a_row_changed_behind_the_job_returns_to_the_journal_s_numbers(w):
    """STA-13: a planner row is a copy, never a source: the daily sweep puts the journal's numbers back."""
    sid = w["students"][0]
    good = row(sid, w["course"])
    run("UPDATE planner_warnings SET level='ok', facts='{\"left\": 9}' WHERE student_id=? AND course_id=? AND kind='attendance'", (sid, w["course"]))
    run("DELETE FROM settings WHERE key='planner_sweep'")
    job(warnings.sweep)
    back = row(sid, w["course"])
    assert (back["level"], json.loads(back["facts"])) == (good["level"], json.loads(good["facts"]))


def test_an_account_no_longer_active_is_told_nothing(w, at):
    """STA-07: a due notice of a deactivated student ends without a notice."""
    sid = w["students"][1]
    run("UPDATE planner_warnings SET level='watch', notified_level=NULL, notify_at=? WHERE student_id=? AND course_id=? AND kind='attendance'",
        (store.iso(store.now()), sid, w["course"]))
    run("UPDATE users SET status='inactive' WHERE id=?", (sid,))
    try:
        n = len(risks(sid))
        job(warnings.tell)
        assert len(risks(sid)) == n and row(sid, w["course"])["notify_at"] is None
    finally:
        run("UPDATE users SET status='active' WHERE id=?", (sid,))
        job(lambda c: warnings.refresh(c, w["course"]))


def test_a_student_off_the_course_loses_the_rows_and_the_card(w):
    sid = w["students"][1]
    mark(w, 1, 18)
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "watch"
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (store.now().date().isoformat(), sid, w["course"]))
    try:
        assert not [x for x in w["s"][1].get(f"{API}/warnings").json["items"] if x["course_id"] == w["course"]]
        assert w["s"][1].get("/api/badges").json["week"] == 0
        job(lambda c: warnings.refresh(c, w["course"]))
        assert row(sid, w["course"]) is None
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (sid, w["course"]))
    job(lambda c: warnings.refresh(c, w["course"]))


# ---------------------------------------------------------------- review 2026-12-22 (COR-1, COR-8, SEC-ST-1)
def test_a_change_in_a_closed_term_s_course_warns_of_nothing(w, at):
    """COR-1: a correction or an import in an ended term's course passes the pointer and leaves no row, card or notice."""
    now = store.iso(store.now())
    term = run("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
               "VALUES('PW-OLD','Bitmiş semestr','2025-09-15','2025-12-26','2026-01-05','2026-01-24',0,?,?)", (now, now))
    run("UPDATE courses SET term_id=? WHERE id=?", (term, w["course"]))
    before = {s: len(risks(s)) for s in w["students"]}
    was = q("SELECT value FROM settings WHERE key='planner_seq'")[0]["value"]
    try:
        run("UPDATE settings SET value='0' WHERE key='planner_seq'")            # every event of the course is unread again
        for _ in range(20):
            job(warnings.run)
        assert json.loads(q("SELECT value FROM settings WHERE key='planner_seq'")[0]["value"]) >= json.loads(was), "the pointer still passes"
        at(later(31))
        job(warnings.tell)
        assert not q("SELECT 1 FROM planner_warnings WHERE course_id=?", (w["course"],))
        assert {s: len(risks(s)) for s in w["students"]} == before
    finally:
        run("UPDATE courses SET term_id=? WHERE id=?", (w["term"]["id"], w["course"]))
        run("DELETE FROM academic_terms WHERE id=?", (term,))
        at(REAL())
        job(lambda c: warnings.refresh(c, w["course"]))
        run("UPDATE planner_warnings SET notified_level=level, notify_at=NULL WHERE course_id=?", (w["course"],))


def test_a_student_who_left_the_course_is_told_nothing(w):
    """COR-8: the enrolment ends after the level changed and before the notice is due."""
    sid = w["students"][0]
    run("UPDATE planner_warnings SET notified_level=NULL, notify_at=? WHERE student_id=? AND course_id=? AND kind='attendance'",
        (store.iso(store.now()), sid, w["course"]))
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", (store.now().date().isoformat(), sid, w["course"]))
    try:
        n = len(risks(sid))
        job(warnings.tell)
        assert len(risks(sid)) == n and row(sid, w["course"])["notify_at"] is None
    finally:
        run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (sid, w["course"]))
        run("UPDATE planner_warnings SET notified_level=level WHERE student_id=? AND course_id=?", (sid, w["course"]))


def test_a_correction_still_in_the_backlog_holds_the_notice(w, at, monkeypatch):
    """SEC-ST-1: the mark is corrected within 30 minutes, but the job is behind and reads another course first: the notice
    waits for the correction instead of telling a level the journal no longer has."""
    sid = w["students"][1]
    run("UPDATE planner_warnings SET notified_level='ok' WHERE student_id=? AND course_id=?", (sid, w["course"]))
    hours = 2 * w["marked"][sid]
    mark(w, 1, hours - 2, "present")
    job(warnings.run)
    mark(w, 1, hours)
    job(warnings.run)
    assert row(sid, w["course"])["notify_at"]
    n = len(risks(sid))
    mark(w, 1, 2, "present")                                                    # corrected: nearly nothing is missed
    real = warnings.journal.changed_courses
    monkeypatch.setattr(warnings.journal, "changed_courses", lambda c, after, limit: ([], after))      # the run reaches none of it
    at(later(31))
    job(warnings.run)
    job(warnings.tell)
    assert len(risks(sid)) == n and row(sid, w["course"])["notify_at"], "neither told nor lost"
    monkeypatch.setattr(warnings.journal, "changed_courses", real)
    job(warnings.run)
    assert row(sid, w["course"])["level"] == "ok"
    at(later(65))
    job(warnings.tell)
    assert len(risks(sid)) == n


# ---------------------------------------------------------------- W-04
def test_the_rule_names_the_levels_as_the_badges_do(w):
    """LA-1, LA-3: the rule's words are the levels' words in each language, and a component is named in the reader's."""
    for lang in ("az", "en", "ru"):
        rules = w["s"][0].get(f"{API}/warnings", lang=lang).json["rules"]
        for word in ("Diqqət", "Kritik", "Buraxılmır"):
            assert S(word, lang) in rules["attendance"], (lang, word)
        assert "%" not in rules["score"]
    assert "20 faiz bəndi" in w["s"][0].get(f"{API}/warnings").json["rules"]["score"]


def test_the_cards_explain_the_rule_and_name_one_next_step(w):
    out = w["s"][0].get(f"{API}/warnings")
    assert out.status == 200
    card = next(x for x in out.json["items"] if x["kind"] == "attendance" and x["course_id"] == w["course"])
    assert card["level"] == "critical" and card["facts"]["left"] == 0 and card["checked_at"]
    assert "90 saatdan 22 saat buraxılıb" in card["lines"][0] and "Növbəti üzrsüz qayıbda" in card["lines"][1]
    assert card["step"] == {"action": "message", "label": "Müəllimə yaz", "link": f"/messages?to={w['teacher'].user['id']}"}
    assert card["source"] == "/student/attendance" and "jurnal" in out.json["rules"]["attendance"]
    en = w["s"][0].get(f"{API}/warnings", lang="en").json["items"]
    assert next(x for x in en if x["kind"] == "attendance")["lines"][1] != card["lines"][1]

    def keys(v):
        return (set(v) | {k for x in v.values() for k in keys(x)}) if isinstance(v, dict) else {k for x in v for k in keys(x)} if isinstance(v, list) else set()
    assert not keys(out.json) & FORBIDDEN


def test_a_warning_shows_and_tells_the_teacher_nothing(w, at):
    """STA-11: the jobs, a read of the cards and an accepted block write no message, meeting, request or plan, and the
    teacher's Radar, class and menu answer byte for byte as before."""
    at(REAL())                                       # one moment: Radar's answer names the second it was read
    s, sid, t = w["s"][2], w["students"][2], w["teacher"]
    tables = ("conversation_messages", "office_bookings", "requests", "interventions")
    pages = ("/api/radar", f"/api/radar?course={w['course']}", f"/api/radar/student/{sid}?course={w['course']}", "/api/badges",
             f"/api/journal/courses/{w['course']}/standing")

    def seen():
        return [t.get(p).text for p in pages], [q(f"SELECT COUNT(*) n FROM {x}")[0]["n"] for x in tables], \
            q("SELECT COUNT(*) n FROM notifications WHERE user_id=?", (t.user["id"],))[0]["n"]     # nosec B608 - constant names
    before = seen()
    assert all(t.get(p).status == 200 for p in pages)
    job(warnings.run)
    job(warnings.sweep)
    assert any(x["kind"] == "attendance" for x in s.get(f"{API}/warnings").json["items"])
    assert s.put(f"{API}/prefs", {"mute": ["score"]}).status == 200 and s.put(f"{API}/prefs", {"mute": []}).status == 200
    assert s.post(f"{API}/ask", {"question": "Hansı xəbərdarlıqlarım var?"}).status == 200
    assert seen() == before


def test_a_watch_card_counts_the_absences_to_spare_and_follows_the_ladder(w):
    card = next(x for x in w["s"][2].get(f"{API}/warnings").json["items"] if x["kind"] == "attendance")
    assert card["level"] == "watch" and "Daha 3 üzrsüz qayıb olsa" in card["lines"][1]
    c = conn()
    try:
        before = store.setting(c, "tenant", {}) or {}
        store.set_setting(c, "tenant", {**before, "messaging": {"enabled": True, "student_dm": False, "read_receipts": True, "edit_minutes": 15}})
        c.commit()
        tid = w["teacher"].user["id"]
        assert q("SELECT 1 FROM office_hours WHERE teacher_id=? AND active=1", (tid,))     # the demo teacher keeps office hours
        step = next(x for x in w["s"][2].get(f"{API}/warnings").json["items"] if x["kind"] == "attendance")["step"]
        assert step == {"action": "office_hours", "label": "Qəbul saatına yazıl", "link": f"/office-hours?teacher={tid}"}
        held = [r["id"] for r in q("SELECT id FROM office_hours WHERE teacher_id=? AND active=1", (tid,))]
        run(f"UPDATE office_hours SET active=0 WHERE id IN ({','.join(map(str, held))})")
        try:
            step = next(x for x in w["s"][2].get(f"{API}/warnings").json["items"] if x["kind"] == "attendance")["step"]
            assert step["action"] == "attendance"                  # no writing to the teacher, no office hours: the journal page
        finally:
            run(f"UPDATE office_hours SET active=1 WHERE id IN ({','.join(map(str, held))})")
    finally:
        store.set_setting(c, "tenant", before)
        c.commit()
        c.close()


def test_a_muted_kind_has_no_card_no_count_and_no_notice(w, at):
    s, sid = w["s"][0], w["students"][0]
    assert s.get("/api/badges").json["week"] >= 1
    assert s.put(f"{API}/prefs", {"mute": ["attendance"]}).status == 200
    try:
        got = s.get(f"{API}/warnings").json
        assert not [x for x in got["items"] if x["kind"] == "attendance"] and got["muted"] == ["attendance"]
        assert s.get("/api/badges").json["week"] == 0
        n = len(risks(sid))
        mark(w, 0, 24)
        job(warnings.run)
        assert row(sid, w["course"])["level"] == "out"
        at(later(40))
        job(warnings.run)
        assert len(risks(sid)) == n and row(sid, w["course"])["notify_at"] is None    # muted: the wait ends, nobody is told
    finally:
        assert s.put(f"{API}/prefs", {"mute": []}).status == 200


def test_an_out_card_says_so_unless_the_dean_s_office_admitted_the_student(w):
    s, sid = w["s"][0], w["students"][0]
    card = next(x for x in s.get(f"{API}/warnings").json["items"] if x["kind"] == "attendance")
    assert card["level"] == "out" and "imtahana buraxılmırsınız" in card["lines"][1] and card["step"]["link"] == "/student/attendance"
    t = store.now()
    utc = lambda x: (x - timedelta(hours=4)).replace(tzinfo=timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    eid = run("INSERT INTO exams(course_id,title,opens_at,closes_at,duration_min,plan,secret,created_at,status,attempt_no) "
              "VALUES(?,?,?,?,60,'{}','s',?,'open',1)", (w["course"], "İmtahan", utc(t - timedelta(hours=1)), utc(t + timedelta(hours=1)), store.iso(t)))
    run("INSERT INTO exam_roster(exam_id,student_id,status,added_at) VALUES(?,?,?,?)", (eid, sid, "exception", store.iso(t)))
    try:
        card = next(x for x in s.get(f"{API}/warnings").json["items"] if x["kind"] == "attendance")
        assert card["exception"] and "dekanlıq istisna verib" in card["lines"][1] and "buraxılmırsınız" not in " ".join(card["lines"])
    finally:
        run("DELETE FROM exam_roster WHERE exam_id=?", (eid,))
        run("DELETE FROM exams WHERE id=?", (eid,))


def test_a_late_work_is_a_live_card_gone_once_handed_in(w):
    s = w["s"][1]
    a = assignment(w["teacher"], w["course"], title="Gecikən hesabat", due_at=due(2))["id"]
    run("UPDATE assignments SET due_at=? WHERE id=?", ((store.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), a))
    card = next(x for x in s.get(f"{API}/warnings").json["items"] if x["kind"] == "work")
    assert card["work_id"] == a and card["step"] == {"action": "open_work", "label": "İşi aç", "link": f"/student/work/{a}"}
    assert "«Gecikən hesabat» işinin vaxtı" in card["lines"][0] and q("SELECT 1 FROM planner_warnings WHERE kind='work'") == []
    assert s.post(f"/api/assignments/{a}/submit", {"text": "Hazırdır"}).status == 200
    assert not [x for x in s.get(f"{API}/warnings").json["items"] if x["kind"] == "work"]
    assert not q("SELECT 1 FROM notifications WHERE kind='risk' AND user_id=? AND link LIKE '%work%'", (w["students"][1],))


def test_a_low_published_score_is_a_score_card_never_a_notice(w):
    t = w["teacher"]
    table = t.get(f"/api/journal/courses/{w['course']}/grades").json
    col = next(x for x in table["columns"] if x["kind"] == "component")
    sid = w["students"][2]
    told = len(risks(sid))
    assert t.put(f"/api/journal/courses/{w['course']}/grades", {"cells": [{"student_id": sid, "component": col["key"], "score": 1}],
                                                                 "reason": "Planlayıcı sınağı"}).status == 200
    job(warnings.run)
    assert row(sid, w["course"], "score") is None                           # a draft is not a published score (STA-09)
    assert t.post(f"/api/journal/courses/{w['course']}/grades/publish").status == 200
    job(warnings.run)
    assert row(sid, w["course"], "score")["level"] in ("watch", "critical") and row(sid, w["course"], "score")["notify_at"] is None
    card = next(x for x in w["s"][2].get(f"{API}/warnings").json["items"] if x["kind"] == "score")
    assert f"{col['name']}: 1 / {col['max']:g} bal" in card["lines"][0] and card["source"] == "/student/grades"
    assert card["step"]["action"] in ("office_hours", "tutor", "message", "course")
    for lang in ("en", "ru"):                                                 # LA-3: the component in the reader's language, as on the grades page
        said = next(x for x in w["s"][2].get(f"{API}/warnings", lang=lang).json["items"] if x["kind"] == "score")["lines"][0]
        assert said.startswith(S(col["name"], lang) + ":") and S(col["name"], lang) != col["name"], said
    job(warnings.tell)
    assert len(risks(sid)) == told                                           # D6: a score is never a notice


# ---------------------------------------------------------------- W-02
def test_returned_scores_hold_only_returned_work_never_one_sent_back(app_db):
    k = build_class(app_db, "PW-201")
    g1 = k["groups"][0]
    ids = []
    for n, score in enumerate((4.5, 4, 1.5)):
        a = assignment(k["lead"], k["course"], title=f"İş {n}", max_score=5, targets=[{"group_id": g1}])["id"]
        sub = k["s1"].post(f"/api/assignments/{a}/submit", {"text": "Hazır"}).json["id"]
        assert k["lead"].post(f"/api/submissions/{sub}/grade", {"version_no": 1, "score": score}).status == 200
        ids.append((a, sub))
    c = conn()
    try:
        assert classwork.returned_scores(c, k["course"]) == {}                 # graded, not returned: not the student's yet
    finally:
        c.close()
    for _, sub in ids:
        assert k["lead"].post(f"/api/submissions/{sub}/return").status == 200
    assert k["lead"].post(f"/api/submissions/{ids[2][1]}/revision", {"version_no": 1, "note": "Düzəlt", "due_at": due(5)}).status == 200
    c = conn()
    try:
        assert classwork.returned_scores(c, k["course"]) == {uid("aysel"): [(ids[0][0], 90.0), (ids[1][0], 80.0)]}
    finally:
        c.close()


# ---------------------------------------------------------------- N-01, STA-23, STA-40
def test_the_planner_kinds_are_in_a_student_s_settings_only(w, app_db):
    kinds = {x["kind"]: x for x in w["s"][0].get("/api/me/notifications").json["kinds"]}
    assert {"risk", "digest"} <= set(kinds) and not kinds["risk"]["email"] and not kinds["digest"]["email"] and kinds["risk"]["push"]
    assert not {"risk", "digest"} & {x["kind"] for x in app_db.client("teacher").get("/api/me/notifications").json["kinds"]}


def test_the_push_of_a_warning_names_neither_the_kind_nor_the_course(w, monkeypatch):
    from zeka.modules.comms import service as comms
    got = []
    monkeypatch.setattr(comms, "available", lambda c: True)
    monkeypatch.setattr(comms.repo, "push_targets", lambda c, uids: [{"id": 1, "user_id": u, "status": "active", "prefs": "{}"} for u in uids])
    monkeypatch.setattr(comms.repo, "enqueue_push", lambda c, items: got.extend(items))
    c = conn()
    try:
        store.notify(c, w["students"][0], "risk", {"az": "Davamiyyət xəbərdarlığı: Planlayıcı sınağı"}, {"az": "Ətraflı"}, "/student/week")
        store.notify(c, w["students"][0], "digest", {"az": "Bu gün: 2 dərs, 1 son vaxt"}, {"az": "1 hazırlıq bloku"}, "/student/week")
        c.rollback()
    finally:
        c.close()
    for item in got:
        p = json.loads(item[3])
        assert p["t"]["az"] == "Mənim həftəm" and p["b"] == "" and p["l"] == "/student/week", p
        assert "Planlayıcı" not in item[3] and "xəbərdarlıq" not in item[3] and not re.search(r"\d", json.dumps(p["t"], ensure_ascii=False))
    assert len(got) == 2


def test_the_university_switches_the_notices_off_and_the_change_is_audited(w, at):
    admin = w["admin"]
    assert w["s"][0].put("/api/admin/settings/planner", {"value": {"notices": False, "model": False}}).status == 403
    assert w["teacher"].put("/api/admin/settings/planner", {"value": {"notices": False, "model": False}}).status == 403
    assert admin.put("/api/admin/settings/planner", {"value": {"notices": "no", "model": False}}).status == 400
    assert admin.put("/api/admin/settings/planner", {"value": {"notices": False, "model": False}}).status == 200
    try:
        audit = q("SELECT detail FROM audit WHERE action='settings_change' ORDER BY id DESC LIMIT 1")[0]["detail"]
        assert audit.startswith("planner · ") and '"notices": true' in audit and '"notices": false' in audit
        sid = w["students"][1]
        n = len(risks(sid))
        mark(w, 1, 22)
        job(warnings.run)
        assert row(sid, w["course"])["level"] == "critical"
        at(later(40))
        job(warnings.run)
        assert len(risks(sid)) == n and row(sid, w["course"])["notify_at"] is None
        assert w["s"][1].get(f"{API}/warnings").json["items"]                 # the page works on
    finally:
        assert admin.put("/api/admin/settings/planner", {"value": {"notices": True, "model": False}}).status == 200


# ---------------------------------------------------------------- N-03
def morning(hour: int, minute: int = 10) -> datetime:
    base = REAL().astimezone(clock.zone()).date()                          # the suite's today, whatever the patched clock
    local = datetime.combine(base + timedelta(days=1), datetime.min.time()).replace(hour=hour, minute=minute)
    return local.replace(tzinfo=clock.zone()).astimezone(timezone.utc)


def test_the_morning_digest_goes_once_with_numbers_only_to_who_asked(w, at):
    s0, s1 = w["s"][0], w["s"][1]
    sid0, sid1 = w["students"][0], w["students"][1]
    assert s0.put(f"{API}/prefs", {"digest": True}).status == 200
    day = (REAL().astimezone(clock.zone()).date() + timedelta(days=1)).isoformat()
    for n in range(2):                                   # tomorrow: two classes for PW-1
        run("INSERT INTO lessons(course_id,day,start,end,kind,unit_id,teacher_id,academic_hours,slot_day,slot_start,status) "
            "SELECT course_id, ?, ?, ?, kind, unit_id, teacher_id, 2, ?, ?, 'scheduled' FROM lessons WHERE id=?",
            (day, f"1{n}:00", f"1{n}:50", day, f"1{n}:00", w["lessons"][0]))
    at(morning(7, 40))
    assert job(warnings.digest) == "waiting for the morning"
    at(morning(8))
    before = q("SELECT COUNT(*) n FROM notifications WHERE kind='digest'")[0]["n"]
    assert job(warnings.digest).startswith("digests 1")
    got = q("SELECT * FROM notifications WHERE kind='digest' AND user_id=?", (sid0,))
    assert len(got) == 1 and json.loads(got[0]["title"])["az"] == "Bu gün: 2 dərs, 0 son tarix" and got[0]["link"] == "/student/week"
    assert "xəbərdarlıq" in json.loads(got[0]["body"])["az"]                 # the portal's copy only (STA-24)
    assert q("SELECT COUNT(*) n FROM notifications WHERE kind='digest'")[0]["n"] == before + 1   # nobody who did not ask
    at(morning(9))
    job(warnings.digest)
    assert len(q("SELECT * FROM notifications WHERE kind='digest' AND user_id=?", (sid0,))) == 1   # once a day
    run("INSERT INTO planner_prefs(student_id,digest,digest_day,data,updated_at) VALUES(?,1,'','{}',?)", (sid1, store.iso(store.now())))
    run("UPDATE lessons SET status='cancelled' WHERE day=? AND course_id=?", (day, w["course"]))
    job(warnings.digest)
    assert not q("SELECT 1 FROM notifications WHERE kind='digest' AND user_id=?", (sid1,))         # an empty day tells nothing
    assert q("SELECT digest_day FROM planner_prefs WHERE student_id=?", (sid1,))[0]["digest_day"] == day   # and is marked
    at(REAL())
    for s in (s0, s1):
        assert s.put(f"{API}/prefs", {"digest": False}).status == 200


def test_the_digest_waits_for_a_student_sitting_an_exam(w, at, monkeypatch):
    """STA-25: the morning letter is not sent into an exam."""
    s0, sid0 = w["s"][0], w["students"][0]
    assert s0.put(f"{API}/prefs", {"digest": True}).status == 200
    run("UPDATE planner_prefs SET digest_day='' WHERE student_id=?", (sid0,))
    run("UPDATE lessons SET status='scheduled' WHERE day=? AND course_id=?", ((REAL().astimezone(clock.zone()).date() + timedelta(days=1)).isoformat(), w["course"]))
    try:
        monkeypatch.setattr(warnings.exam, "taking", lambda c, uids: {sid0})
        at(morning(8, 20))
        n = len(q("SELECT 1 FROM notifications WHERE kind='digest' AND user_id=?", (sid0,)))
        job(warnings.digest)
        assert len(q("SELECT 1 FROM notifications WHERE kind='digest' AND user_id=?", (sid0,))) == n
        monkeypatch.setattr(warnings.exam, "taking", lambda c, uids: set())
        at(morning(8, 40))
        job(warnings.digest)
        assert len(q("SELECT 1 FROM notifications WHERE kind='digest' AND user_id=?", (sid0,))) == n + 1
    finally:
        at(REAL())
        assert s0.put(f"{API}/prefs", {"digest": False}).status == 200


# ---------------------------------------------------------------- F-01, STA-20, STA-22
def test_the_feed_carries_more_only_once_the_student_asks(w, at, app_db, monkeypatch):
    s, sid = w["s"][2], w["students"][2]
    at(REAL())
    n = len(q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security'", (sid,)))
    url = s.post("/api/me/calendar").json["url"]
    assert len(q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security'", (sid,))) == n + 1     # STA-20
    path = "/ical/" + url.rsplit("/ical/", 1)[1]
    a = assignment(w["teacher"], w["course"], title="Lent işi\r\nBEGIN:VEVENT", due_at=due(3))["id"]
    plain = app_db.client().get(path)
    assert plain.status == 200 and "work-" not in plain.text and "Lent işi" not in plain.text
    assert app_db.client().get(path).text == plain.text                        # the same feed, byte for byte
    assert s.put(f"{API}/prefs", {"feed_extra": True}).status == 200
    assert len(q("SELECT 1 FROM notifications WHERE user_id=? AND kind='security'", (sid,))) == n + 2
    assert q("SELECT detail FROM audit WHERE user_id=? AND action='calendar_feed' ORDER BY id DESC LIMIT 1", (sid,))[0]["detail"] == "extra_on"
    sug = next(x for d in s.get(f"{API}/week").json["days"] for x in d["items"] if x["type"] == "suggestion" and x["ref"] == str(a))
    blk = s.post(f"{API}/blocks", {"kind": "work", "ref": str(a), "day": sug["day"], "start": sug["start"]})
    assert blk.status in (200, 201), blk.text
    ran: list[str] = []
    monkeypatch.setattr(common, "_note_write", lambda req, sql, real=common._note_write: ran.append(sql) or real(req, sql))
    full = app_db.client().get(path).text
    reads = [x for x in ran if re.match(r"\s*(SELECT|WITH)", x, re.I)]
    assert 0 < len(reads) <= 12, (len(reads), reads)                          # STA-47: the feed with everything in it
    uids = re.findall(r"^UID:(.*)\r$", full, re.M)
    assert f"work-{a}@" in full and f"block-{blk.json['id']}@" in full
    assert all(re.fullmatch(r"[a-z]+-\d+(-[a-z]+)?@[\w.-]+", u) for u in uids), uids
    assert len(re.findall(r"^BEGIN:VEVENT\r$", full, re.M)) == len(uids) and "Hazırlıq · Planlayıcı sınağı" in full
    low = full.lower()
    for word in ("plan", "dəstək", "gec təqdim", "vaxtı keçib", "xəbərdarlıq", "qaytarılıb", "bal"):
        assert word not in low.replace("planlayıcı", ""), word
    assert s.put(f"{API}/prefs", {"feed_extra": False}).status == 200
    assert "work-" not in app_db.client().get(path).text and "block-" not in app_db.client().get(path).text
    assert s.delete("/api/me/calendar").status == 200
    assert app_db.client().get(path).status == 404
    s.delete(f"{API}/blocks/{blk.json['id']}")
    run("UPDATE assignments SET active=0 WHERE id=?", (a,))


def test_a_teacher_s_feed_gets_nothing_from_the_planner(w, app_db):
    t = w["teacher"]
    url = t.post("/api/me/calendar").json["url"]
    body = app_db.client().get("/ical/" + url.rsplit("/ical/", 1)[1]).text
    assert "work-" not in body and "block-" not in body and "exam-" not in body
    t.delete("/api/me/calendar")


# ---------------------------------------------------------------- B-01
def test_the_menu_count_is_one_indexed_query(w, monkeypatch):
    from zeka.modules.planner import repo
    seen: list[tuple] = []
    real = repo.row
    monkeypatch.setattr(repo, "row", lambda c, sql, args=(): seen.append((sql, args)) or real(c, sql, args))
    c = conn()
    try:
        assert repo.badge(c, w["students"][2], store.now().date().isoformat()) >= 1 and len(seen) == 1
        plan = " | ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + seen[0][0], seen[0][1]).fetchall())
        assert "SCAN" not in plan.replace("SCAN m", "").replace("SCAN json_each", ""), plan
    finally:
        c.close()
