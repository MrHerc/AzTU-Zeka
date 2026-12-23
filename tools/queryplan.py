"""Query plans of the load-test routes on a large dataset (tasks/todo.md, Tasks 7 and 42).

    python tools/queryplan.py [--dataset university] [--min-rows 1000] [--repeat 20]

Builds the dataset in a throw-away ZEKA_DATA directory with an open exam (tools/loadtest.py exam_setup) and a released one
that 1 200 students sat (``bulk_exam``: every exam table above --min-rows), serves the API in this process and sends, once
each: every route of the mixed scenario (READ and WRITE) as a student; the exam scenario as a student (enter, start, every
answer, view, submit) and the proctor board as the course's teacher; as a leader, the leadership dashboard (its one
request, /api/analytics: its Radar line and card are the periodic job's summary), the accreditation evidence (Task 39) and
the Radar page (/api/radar, the live campus-wide analysis); and as the academic office, the timetable builder's read
routes and one move (Task 48) over a term whose builder tables all hold more than --min-rows rows (``bulk_timetable``), then
the syllabus approval queue and the term overview over large syllabus and course tables (``bulk_syllabus``, AR-11); then
the screens of 2026-11-23/24 as each of their callers (``_screens``, scenario ``screens:<role>``, over ``bulk_screens``'s
programme, NICE map and copy sources; the syllabus program's queue and overview as a faculty's academic office and a
department head, review notes and «Cədvəlim» as each reviewer), each GET sent --repeat times: their p50/p95 are the report's ``screens``; and
the classroom's screens (Task 50, scenario ``classwork``: the teacher's classes, review queue, class, an assignment's
status, a work with its hints, the syllabus weeks, the copy sources and the feed; the student's «İşlərim» and feed; the
department head's counts) over ``bulk_classwork``'s tables, then the classroom's and the push channel's jobs (scenario
``jobs``: classwork.remind, .digest, .publish, .similarity, .files, push.send, the retention of hints and work files); and
messaging (Task 52, scenario ``messaging``: the inbox, a conversation's pages and polls, the search, the badge, a message,
a report opened and decided, office hours and their statistics, as each role that uses them) over ``bulk_messaging``'s
200 000 messages, then its jobs (messaging.notify, .digest, .files, the purge, the office-hours reminders); and the
teaching documents (Task 53, scenario ``content``: the lists, a document, its versions, figure, links and review, as the
teacher, the department head and a student) over ``bulk_content``'s 2 000 documents and 20 000 versions, then their
clean-up job.
student's planner (Task 54, scenario ``planner``: every route of «Mənim həftəm» with its writes and the assistant's
question, the badge and the calendar feed with everything in it, each GET sent --repeat times too) over ``bulk_planner``'s
200 000 study blocks, 30 000 warnings and 10 000 preferences, then its jobs, timed (the report's ``planner_jobs``:
planner.warnings over 200 changed courses with the longest hold of the write lock, planner.sweep, planner.digest for 200
students, the retention). Records each SQL statement the handlers run and prints, as
JSON, every statement whose EXPLAIN QUERY PLAN scans a table that has more than --min-rows rows, by scenario, and the
slowest routes. Exit 1 when a read, mixed or exam route scans one; the leader's routes are reported, not failed: the
dashboard counts every course's rows and the Radar page reads every student's records by design (docs/perf/task42.md).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

import loadtest

ROOT = Path(__file__).resolve().parents[1]
WRITES = re.compile(r"\s*(SELECT|WITH|UPDATE|DELETE)\b", re.I)
ALIAS = re.compile(r"\b(?:FROM|JOIN)\s+(\w+)(?:\s+(?:AS\s+)?(?!ON\b|WHERE\b|JOIN\b|LEFT\b|ORDER\b|GROUP\b|LIMIT\b)(\w+))?", re.I)


def scans(db: sqlite3.Connection, sql: str, sizes: dict[str, int], min_rows: int) -> list[str]:
    """The plan lines of ``sql`` that walk a whole table (or a whole index of it) with more than ``min_rows`` rows. A walk
    of a partial index is not one: it holds only the rows of its WHERE (a work queue: the queued texts, the work to check)."""
    alias = {(a or t).lower(): t.lower() for t, a in ALIAS.findall(sql)}
    out = []
    for *_, detail in db.execute("EXPLAIN QUERY PLAN " + sql):
        m = re.match(r"SCAN (\w+)(?: USING (?:COVERING )?INDEX (\w+))?", detail)
        if m and m.group(2) and _partial(db, m.group(2)):
            continue
        if m and sizes.get(alias.get(m.group(1).lower(), m.group(1).lower()), 0) > min_rows:
            out.append(detail)
    return out


def _partial(db: sqlite3.Connection, index: str) -> bool:
    r = db.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (index,)).fetchone()
    return bool(r and r[0] and re.search(r"\)\s*WHERE\b", r[0], re.I))


def _send(port: int, method: str, path: str, cookie: str, body=None) -> tuple[int, str, bytes]:
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        conn.request(method, path, body=None if body is None else json.dumps(body),
                     headers={"Cookie": cookie, "Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json", "X-Lang": "az"})
        r = conn.getresponse()
        return r.status, r.getheader("Set-Cookie") or "", r.read()
    finally:
        conn.close()


def _sid(set_cookie: str, step: str) -> str:
    m = re.search(r"zeka_sid=[^;]+", set_cookie)
    if not m:
        raise SystemExit(f"{step}: no session cookie")
    return m.group(0)


def _routes(student: str, news: list[int], exam: tuple[int, list[str], str], tt: dict, other: str = ""):
    """(scenario, method, path, cookie, body) in order. The caller sends each step and passes its answer back with
    ``send((set_cookie, body))``: the exam's steps need the session and the questions of the earlier ones. Every request
    is a step, so each one is timed and its statements carry its scenario (Checkpoint F, PY-F5)."""
    for _, method, path, who in loadtest.READ + loadtest.WRITE:
        if who != "t":                     # a teacher's route of the mix (/api/classes) runs in the classwork scenario
            yield "mixed", method, path.format(news=news[0]), student, None if method == "GET" else ({"theme": "dark"} if path.endswith("prefs") else {})
    eid, cookies, proctor = exam
    back, _ = yield "exam", "POST", f"/api/exams/{eid}/enter", cookies[0], {}
    sitting = _sid(back, "exam: enter")
    _, raw = yield "exam", "POST", f"/api/exams/{eid}/start", sitting, {}
    for q in json.loads(raw)["questions"]:
        yield "exam", "PUT", f"/api/exams/{eid}/answers/{q['id']}", sitting, {"value": str(q["id"])}
    yield "exam", "GET", f"/api/exams/{eid}", sitting, None
    yield "exam", "GET", f"/api/exams/{eid}/board?after=0", proctor, None
    yield "exam", "POST", f"/api/exams/{eid}/submit", sitting, {}
    back, _ = yield "leader", "POST", "/api/auth/demo", "", {"role": "leader"}
    leader = _sid(back, "leader: demo login")
    yield "leader", "GET", "/api/analytics", leader, None
    yield "leader", "GET", "/api/insight/evidence", leader, None
    yield "leader", "GET", "/api/radar", leader, None
    back, _ = yield "timetable", "POST", "/api/auth/demo", "", {"role": "office"}
    back, _ = yield "timetable", "POST", "/api/me/role", _sid(back, "timetable: demo login"), {"role": "academic_office"}
    ao, term, vid = _sid(back, "timetable: academic office"), tt["term"], tt["version"]
    b, v = f"/api/timetable/build/{term}", f"/api/timetable/versions/{vid}"
    for path in (b, f"{b}/readiness", f"{b}/units", f"{b}/groups", f"{b}/versions", f"{b}/teachers", f"{b}/teachers/{tt['teacher']}/availability",
                 f"{v}/grid?group_id={tt['group']}", f"{v}/grid?teacher_id={tt['teacher']}", f"{v}/grid?room_id={tt['room']}",
                 f"{v}/unplaced", f"{v}/scorecard", f"{v}/hours", f"{v}/placements/{tt['placement']['id']}/options", "/api/timetable/settings"):
        yield "timetable", "GET", path, ao, None
    p = tt["placement"]
    yield "timetable", "POST", f"{v}/placements/{p['id']}/move", ao, {"weekday": p["weekday"], "period": p["period"],
                                                                      "room_id": p["room_id"], "rev": 0}
    # the syllabus approval queue a page at a time (AR-11) and a term's overview, over bulk_syllabus's versions
    for path in ("/api/syllabi/queue", "/api/syllabi/queue?page=2", f"/api/syllabi/overview?term={term}",
                 f"/api/syllabi/overview?term={term}&state=none&format=csv"):
        yield "syllabus", "GET", path, ao, None
    back, _ = yield "syllabus", "POST", "/api/auth/demo", "", {"role": "office"}
    yield "syllabus", "GET", f"/api/syllabi/overview?term={term}&q=QP", _sid(back, "syllabus: dean's office"), None
    yield "syllabus", "GET", f"/verify/syllabus/{tt['verify']}", "", None        # the public check of a printed syllabus (SA-6)
    yield from _classwork(other, tt["classwork"])
    yield from _messaging(other, tt["messaging"])
    yield from _tutor(tt["tutor"], other)
    yield from _content(tt["content"], other)
    yield from _planner(other)
    yield from _screens(tt)


def _classwork(student: str, cw: dict):
    """Task 50: the teacher's «Siniflərim» (cards, review queue, a class, an assignment's status, the feed) and the
    student's «İşlərim» and feed, over bulk_classwork's tables."""
    back, _ = yield "classwork", "POST", "/api/auth/demo", "", {"role": "teacher"}
    teacher, cid, aid, g = _sid(back, "classwork: demo login"), cw["course"], cw["assignment"], cw["group"]
    for path in ("/api/classes", "/api/classes/review", "/api/classes/review?page=2", f"/api/classes/{cid}/{g}",
                 f"/api/assignments/{aid}/status", f"/api/assignments/{aid}/status?group={g}", f"/api/assignments/{aid}",
                 f"/api/courses/{cid}/assignments", f"/api/courses/{cid}/posts", f"/api/courses/{cid}/posts?before={cw['post']}"):
        yield "classwork", "GET", path, teacher, None
    # batch E: a work with its rubric levels and similarity hints, the syllabus weeks, the copy sources
    for path in (f"/api/submissions/{cw['submission']}", f"/api/courses/{cid}/weeks", f"/api/courses/{cid}/assignments/sources"):
        yield "classwork", "GET", path, teacher, None
    for path in ("/api/me/work", "/api/me/work?days=7", "/api/me/work?status=returned", f"/api/courses/{cid}/posts",
                 f"/api/courses/{cid}/assignments", f"/api/assignments/{aid}", f"/api/assignments/{aid}/comments"):
        yield "classwork", "GET", path, student, None
    back, _ = yield "classwork", "POST", "/api/auth/demo", "", {"role": "dept_head"}       # CW-45: the department's counts
    head = _sid(back, "classwork: department head")
    for path in ("/api/classes/department", f"/api/classes/department/{cid}"):
        yield "classwork", "GET", path, head, None


def _messaging(student: str, mg: dict):
    """Task 52 (SC-01): the inbox, a conversation's pages and polls, the search, the people lookup, the badge, a message,
    a read mark, a report and the office hours as the scenario's student; the inbox, a class conversation, its options,
    members and a hidden message, the office hours as the demo teacher; the report queue, a report opened and decided as
    the academic office; the office hours' statistics as the dean's office and the department head; the administrator's
    totals. Over bulk_messaging's tables."""
    api, d, ch = "/api/messaging", mg["direct"], mg["chat"]
    _, raw = yield "messaging", "GET", f"{api}/conversations", student, None
    box = json.loads(raw)
    tail = box["items"][-1]
    for path in (f"{api}/conversations?before_at={urllib.parse.quote(tail['last_at'])}&before_id={tail['id']}", f"{api}/conversations/{d}",
                 f"{api}/conversations/{d}?before={mg['before']}", f"{api}/conversations/{d}?after={mg['before']}",
                 f"{api}/conversations/{d}?after=999999999", f"{api}/conversations/{ch}", f"{api}/conversations/{ch}/members",
                 f"{api}/search?q={urllib.parse.quote(mg['word'])}", f"{api}/search?q={urllib.parse.quote(mg['word'] + ' söz7')}",
                 f"{api}/people?q=Test", "/api/badges", "/api/office-hours/teachers", "/api/office-hours/bookings"):
        yield "messaging", "GET", path, student, None
    _, raw = yield "messaging", "GET", f"/api/office-hours/teachers/{mg['teacher']}/free", student, None
    slot = json.loads(raw)[0]
    yield "messaging", "POST", "/api/office-hours/book", student, {"hours_id": slot["hours_id"], "day": slot["day"], "start": slot["start"]}
    _, raw = yield "messaging", "POST", f"{api}/conversations/{d}/messages", student, {"text": "Yük sınağı: sual", "key": "qp-student-1"}
    mid = json.loads(raw)["id"]
    yield "messaging", "POST", f"{api}/conversations/{d}/messages", student, {"text": "Yük sınağı: sual", "key": "qp-student-1"}   # MSA-08
    yield "messaging", "POST", f"{api}/conversations/{d}/read", student, {"up_to": mid}
    yield "messaging", "POST", f"{api}/conversations/{ch}/messages", student, {"text": "Sinifdə sual", "key": "qp-student-2"}
    yield "messaging", "POST", f"{api}/conversations/{ch}/read", student, {"up_to": 999999999}
    yield "messaging", "POST", f"{api}/messages/{mg['student_msg']}/report", student, {"reason": "spam"}
    back, _ = yield "messaging", "POST", "/api/auth/demo", "", {"role": "teacher"}
    teacher = _sid(back, "messaging: demo teacher")
    for path in (f"{api}/conversations", f"{api}/conversations/{d}", f"{api}/conversations/{ch}", f"{api}/conversations/{ch}?after=0",
                 f"{api}/channels/options", f"{api}/conversations/{ch}/members", f"{api}/search?q={urllib.parse.quote(mg['word'])}",
                 f"{api}/people?q=Test", "/api/badges", "/api/office-hours", "/api/office-hours/bookings", "/api/office-hours/closed"):
        yield "messaging", "GET", path, teacher, None
    yield "messaging", "POST", f"{api}/conversations/{d}/messages", teacher, {"text": "Cavab", "key": "qp-teacher-1"}
    yield "messaging", "POST", f"{api}/messages/{mg['student_msg']}/hide", teacher, {}
    back, _ = yield "messaging", "POST", "/api/auth/demo", "", {"role": "office"}
    office = _sid(back, "messaging: dean's office")
    for path in ("/api/office-hours/stats", f"{api}/conversations", f"{api}/people?q=Test", "/api/badges"):
        yield "messaging", "GET", path, office, None
    back, _ = yield "messaging", "POST", "/api/me/role", office, {"role": "academic_office"}
    ao, rid = _sid(back, "messaging: academic office"), mg["report"]
    for path in (f"{api}/reports", f"{api}/reports?status=closed", f"{api}/reports?status=closed&before=2026-11-05T10:00:00",
                 f"{api}/reports/{rid}", "/api/badges"):
        yield "messaging", "GET", path, ao, None
    yield "messaging", "POST", f"{api}/reports/{rid}/open", ao, {"reason": "Yük sınağı: şikayətə baxış"}
    yield "messaging", "POST", f"{api}/reports/{rid}/decide", ao, {"outcome": "unfounded"}
    back, _ = yield "messaging", "POST", "/api/auth/demo", "", {"role": "dept_head"}
    head = _sid(back, "messaging: department head")
    for path in ("/api/office-hours/stats", f"{api}/conversations", f"{api}/people?q=Test", "/api/badges"):
        yield "messaging", "GET", path, head, None
    back, _ = yield "messaging", "POST", "/api/auth/demo", "", {"role": "admin"}
    yield "messaging", "GET", "/api/admin/messaging", _sid(back, "messaging: administrator"), None


def _jobs(c) -> None:
    """SA-61: the classroom's and the push channel's periodic jobs over the same tables, in this process."""
    from zeka.modules.classwork import service as classwork
    from zeka.modules.comms import service as comms
    from zeka.legacy import store
    exam_open = classwork.exam.open_count
    classwork.exam.open_count = lambda c: 0           # the open exam of the exam scenario would make the similarity job wait
    try:
        for job in (classwork.remind, classwork.publish_due, classwork.similarity, classwork.clean_files, comms.send_push):
            job(c)
            c.commit()
        classwork.digest(c, store.now().replace(hour=classwork.DIGEST_HOUR + 1))      # the digest runs from 8 o'clock on
        classwork.purge_old(c, 1)
    finally:
        classwork.exam.open_count = exam_open
    from zeka.modules.messaging import service as messaging           # Task 52 (SC-01): messaging's jobs and retention
    from zeka.legacy import periodic
    from zeka.modules.qa import office_hours
    morning, messaging.now = messaging.now, lambda: morning().replace(hour=messaging.DIGEST_HOUR + 1)
    try:
        for job in (messaging.notify_channels, messaging.digest, messaging.clean_files):
            job(c)
            c.commit()
        messaging.unseen(c)                                 # ops.check's count of reports no academic office may review
        messaging.totals(c)
        messaging.purge(c, 120)
        office_hours.remind(c, periodic._once)
        c.commit()
    finally:
        messaging.now = morning


def _screens(tt: dict):
    """The screens added on 2026-11-23/24 as each of their callers opens them, every filter and spreadsheet: timed
    --repeat times each (p50/p95), their statements explained like the others'. The scenario names the role."""
    term, v, sid, cid, dep = tt["term"], f"/api/timetable/versions/{tt['version']}", tt["programme"], tt["course"], tt["department"]
    ov = f"/api/syllabi/overview?term={term}"
    cookies = {}
    for role in ("academic_office", "office", "leader", "dept_head", "admin", "teacher"):
        back, _ = yield "screens:login", "POST", "/api/auth/demo", "", {"role": role}
        cookies[role] = _sid(back, f"screens: {role}")
    # the syllabus program, S17: the department head acting as its faculty's academic office (a faculty grant, bulk_screens)
    back, _ = yield "screens:login", "POST", "/api/auth/demo", "", {"role": "dept_head"}
    back, _ = yield "screens:login", "POST", "/api/me/role", _sid(back, "screens: faculty"), {"role": "academic_office"}
    cookies["faculty_office"] = _sid(back, "screens: faculty academic office")
    steps = [(role, ov + f) for role in ("academic_office", "office", "leader", "dept_head", "faculty_office")
             for f in ("", "&state=published", "&state=none", f"&department={dep}", "&q=QP-1", "&page=2", "&format=csv")]
    steps += [(role, f"/api/syllabi/queue?page={page}") for role in ("dept_head", "academic_office", "faculty_office", "admin")
              for page in (1, 2)]
    steps += [("academic_office", f"{v}/hours{f}") for f in ("", "?outside=1", f"?department_id={dep}", "?offset=100", "?format=csv")]
    steps += [(role, f"/api/frameworks/coverage?programme={sid}") for role in ("academic_office", "dept_head", "leader", "admin")]
    steps += [("leader", f"/api/frameworks/coverage?programme={sid}&role={tt['work_role']}"),
              ("leader", f"/api/frameworks/coverage?programme={sid}&format=csv"), ("academic_office", "/api/frameworks/programmes"),
              ("teacher", f"/api/syllabi/{cid}/sources")]
    steps += [("teacher", f"/api/syllabi/{cid}/prerequisites?q=" + urllib.parse.quote(q)) for q in ("QS", "köhnə fənn 11", "elm", "yü")]
    steps += [(role, f"/api/syllabi/{cid}/notes") for role in ("teacher", "academic_office")]      # the syllabus program, S4
    # S17: a reviewer's notes and «Cədvəlim» of a course in their scope (a programme course; the teacher's own for the rest)
    steps += [(role, f"/api/syllabi/{qp}/notes") for qp in (tt["qp_course"],) for role in ("dept_head", "office", "faculty_office")]
    steps += [(role, f"/api/timetable/courses/{x}/mine") for role, x in (("teacher", cid), ("academic_office", cid), ("office", cid),
                                                                          ("dept_head", tt["qp_course"]), ("faculty_office", tt["qp_course"]))]
    # Task 49 (I-23, I-26): the grade ledger, the alerts and the audit log, each filter on its own index (bulk_integrity)
    i = tt["integrity"]
    steps += [("academic_office", "/api/integrity/ledger" + f) for f in ("", "?page=3", f"?course={cid}", f"?student={i['student']}",
                                                                          f"?actor={i['actor']}", "?kind=baseline", f"?from={i['day']}&to={i['day']}",
                                                                          f"?course={cid}&kind=baseline&page=2")]
    steps += [("teacher", f"/api/integrity/ledger?course={cid}"), ("leader", "/api/integrity/runs"), ("admin", "/api/integrity/roots")]
    steps += [("academic_office", "/api/integrity/alerts" + f) for f in ("", "?state=done", "?severity=high", "?rule=bulk", "?page=2")]
    steps += [("admin", "/api/admin/audit" + f) for f in ("", "?page=3", f"?user={i['actor']}", "?action=probe", "?object=probe",
                                                         f"?from={i['day']}&to={i['day']}", "?ip=10.0.0.7", f"?request={i['request']}",
                                                         "?action=probe&format=csv")]
    # Task 49 (I-29, SA-32): the term's statements, as the dean's office, the academic office, a teacher and a department head list them
    steps += [(role, "/api/journal/statements" + f) for role in ("office", "academic_office") for f in ("", "?status=closed", "?page=2")]
    steps += [("teacher", "/api/journal/statements"), ("dept_head", "/api/journal/statements")]
    for role, path in steps:
        yield f"screens:{role}", "GET", path, cookies[role], None


BULK = 1200


def bulk_exam(data: Path, eid: int, n: int = BULK) -> None:
    """A second exam of the same course, released, that ``n`` other students sat: roster, forms, attempts, answers and
    events. One sitting student leaves every exam table under --min-rows, where a scan would not show (Checkpoint F, TE-F6)."""
    db = sqlite3.connect(data / "campus.db")
    try:
        cid = db.execute("SELECT course_id FROM exams WHERE id=?", (eid,)).fetchone()[0]
        qids = [r[0] for r in db.execute("SELECT id FROM questions WHERE course_id=? ORDER BY id LIMIT 3", (cid,))]
        students = [r[0] for r in db.execute("SELECT id FROM users WHERE role='student' AND status='active' ORDER BY id LIMIT ? OFFSET 1", (n,))]
        if len(students) < n:
            raise SystemExit(f"the dataset has {len(students) + 1} students; the bulk exam needs {n + 1}")
        t = "2026-01-15T09:00:00+00:00"
        bulk = db.execute("INSERT INTO exams(course_id,kind,title,opens_at,closes_at,duration_min,plan,status,secret,created_at,opened_at,closed_at) "
                          "VALUES(?,'main','Keçmiş yük imtahanı',?,?,120,'[]','released','bulk',?,?,?)", (cid, t, t, t, t, t)).lastrowid
        db.executemany("INSERT INTO exam_roster(exam_id,student_id,status,added_at) VALUES(?,?,'eligible',?)", [(bulk, s, t) for s in students])
        db.executemany("INSERT INTO exam_forms(exam_id,student_id,seed,items,created_at) VALUES(?,?,?,?,?)",
                       [(bulk, s, str(s), json.dumps([{"qid": q} for q in qids]), t) for s in students])
        db.executemany("INSERT INTO exam_attempts(exam_id,student_id,started_at,deadline_at,submitted_at,status,score,max_score) "
                       "VALUES(?,?,?,?,?,'submitted',1,3)", [(bulk, s, t, t, t) for s in students])
        attempts = [r[0] for r in db.execute("SELECT id FROM exam_attempts WHERE exam_id=?", (bulk,))]
        db.executemany("INSERT INTO exam_answers(attempt_id,qid,value,saved_at) VALUES(?,?,'1',?)", [(a, q, t) for a in attempts for q in qids])
        db.executemany("INSERT INTO exam_events(exam_id,seq,kind,actor_id,student_id,data,at) VALUES(?,?,'attempt.started',?,?,'{}',?)",
                       [(bulk, i, s, s, t) for i, s in enumerate(students, 1)])
        db.commit()
    finally:
        db.close()


def bulk_timetable(data: Path, n: int = 3000) -> dict:
    """A draft of the current term over ``n`` synthetic units (1 200 teachers, 150 groups, the demo's rooms): placements,
    unplaced meetings, unit needs, availability cells and statuses, group shifts, every builder table above --min-rows
    (Task 48). A group's units take distinct slots, at most 4 a day, odd and even weeks in turn; the first unit is online, so the move
    the scenario sends (to its own slot) passes every rule. Ids only, no real name."""
    db = sqlite3.connect(data / "campus.db")
    try:
        t = "2026-09-01T09:00:00"
        term = db.execute("SELECT id FROM academic_terms WHERE active=1 ORDER BY teaching_start DESC LIMIT 1").fetchone()[0]
        dep = db.execute("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(1,'QPT','Yük kafedrası',1,?,?)",
                         (t, t)).lastrowid
        db.executemany("INSERT INTO study_groups(name,year,faculty_id,active) VALUES(?,2025,1,1)", [(f"QP-{g}",) for g in range(150)])
        groups = [r[0] for r in db.execute("SELECT id FROM study_groups WHERE name LIKE 'QP-%' ORDER BY id")]
        db.executemany("INSERT INTO users(username,full_name,role,title,color,department_id) VALUES(?,?,'teacher','','#333',?)",
                       [(f"qp_t{i}", f"Yük müəllimi {i}", dep) for i in range(1200)])
        teachers = [r[0] for r in db.execute("SELECT id FROM users WHERE username LIKE 'qp_t%' ORDER BY id")]
        db.executemany("INSERT INTO courses(code,name,teacher_id,credits,color,department_id,term_id,active,created_at,updated_at) "
                       "VALUES(?,?,?,5,'#777',?,?,1,?,?)", [(f"QP-{k}", f"Yük fənni {k}", teachers[k % 300], dep, term, t, t) for k in range(300)])
        courses = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QP-%' ORDER BY id")]
        db.executemany("INSERT INTO teaching_units(course_id,kind,teacher_id,active,created_at,updated_at,hours,students) "
                       "VALUES(?,'seminar',?,1,?,?,15,20)", [(courses[i % 300], teachers[i % 1200], t, t) for i in range(n)])
        units = [r[0] for r in db.execute("SELECT u.id FROM teaching_units u JOIN courses co ON co.id=u.course_id WHERE co.code LIKE 'QP-%' ORDER BY u.id")]
        db.executemany("INSERT INTO teaching_unit_groups(unit_id,group_id) VALUES(?,?)", [(u, groups[i % 150]) for i, u in enumerate(units)])
        rooms = [r[0] for r in db.execute("SELECT id FROM rooms WHERE active=1 ORDER BY id")]
        vid = db.execute("INSERT INTO tt_versions(term_id,status,rev,checked_rev,violations,score,scope,unplaced,created_by,created_at) "
                         "VALUES(?,'draft',0,0,0,'{}','{\"all\":true}',?,1,?)", (term, n // 2, t)).lastrowid
        db.executemany("INSERT INTO tt_placements(version_id,meeting_key,unit_id,part,weekday,period,duration,weeks,room_id,locked,origin) "
                       "VALUES(?,?,?,0,?,?,1,?,?,0,'solver')",
                       [(vid, f"{u}:0", u, 1 + (i // 150) % 6, 1 + (i // 900) % 4, ("odd", "even")[(i // 150) % 2], rooms[i % len(rooms)] if i else None)
                        for i, u in enumerate(units)])
        db.executemany("INSERT INTO tt_unplaced(version_id,meeting_key,unit_id,reasons) VALUES(?,?,?,'[]')", [(vid, f"{u}:1", u) for u in units[: n // 2]])
        db.executemany("INSERT INTO tt_unit_needs(unit_id,duration,mode) VALUES(?,1,?)", [(u, "online" if not i else "in_person")
                                                                                         for i, u in enumerate(units[: n // 2])])
        db.executemany("INSERT INTO tt_availability(term_id,subject_type,subject_id,weekday,period,weeks,level,updated_by,updated_at) "
                       "VALUES(?,'teacher',?,?,?,'all','undesired',1,?)", [(term, x, d, p, t) for x in teachers for d in (5, 6) for p in (5, 6)])
        db.executemany("INSERT INTO tt_availability_status(term_id,teacher_id,confirmed_at) VALUES(?,?,?)", [(term, x, t) for x in teachers])
        db.executemany("INSERT INTO tt_group_terms(term_id,group_id,shift) VALUES(?,?,'morning')", [(term, g) for g in groups])
        db.executemany("INSERT INTO tt_runs(term_id,kind,status,seed,iter_budget,time_budget_s,requested_by,requested_at) "
                       "VALUES(?,'precheck','done',0,0,0,1,?)", [(term, t)] * 1200)
        db.commit()
        p = db.execute("SELECT id, weekday, period, room_id FROM tt_placements WHERE version_id=? ORDER BY id LIMIT 1", (vid,)).fetchone()
        return {"term": term, "version": vid, "group": groups[0], "teacher": teachers[0], "room": rooms[0],
                "placement": {"id": p[0], "weekday": p[1], "period": p[2], "room_id": p[3]}}
    finally:
        db.close()


def bulk_syllabus(data: Path, n: int = 1200) -> None:
    """Syllabus versions above --min-rows: every course bulk_timetable made has a published, a returned and an approved
    version (the academic office's queue, more than a page), and ``n`` courses of an earlier term a published one each,
    so the courses table is large too. Ids and codes only, no real name."""
    db = sqlite3.connect(data / "campus.db")
    try:
        t = "2026-09-01T09:00:00"
        old = db.execute("INSERT INTO academic_terms(code,name,teaching_start,teaching_end,exam_start,exam_end,active,created_at,updated_at) "
                         "VALUES('QP-OLD','Yük semestri','2020-09-15','2020-12-28','2021-01-05','2021-01-30',0,?,?)", (t, t)).lastrowid
        db.executemany("INSERT INTO courses(code,name,credits,color,term_id,active,created_at,updated_at) VALUES(?,?,5,'#777',?,1,?,?)",
                       [(f"QS-{k}", f"Köhnə fənn {k}", old, t, t) for k in range(n)])
        qp = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QP-%' ORDER BY id")]
        qs = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QS-%' ORDER BY id")]
        body = json.dumps({"workload": {"lecture": 30}, "outcomes": [], "plan": [], "assessment": []})
        db.executemany("INSERT INTO syllabus_versions(course_id,version,status,data,created_at,tags) VALUES(?,?,?,?,?,'{}')",
                       [(cid, k + 1, status, body, t) for cid in qp for k, status in enumerate(("published", "returned", "approved"))]
                       + [(cid, 1, "published", body, t) for cid in qs])
        db.commit()
    finally:
        db.close()


def bulk_screens(data: Path, tt: dict) -> dict:
    """What the screens of 2026-11-23/24 read at university scale: NICE imported as manage.py does; a programme over
    bulk_timetable's 150 groups (its 300 courses), whose published versions have 6 outcomes of 5 NICE statements each; a
    submitted version of each of those courses, for the department head, who gets a grant on their department; and 60 of
    bulk_syllabus's earlier-term courses headed by the demo teacher, 5 of them offerings of the teacher's own course."""
    from zeka.legacy import store
    from zeka.modules.syllabus import frameworks
    c = store.connect()
    try:
        frameworks.import_file(c, (ROOT / "content" / "frameworks" / "nice-components-2.2.0.json").read_bytes())
        c.commit()
    finally:
        c.close()
    db = sqlite3.connect(data / "campus.db")
    try:
        t = "2026-09-01T09:00:00"
        dep = db.execute("SELECT id FROM departments WHERE code='QPT'").fetchone()[0]
        sid = db.execute("INSERT INTO specialties(faculty_id,department_id,code,name,active,created_at,updated_at) "
                         "VALUES(1,?,'QP-050000','Yük ixtisası',1,?,?)", (dep, t, t)).lastrowid
        db.execute("UPDATE study_groups SET specialty_id=? WHERE name LIKE 'QP-%'", (sid,))
        fid = db.execute("SELECT id FROM frameworks WHERE key='nice'").fetchone()[0]
        items = [r[0] for r in db.execute("SELECT id FROM framework_items WHERE framework_id=? AND kind IN ('task','knowledge','skill') "
                                          "ORDER BY id", (fid,))]
        role = db.execute("SELECT code FROM framework_items WHERE framework_id=? AND kind='work_role' ORDER BY code LIMIT 1", (fid,)).fetchone()[0]
        qp = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QP-%' ORDER BY id")]
        # a published version is never changed (0251): the dataset lifts the guards to give these their text, then restores them
        guards = db.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='syllabus_versions'").fetchall()
        for name, _ in guards:
            db.execute(f'DROP TRIGGER "{name}"')
        for k, cid in enumerate(qp):
            outs = [{"id": f"N{n}", "text": f"Yük nəticəsi {n}"} for n in range(1, 7)]
            tags = {o["id"]: [items[(k * 30 + n * 5 + j) % len(items)] for j in range(5)] for n, o in enumerate(outs)}
            body = json.dumps({"workload": {"lecture": 30}, "outcomes": outs, "plan": [], "assessment": []})
            db.execute("UPDATE syllabus_versions SET data=?, tags=? WHERE course_id=? AND status='published'", (body, json.dumps(tags), cid))
            db.execute("INSERT INTO syllabus_versions(course_id,version,status,data,created_at,tags) VALUES(?,4,'submitted',?,?,?)",
                       (cid, body, t, json.dumps(tags)))
        for _, sql in guards:
            db.execute(sql)
        db.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) "
                   "SELECT id,'dept_head','department',?,? FROM users WHERE username='kafedra'", (dep, t))
        db.execute("INSERT INTO role_grants(user_id,role,scope_type,scope_id,granted_at) "     # S17: a faculty's academic office
                   "SELECT u.id,'academic_office','faculty',d.faculty_id,? FROM users u, departments d WHERE u.username='kafedra' AND d.id=?",
                   (t, dep))
        teacher, code = db.execute("SELECT u.id, co.code FROM users u JOIN courses co ON co.teacher_id=u.id WHERE u.username='rauf' "
                                   "ORDER BY co.id LIMIT 1").fetchone()
        cid = db.execute("SELECT id FROM courses WHERE code=? AND teacher_id=? ORDER BY id LIMIT 1", (code, teacher)).fetchone()[0]
        qs = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QS-%' ORDER BY id LIMIT 60")]
        db.executemany("UPDATE courses SET teacher_id=? WHERE id=?", [(teacher, x) for x in qs])
        db.executemany("UPDATE courses SET code=? WHERE id=?", [(code, x) for x in qs[:5]])
        # the syllabus program's batch 2: review notes over the programme's courses (4 each) and the teacher's course, and
        # every published version's verification code (0251 gives one to a version published before it)
        db.executemany("INSERT INTO syllabus_notes(course_id,version_id,section,author_id,author_role,text,created_at,resolved_at) "
                       "SELECT v.course_id, v.id, 'plan', 1, 'office', 'Yük şərhi', ?, CASE WHEN v.version % 2 THEN NULL ELSE ? END "
                       "FROM syllabus_versions v WHERE v.course_id=?", [(t, t, x) for x in qp + [cid] for _ in range(2)])
        db.execute("UPDATE syllabus_versions SET verify_code=upper(hex(randomblob(6))) WHERE status='published' AND verify_code IS NULL")
        db.commit()
        code = db.execute("SELECT verify_code FROM syllabus_versions WHERE course_id=? AND status='published'", (qp[0],)).fetchone()[0]
        integrity = bulk_integrity(db)
    finally:
        db.close()
    from zeka.modules.syllabus import service as syllabus
    c = store.connect()
    try:
        syllabus.seal_published(c)                       # what store.init does for versions published before 0251
        c.commit()
    finally:
        c.close()
    return {**tt, "programme": sid, "department": dep, "work_role": role, "course": cid, "verify": code, "qp_course": qp[0],
            "integrity": integrity}


def bulk_integrity(db) -> dict:
    """Task 49: the integrity screens' tables above --min-rows: 3 000 audit rows of one action and object, from one address
    and request, and 2 000 alerts, half acknowledged (the grade ledger is large already: the university's baseline)."""
    t = "2026-09-01T09:00:00"
    actor = db.execute("SELECT id FROM users WHERE username='tedris'").fetchone()[0]
    request = "ab" * 16
    db.executemany("INSERT INTO audit(ts,user_id,action,entity,detail,ip,session,role,request_id) VALUES(?,?,'probe','probe','x','10.0.0.7','s',"
                   "'academic_office',?)", [(t, actor, request)] * 3000)
    db.executemany("INSERT INTO integrity_alerts(rule,severity,actor_id,course_id,detail,hour,count,first_at,last_at,ack_by,ack_at,ack_note) "
                   "VALUES(?,?,?,NULL,'x',?,1,?,?,?,?,?)",
                   [("bulk" if k % 2 else "staff_account", "high" if k % 2 else "info", actor, f"2026-09-{1 + k // 24:02d}T{k % 24:02d}", t, t,
                     actor if k % 2 else None, t if k % 2 else None, "yoxlanıldı" if k % 2 else None) for k in range(2000)])
    # the demo term's statements: a course x group x attempt row each, a third of them open, submitted and closed (SA-32)
    term = db.execute("SELECT term_id FROM courses WHERE id=1").fetchone()[0]
    pairs = [(co, g) for (co,) in db.execute("SELECT id FROM courses WHERE term_id=? ORDER BY id", (term,)).fetchall()
             for (g,) in db.execute("SELECT id FROM study_groups ORDER BY id LIMIT 300").fetchall()]
    sheets = [(co, g, a) for co, g in pairs for a in (1, 2, 3)][:1500]
    db.executemany("INSERT OR IGNORE INTO grade_statements(course_id,group_id,attempt_no,term_id,status,created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                   [(co, g, a, term, ("open", "submitted", "closed")[k % 3], actor, t) for k, (co, g, a) in enumerate(sheets)])
    db.commit()
    student = db.execute("SELECT user_id FROM grade_events WHERE user_id IS NOT NULL ORDER BY seq LIMIT 1").fetchone()[0]
    day = db.execute("SELECT substr(at, 1, 10) FROM grade_events ORDER BY seq DESC LIMIT 1").fetchone()[0]
    return {"actor": actor, "request": request, "student": student, "day": day}


def _planner(student: str):
    """Task 54 (S-01): every route of the student's planner, as the student of ``bulk_planner``'s blocks and warnings: the
    weeks, today, the deadlines (all, one course's, the open ones), the warnings; a suggestion accepted, moved to its own
    time and deleted, an item turned off and on, the preferences (the feed's extras on), the assistant's questions, the
    badge and the calendar feed."""
    _, raw = yield "planner", "GET", "/api/planner/week", student, None
    for path in ("week?offset=1", "week?offset=-1", "today", "deadlines", "deadlines?course=1", "deadlines?open=1", "warnings", "prefs"):
        yield "planner", "GET", f"/api/planner/{path}", student, None
    yield "planner", "GET", "/api/badges", student, None
    offered = [x for d in json.loads(raw)["days"] for x in d["items"] if x["type"] == "suggestion"]
    if not offered:
        raise SystemExit("planner: the week offers no study block to accept")
    slot = {k: offered[-1][k] for k in ("kind", "ref", "day", "start")}
    _, raw = yield "planner", "POST", "/api/planner/blocks", student, slot
    bid = json.loads(raw)["id"]
    yield "planner", "PUT", f"/api/planner/blocks/{bid}", student, {"day": slot["day"], "start": slot["start"]}
    yield "planner", "DELETE", f"/api/planner/blocks/{bid}", student, None
    item = {"kind": slot["kind"], "ref": slot["ref"]}
    yield "planner", "PUT", "/api/planner/skips", student, item
    yield "planner", "DELETE", "/api/planner/skips", student, item
    yield "planner", "PUT", "/api/planner/prefs", student, {"feed_extra": True, "digest": True}
    for question in ("Bu gün nə etməliyəm?", "Bu həftə nə var?", "Son vaxtlarım hansılardır?", "Xəbərdarlıqlarım var?"):
        yield "planner", "POST", "/api/planner/ask", student, {"question": question}
    _, raw = yield "planner", "POST", "/api/me/calendar", student, {}
    yield "planner", "GET", "/ical/" + json.loads(raw)["url"].rsplit("/ical/", 1)[1], "", None


def _planner_jobs(c, seen: list[str]) -> dict:
    """The planner's jobs over ``bulk_planner``'s tables, in this process: each one's seconds, answer and
    the longest hold of the write lock (from a transaction's BEGIN to its COMMIT)."""
    from zeka.core import jobs
    from zeka.modules.planner import service, warnings
    held, began = [0.0], [0.0]

    def trace(sql: str):
        seen.append(sql)
        if sql.startswith("BEGIN"):
            began[0] = time.perf_counter()
        elif sql.startswith("COMMIT") and began[0]:
            held[0], began[0] = max(held[0], time.perf_counter() - began[0]), 0.0

    c.set_trace_callback(trace)
    exam_open, clock_now = warnings.exam.open_count, warnings.now
    warnings.exam.open_count = lambda c: 0             # the exam scenario's open exam: 20 courses a run, no sweep, no digest
    out: dict[str, dict] = {}
    try:
        for name, job in (("planner.warnings", warnings.run), ("planner.warnings again", warnings.run), ("planner.sweep", warnings.sweep),
                          ("planner.digest", warnings.digest), ("retention.purge", service.purge)):
            if name == "planner.digest":
                warnings.now = lambda: clock_now().replace(hour=warnings.DIGEST_FROM + 1)
            held[0], t = 0.0, time.perf_counter()
            try:
                answer = job(c)
            except jobs.Wait as e:                     # the sweep gave the runner back after its 20 seconds
                answer = str(e)
            c.commit()
            out[name] = {"seconds": round(time.perf_counter() - t, 2), "lock_ms": round(held[0] * 1000, 1), "answer": answer}
    finally:
        warnings.exam.open_count, warnings.now = exam_open, clock_now
    return out


def bulk_classwork(data: Path, n: int = 1500) -> dict:
    """Task 50 at university scale: three published assignments of the demo teacher's first course (every one of its
    students has handed in, graded, returned or not), the rest of ``n`` assignments, posts, extensions and comments
    spread over the load courses, so every classwork table is large."""
    db = sqlite3.connect(data / "campus.db")
    try:
        t = "2026-11-18T09:00:00"
        teacher = db.execute("SELECT id FROM users WHERE username='rauf'").fetchone()[0]
        # the second load session's student: the first one sits the exam scenario, which closes their other sessions
        me = db.execute("SELECT id FROM users WHERE role='student' ORDER BY id LIMIT 1 OFFSET 1").fetchone()[0]
        cid = db.execute("SELECT co.id FROM courses co JOIN enrollments e ON e.course_id=co.id WHERE co.teacher_id=? AND e.user_id=? "
                         "ORDER BY co.id LIMIT 1", (teacher, me)).fetchone()[0]
        others = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'LT-%' ORDER BY id")]
        group = db.execute("SELECT group_id FROM users WHERE id=?", (me,)).fetchone()[0]
        people = [r[0] for r in db.execute("SELECT user_id FROM enrollments WHERE course_id=? ORDER BY user_id", (cid,))]
        own = []
        for k, (due, comp) in enumerate((("2026-11-15T23:59", "Sərbəst iş 1"), ("2026-11-21T23:59", "Sərbəst iş 2"), ("2026-12-01T23:59", "Sərbəst iş 2"))):
            own.append(db.execute("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,"
                                  "updated_at,published_at) VALUES(?,?,'Yük',?,3,?,'mark',?,?,?,?)",
                                  (cid, f"Yük tapşırığı {k}", due, comp, teacher, t, t, t)).lastrowid)
        db.execute("INSERT INTO assignment_targets(assignment_id,group_id) VALUES(?,?)", (own[2], group))
        for k, aid in enumerate(own):
            for i, uid in enumerate(people):
                if (i + k) % 4 == 0:
                    continue                                       # missing
                graded, back = (i + k) % 4 >= 2, (i + k) % 4 == 3
                sid = db.execute("INSERT INTO submissions(assignment_id,student_id,submitted_at,late,version_no,score,graded_by,graded_at,"
                                 "returned_at,returned_by) VALUES(?,?,?,?,1,?,?,?,?,?)",
                                 (aid, uid, t, i % 7 == 0, 2 if graded else None, teacher if graded else None, t if graded else None,
                                  t if back else None, teacher if back else None)).lastrowid
                db.execute("INSERT INTO submission_versions(submission_id,version_no,text,submitted_at,late) VALUES(?,1,'cavab',?,0)", (sid, t))
        rest = [db.execute("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,"
                           "published_at) VALUES(?,?,'Yük','2026-12-10T23:59',3,'Sərbəst iş 2','mark',?,?,?,?)",
                           (others[i % len(others)], f"Yük {i}", teacher, t, t, t)).lastrowid for i in range(n)]
        db.executemany("INSERT INTO assignment_targets(assignment_id,group_id) VALUES(?,?)", [(a, group) for a in rest])
        db.executemany("INSERT INTO assignment_extensions(assignment_id,student_id,due_at,granted_by,granted_at) VALUES(?,?,?,?,?)",
                       [(rest[i], people[i % len(people)], "2026-12-20T23:59", teacher, t) for i in range(n)])
        db.executemany("INSERT INTO work_comments(assignment_id,student_id,author_id,body,created_at) VALUES(?,?,?,'Sual',?)",
                       [(rest[i], people[i % len(people)], people[i % len(people)], t) for i in range(n)])
        posts = [db.execute("INSERT INTO class_posts(course_id,author_id,body,created_at) VALUES(?,?,'Elan',?)",
                            (cid if i % 10 == 0 else others[i % len(others)], teacher, t)).lastrowid for i in range(n)]
        db.executemany("INSERT INTO class_post_targets(post_id,group_id) VALUES(?,?)", [(p, group) for p in posts[::2]])
        # batch E and the jobs (SA-61): the similarity job's terms (a few still queued) and hints, push subscriptions and their
        # sent rows, reminder tiers, scheduled drafts; a rubric on the assignment the status page opens
        subs = [r[0] for r in db.execute("SELECT s.id FROM submissions s WHERE s.assignment_id IN (?,?,?) ORDER BY s.id", tuple(own))]
        db.execute("INSERT INTO submission_texts(version_id,submission_id,assignment_id,student_id,state,chars,terms,files,queued_at,done_at) "
                   "SELECT v.id, s.id, s.assignment_id, s.student_id, 'done', 300, '[1,2,3]', '[]', v.submitted_at, v.submitted_at "
                   "FROM submissions s JOIN submission_versions v ON v.submission_id = s.id WHERE s.assignment_id IN (?,?,?)", tuple(own))
        db.execute("UPDATE submission_texts SET state='queued', terms=NULL WHERE submission_id IN (SELECT id FROM submissions "
                   "WHERE assignment_id=? ORDER BY id LIMIT 20)", (own[1],))
        db.executemany("INSERT OR IGNORE INTO submission_flags(assignment_id,submission_id,other_submission_id,kind,score,created_at) "
                       "VALUES(?,?,?,'text',0.9,?)", [(own[0], subs[i], subs[i + 1], t) for i in range(0, min(len(subs) - 1, 4000), 2)])
        db.execute("UPDATE assignments SET rubric=? WHERE id=?",
                   (json.dumps({"criteria": [{"title": "Həll", "levels": [{"title": "Tam", "points": 3}, {"title": "Yox", "points": 0}]}]}), own[1]))
        users = [r[0] for r in db.execute("SELECT id FROM users WHERE role='student' ORDER BY id LIMIT ?", (n,))]
        db.executemany("INSERT INTO push_subscriptions(user_id,endpoint,host,p256dh,auth,agent,created_at) VALUES(?,?,?,'k','a','',?)",
                       [(u, f"https://fcm.googleapis.com/fcm/send/qp-{u}", "fcm.googleapis.com", t) for u in users])
        db.execute("INSERT INTO push_outbox(subscription_id,user_id,kind,status,next_at,expires_at,created_at,sent_at) "
                   "SELECT id, user_id, 'assignment', 'sent', ?, ?, ?, ? FROM push_subscriptions", (t, t, t, t))
        db.executemany("INSERT OR IGNORE INTO classwork_reminders(assignment_id,student_id,tier,due_at,sent_at) VALUES(?,?,?,?,?)",
                       [(rest[i], people[i % len(people)], "24h", "2026-12-10T23:59", t) for i in range(n)])
        db.executemany("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,"
                       "publish_at) VALUES(?,?,'Planlı','2027-01-20T23:59',3,'Sərbəst iş 2','mark',?,?,?,'2027-01-10T09:00')",
                       [(others[i % len(others)], f"Planlı {i}", teacher, t, t) for i in range(20)])
        db.commit()
        mine = [p for i, p in enumerate(posts) if i % 10 == 0]
        return {"course": cid, "assignment": own[1], "group": group, "post": mine[len(mine) // 2], "submission": subs[0]}
    finally:
        db.close()

def bulk_messaging(data: Path, cw: dict, n: int = 200_000) -> dict:
    """Task 52 (SC-01) at university scale: ``n`` messages (about 160 000 in 20 000 direct conversations of the load
    students and teachers, the rest in a class conversation per load course), three search terms each, read marks,
    files, reports in every state, restrictions, waiting notices and digests; the scenario's student with 40 direct
    conversations (a second page) and 300 messages with the demo teacher, a class conversation of 500; office hours,
    bookings and closed days of every load teacher. Every messaging table is large."""
    import random
    rng = random.Random(52)
    db = sqlite3.connect(data / "campus.db")
    try:
        teacher = db.execute("SELECT id FROM users WHERE username='rauf'").fetchone()[0]
        me = db.execute("SELECT id FROM users WHERE role='student' ORDER BY id LIMIT 1 OFFSET 1").fetchone()[0]
        students = [r[0] for r in db.execute("SELECT id FROM users WHERE username LIKE 'lt_s%' ORDER BY id")]
        teachers = [r[0] for r in db.execute("SELECT id FROM users WHERE username LIKE 'lt_t%' ORDER BY id")]
        words = ("salam", "sual", "laboratoriya", "imtahan", "tapşırıq", "qrafik", "hesabat", "mühazirə", "kollokvium", "dərslik")
        day = lambda k: f"2026-{10 + k % 2:02d}-{1 + k % 28:02d}T{8 + k % 10:02d}:{k % 60:02d}:00"        # noqa: E731
        msgs: list[tuple] = []
        terms: list[tuple] = []
        next_id = (db.execute("SELECT MAX(id) FROM conversation_messages").fetchone()[0] or 0) + 1

        def say(cid: int, author: int, k: int, at: str | None = None) -> int:
            nonlocal next_id
            mid, next_id = next_id, next_id + 1
            w = (words[k % len(words)], words[(k * 7 + 3) % len(words)], f"söz{k % 500}")
            msgs.append((mid, cid, author, " ".join(w) + f" {k}", at or day(k)))
            terms.extend((cid, t, mid) for t in dict.fromkeys(w))
            return mid

        def direct(a: int, b: int, by: int, at: str) -> int:
            lo, hi = sorted((a, b))
            return int(db.execute("INSERT INTO conversations(kind,a_user_id,b_user_id,opened_by,created_at,last_at) VALUES('direct',?,?,?,?,?)",
                                  (lo, hi, by, at, at)).lastrowid or 0)

        pairs: list[tuple[int, int, int]] = []                       # (conversation, student, teacher)
        for i in range(20_000):
            s_, t_ = students[i % len(students)], teachers[(i + i // len(students)) % len(teachers)]
            pairs.append((direct(s_, t_, s_, day(i)), s_, t_))
        for i in range(40):                                          # the scenario's student: a second page of the list
            pairs.append((direct(me, teachers[i], me, day(i)), me, teachers[i]))
        for i in range(40):                                          # and the demo teacher's own
            pairs.append((direct(students[i], teacher, students[i], day(i)), students[i], teacher))
        mine = direct(me, teacher, me, "2026-11-01T09:00:00")
        per = (n - 40_000 - 800) // len(pairs)
        for k, (cid, s_, t_) in enumerate(pairs):
            for j in range(per):
                say(cid, s_ if j % 2 == 0 else t_, k * per + j)
        for j in range(300):
            say(mine, me if j % 2 == 0 else teacher, j, f"2026-11-{1 + j // 20:02d}T{8 + j % 10:02d}:{j % 60:02d}:00")
        pairs.append((mine, me, teacher))
        # the class conversations: the demo teacher's class (the demo's own one when it is seeded) and one per load course
        cid0, group = cw["course"], cw["group"]
        row = db.execute("SELECT conversation_id FROM conversation_targets WHERE course_id=? AND group_id=? AND IFNULL(subgroup, 0)=0",
                         (cid0, group)).fetchone()
        chat = row[0] if row else int(db.execute("INSERT INTO conversations(kind,course_id,opened_by,created_at,last_at) VALUES('channel',?,?,?,?)",
                                             (cid0, teacher, "2026-11-01T09:00:00", "2026-11-01T09:00:00")).lastrowid or 0)
        if not row:
            db.execute("INSERT INTO conversation_targets(conversation_id,course_id,group_id,subgroup) VALUES(?,?,?,NULL)", (chat, cid0, group))
        classmates = [r[0] for r in db.execute("SELECT e.user_id FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=? "
                                               "AND u.group_id=? AND u.role='student'", (cid0, group))]
        for j in range(500):
            say(chat, teacher if j % 5 == 0 else classmates[j % len(classmates)], j, f"2026-11-{1 + j // 30:02d}T{8 + j % 10:02d}:{j % 60:02d}:00")
        load = db.execute("SELECT co.id, co.teacher_id, (SELECT u.group_id FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=co.id "
                          "AND u.username LIKE 'lt_s%' ORDER BY e.user_id LIMIT 1) FROM courses co WHERE co.code LIKE 'LT-%' ORDER BY co.id").fetchall()
        chats = []
        for k, (course, tid, g) in enumerate(load):
            if not g or db.execute("SELECT 1 FROM conversation_targets WHERE course_id=? AND group_id=?", (course, g)).fetchone():
                continue
            ch = int(db.execute("INSERT INTO conversations(kind,course_id,opened_by,created_at,last_at) VALUES('channel',?,?,?,?)",
                                (course, tid, day(k), day(k))).lastrowid or 0)
            db.execute("INSERT INTO conversation_targets(conversation_id,course_id,group_id,subgroup) VALUES(?,?,?,NULL)", (ch, course, g))
            roster = [r[0] for r in db.execute("SELECT user_id FROM enrollments WHERE course_id=? ORDER BY user_id LIMIT 30", (course,))]
            chats.append((ch, tid, roster))
        rest = max(1, (n - len(msgs)) // max(1, len(chats)))
        for k, (ch, tid, roster) in enumerate(chats):
            for j in range(rest):
                say(ch, tid if j % 4 == 0 else roster[j % len(roster)], k * rest + j)
        while len(msgs) < n:                                         # the remainder, so that ``n`` stay after the purge
            say(chats[0][0], chats[0][1], len(msgs))
        for k in range(1500):                                        # the retention period's old messages
            say(pairs[k][0], pairs[k][1], k, f"2026-01-{1 + k % 28:02d}T10:00:00")
        db.executemany("INSERT INTO conversation_messages(id,conversation_id,author_id,text,created_at) VALUES(?,?,?,?,?)", msgs)
        db.executemany("INSERT OR IGNORE INTO message_terms(conversation_id,term,message_id) VALUES(?,?,?)", terms)
        db.execute("UPDATE conversations SET last_id=(SELECT MAX(id) FROM conversation_messages m WHERE m.conversation_id=conversations.id), "
                   "last_at=(SELECT MAX(created_at) FROM conversation_messages m WHERE m.conversation_id=conversations.id) "
                   "WHERE EXISTS (SELECT 1 FROM conversation_messages m WHERE m.conversation_id=conversations.id)")
        last = dict(db.execute("SELECT id, last_id FROM conversations"))
        members = []
        for cid, s_, t_ in pairs:
            top = last.get(cid) or 0
            members += [(cid, s_, top, 0, day(cid)), (cid, t_, max(0, top - 2), 1 + cid % 3, day(cid))]
        db.executemany("INSERT OR IGNORE INTO conversation_members(conversation_id,user_id,last_read_id,unread,last_at) VALUES(?,?,?,?,?)", members)
        db.executemany("INSERT OR IGNORE INTO channel_reads(conversation_id,user_id,last_read_id,notified_id,muted) VALUES(?,?,?,?,?)",
                       [(ch, u, max(0, last.get(ch, 0) - k % 7), last.get(ch, 0), int(k % 11 == 0)) for ch, _, roster in chats
                        for k, u in enumerate(roster)])
        db.execute("INSERT OR IGNORE INTO channel_reads(conversation_id,user_id,last_read_id) VALUES(?,?,?)", (chat, teacher, last[chat] - 3))
        # files: a message's attachments, and uploads never sent (the clean-up's job)
        mids = [m[0] for m in msgs[::60]]
        fids = [db.execute("INSERT INTO files(owner_id,filename,mime,size,sha256,path,created_at,purpose) VALUES(?,?,?,?,?,?,?,'message')",
                           (msgs[i * 60][2], f"qeyd{i}.pdf", "application/pdf", 2000, f"{i:064x}", f"qp-{i}.bin", "2026-11-01T09:00:00")).lastrowid
                for i in range(len(mids))]
        db.executemany("INSERT INTO message_files(message_id,file_id,position) VALUES(?,?,0)", list(zip(mids, fids, strict=True)))
        db.executemany("INSERT INTO files(owner_id,filename,mime,size,sha256,path,created_at,purpose) VALUES(?,?,?,?,?,?,?,'message')",
                       [(students[i], f"yarım{i}.pdf", "application/pdf", 100, f"{i:064x}", f"qp-orphan-{i}.bin", "2026-11-01T09:00:00")
                        for i in range(200)])
        # reports in every state, restrictions, the notices the job works, the digests
        rep, channels = [], {chat, *(ch for ch, _, _ in chats)}
        for i in range(3000):
            m = msgs[i * 50]
            status = "open" if i % 30 == 0 else "reviewing" if i % 30 == 1 else "closed"
            closed = status == "closed"
            rep.append((m[0], m[1], "channel" if m[1] in channels else "direct", students[(i + 1) % len(students)], m[2], "spam",
                        json.dumps([{"id": m[0], "text": m[3]}]) if i % 3 else None, json.dumps([m[2], students[(i + 1) % len(students)]]),
                        "[1]", 1, status, teacher if status != "open" else None, "2026-11-10T10:00:00" if status != "open" else None,
                        "yoxlama üçün" if status != "open" else None, "unfounded" if closed else None, teacher if closed else None,
                        "2026-11-11T10:00:00" if closed else None, f"2026-11-0{1 + i % 9}T10:00:00"))
        db.executemany("INSERT INTO message_reports(message_id,conversation_id,kind,reporter_id,author_id,reason,snapshot,parties,faculties,"
                       "author_student,status,opened_by,opened_at,open_reason,outcome,decided_by,decided_at,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rep)
        db.executemany("INSERT INTO messaging_restrictions(user_id,until,set_by,created_at) VALUES(?,?,?,?)",
                       [(students[i], f"2026-{9 + i % 6:02d}-15T10:00:00", teacher, "2026-09-01T10:00:00") for i in range(2000)])
        db.executemany("INSERT INTO channel_notices(conversation_id,message_id,author_id,teacher,created_at) VALUES(?,?,?,0,?)",
                       [(ch, last[ch], roster[0], "2026-11-18T09:00:00") for ch, _, roster in chats[:80] for _ in range(25)])
        db.executemany("INSERT OR IGNORE INTO messaging_digests(user_id,day,upto) VALUES(?,?,?)",
                       [(u, "2026-11-01", 0) for u in students[:2000]])
        # office hours: the demo teacher every weekday, each load teacher six ranges, bookings and closed days
        hours = [db.execute("INSERT INTO office_hours(teacher_id,weekday,start,end,slot_min,place,capacity,created_at) "
                            "VALUES(?,?,'09:00','10:00',20,'EK-305',2,'2026-09-01T09:00:00')", (teacher, wd)).lastrowid for wd in range(1, 7)]
        for t_ in teachers:
            for wd in range(1, 7):
                hours.append(db.execute("INSERT INTO office_hours(teacher_id,weekday,start,end,slot_min,place,capacity,created_at) "
                                        "VALUES(?,?,'14:00','16:00',20,'EK-1',2,'2026-09-01T09:00:00')", (t_, wd)).lastrowid)
        hmap = dict(db.execute("SELECT id, teacher_id FROM office_hours"))
        book = []
        for i in range(20_000):
            h = hours[6 + i % (len(hours) - 6)]
            d = f"2026-{10 + i % 3:02d}-{1 + i % 28:02d}"
            book.append((h, hmap[h], students[i % len(students)], d, f"{14 + i % 2:02d}:{(i // 2 % 3) * 20:02d}", "booked" if i % 4 else "cancelled",
                         "2026-09-15T09:00:00"))
        db.executemany("INSERT OR IGNORE INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,status,created_at) "
                       "VALUES(?,?,?,?,?,'00:00',?,?)", book)
        db.executemany("INSERT OR IGNORE INTO office_closures(teacher_id,day,reason,created_at) VALUES(?,?,'Konfrans','2026-09-01T09:00:00')",
                       [(teachers[i % len(teachers)], f"2026-{10 + i % 3:02d}-{1 + i // len(teachers) % 28:02d}") for i in range(1500)])
        db.commit()
        report = db.execute("SELECT id FROM message_reports WHERE status='open' ORDER BY id LIMIT 1").fetchone()[0]
        word = rng.choice(words)
        return {"teacher": teacher, "direct": mine, "chat": chat, "report": report, "word": word,
                "before": msgs[[m[1] for m in msgs].index(mine) + 50][0], "student_msg": next(m[0] for m in reversed(msgs) if m[1] == chat and m[2] not in (teacher, me))}
    finally:
        db.close()


def bulk_tutor(data: Path, cw: dict, n: int = 30000) -> dict:
    """Task 51 (T-30, SA-T41): ``n`` tutor events over every load course, 4 000 of them the demo teacher's first course's
    (questions, no-source stems, ratings, practice answers, refusals, hints-only questions of its assignments), all in the
    last eight weeks, and a month of use counters: the insights page and the administrator's AI page read them."""
    from datetime import timedelta

    from zeka.core import clock
    db = sqlite3.connect(data / "campus.db")
    try:
        cid = cw["course"]
        others = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'LT-%' ORDER BY id")]
        people = [r[0] for r in db.execute("SELECT user_id FROM enrollments WHERE course_id=? ORDER BY user_id", (cid,))]
        q = db.execute("SELECT id FROM questions WHERE course_id=? ORDER BY id LIMIT 1", (cid,)).fetchone()
        today = clock.now().date()
        kinds = ("ask", "ask", "ask", "no_source", "rating", "practice", "assignment_hint", "blocked")
        rows_ = []
        for i in range(n):
            course = cid if i < 4000 else others[i % len(others)]
            kind = kinds[i % len(kinds)]
            day = (today - timedelta(days=1 + i % 55)).isoformat()
            ref = {"rating": f"m{i}", "practice": str(q[0]) if q else "1", "assignment_hint": str(cw["assignment"])}.get(kind)
            flag = {"rating": "1" if i % 5 else "-1", "practice": "wrong:B" if i % 3 else "correct", "blocked": "exam_open"}.get(kind)
            rows_.append((f"{day}T{9 + i % 12:02d}:{i % 60:02d}:00", course, people[i % len(people)], kind,
                          "Om qanunu" if kind == "ask" else None, '["tranz","gucle"]' if kind in ("ask", "no_source") else None, ref, flag))
        db.executemany("INSERT OR IGNORE INTO ai_events(at,course_id,user_id,kind,topic,terms,ref,flag) VALUES(?,?,?,?,?,?,?,?)", rows_)
        db.executemany("INSERT OR IGNORE INTO ai_usage(day,user_id,course_id,channel,provider,questions) VALUES(?,?,?,'tutor','',3)",
                       [((today - timedelta(days=i % 28)).isoformat(), people[i % len(people)], others[i % len(others)])
                        for i in range(n // 10)])
        db.commit()
        return {"course": cid}
    finally:
        db.close()


def bulk_planner(data: Path, courses: int = 200, blocks: int = 200_000, people: int = 10_000) -> dict:
    """Task 54 (S-01) at university scale: ``courses`` load courses (50 students each) put into the term in progress with 30
    lessons, two a week, their attendance and two published scores each; a ledger event of each after the planner's
    pointer, so the job's next run recomputes them all; ``blocks`` study blocks over the last 200 days and the next two
    weeks, 3 000 skips, three warnings a student (some waiting to be told, some old 'ok' rows), ``people`` preferences,
    200 of them asking for the digest; the scenario's student is on five of the courses. The tables' sizes (before the
    jobs, whose retention deletes the old rows)."""
    import random
    from datetime import timedelta

    from zeka.core import clock
    rng = random.Random(54)
    db = sqlite3.connect(data / "campus.db")
    try:
        now = clock.now().astimezone(clock.zone()).replace(tzinfo=None)
        today, t = now.date(), now.isoformat(timespec="seconds")
        term, start = db.execute("SELECT id, teaching_start FROM academic_terms WHERE active=1 AND teaching_start<=? "
                                 "ORDER BY teaching_start DESC, id DESC LIMIT 1", (today.isoformat(),)).fetchone()
        ids = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'LT-%' ORDER BY id LIMIT ?", (courses,))]
        db.executemany("UPDATE courses SET term_id=? WHERE id=?", [(term, cid) for cid in ids])
        me = db.execute("SELECT id FROM users WHERE role='student' ORDER BY id LIMIT 1 OFFSET 1").fetchone()[0]
        db.executemany("INSERT OR IGNORE INTO enrollments(user_id,course_id) VALUES(?,?)", [(me, cid) for cid in ids[:5]])
        first = type(today).fromisoformat(start)
        for i, cid in enumerate(ids):
            roster = [r[0] for r in db.execute("SELECT user_id FROM enrollments WHERE course_id=?", (cid,))]
            for k in range(30):
                day = first + timedelta(days=7 * (k // 2) + (i + 2 * (k % 2)) % 5)
                at = f"{9 + i % 7:02d}"
                lid = db.execute("INSERT INTO lessons(course_id,day,start,end,kind,academic_hours,status) VALUES(?,?,?,?,'Mühazirə',2,'scheduled')",
                                 (cid, day.isoformat(), f"{at}:00", f"{at}:50")).lastrowid
                if day < today:
                    db.executemany("INSERT INTO attendance(lesson_id,user_id,status,marked_at) VALUES(?,?,?,?)",
                                   [(lid, s, "absent" if rng.random() < 0.04 + 0.02 * (s % 9) else "present", t) for s in roster])
            db.executemany("INSERT OR IGNORE INTO grades(user_id,course_id,component,score,max,updated_at) VALUES(?,?,?,?,?,?)",
                           [(s, cid, name, round(rng.uniform(0.3, 1) * top, 1), top, t) for s in roster
                            for name, top in (("Sərbəst iş 1", 5.0), ("Laboratoriya / məşğələ", 10.0))])
        head = db.execute("SELECT COALESCE(MAX(seq), 0) FROM grade_events").fetchone()[0]
        db.executemany("INSERT INTO grade_events(seq,at,kind,course_id,kid,prev,mac) VALUES(?,?,'mark',?,'qp',?,?)",
                       [(head + 1 + i, t, cid, f"qp-prev-{i}", f"qp-mac-{i}") for i, cid in enumerate(ids)])
        db.execute("INSERT INTO settings(key,value) VALUES('planner_seq',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(head),))
        students = [r[0] for r in db.execute("SELECT id FROM users WHERE username LIKE 'lt_s%' ORDER BY id LIMIT ?", (people,))]
        each = -(-blocks // len(students))
        db.executemany("INSERT INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,'work',?,?,'18:00','19:00',?,?)",
                       [(s, str(1 + n), (today + timedelta(days=14 - 11 * n - i % 11)).isoformat(), t, t) for i, s in enumerate(students) for n in range(each)])
        old = (now - timedelta(days=400)).isoformat(timespec="seconds")
        db.executemany("INSERT INTO planner_skips(student_id,kind,ref,created_at) VALUES(?,'work',?,?)",
                       [(s, "1", old if i % 10 == 0 else t) for i, s in enumerate(students[:3000])])
        base = [r[0] for r in db.execute("SELECT id FROM courses WHERE term_id=? AND code NOT LIKE 'LT-%' AND code NOT LIKE 'QP-%' ORDER BY id LIMIT 2", (term,))]
        facts = (json.dumps({"planned_hours": 60, "missed_hours": 12, "unexcused_hours": 12, "excused_hours": 0, "allowed_hours": 15,
                             "limit_percent": 25, "per_lesson": 2, "left": 1}), '{"pass_mark":51}')
        month = (now - timedelta(days=40)).isoformat(timespec="seconds")
        db.executemany("INSERT OR IGNORE INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since,notified_level,notify_at) "
                       "VALUES(?,?,?,?,?,?,?,?,NULL,?)",
                       [(s, base[k // 2], ("attendance", "score")[k % 2], ("ok", "watch", "critical")[(i + k) % 3], facts[k % 2] if (i + k) % 3 else "{}", month, month, month,
                         t if i < 600 and k == 0 and (i + k) % 3 else None) for i, s in enumerate(students) for k in range(3)])
        db.executemany("INSERT OR IGNORE INTO planner_prefs(student_id,digest,digest_day,data,updated_at) VALUES(?,?,'','{\"mute\":[]}',?)",
                       [(s, int(i < 200), t) for i, s in enumerate(students)])
        db.executemany("INSERT OR IGNORE INTO planner_blocks(student_id,kind,ref,day,start,end,created_at,updated_at) VALUES(?,'work','1',?,?,?,?,?)",
                       [(me, (today + timedelta(days=d)).isoformat(), "20:00", "21:00", t, t) for d in range(-10, 5)])
        db.execute("INSERT OR IGNORE INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since) "
                   "VALUES(?,?,'attendance','watch',?,?,?,?)", (me, ids[0], facts[0], t, t, t))
        db.commit()
        return {x: db.execute(f'SELECT COUNT(*) FROM "{x}"').fetchone()[0]  # nosec B608 - constant names
                for x in ("planner_blocks", "planner_skips", "planner_warnings", "planner_prefs")}
    finally:
        db.close()


def _tutor(tutor: dict, student: str):         # student: a session id
    """Task 51: a student's question to the course's tutor and the chat's history (SA-T41: the question path and its
    limits, events and open assignments over 30 000 events), the course's tutor insights as its teacher (8 and 26
    weeks) and the administrator's AI page."""
    sid = student                                   # the second load session's student, enrolled in the course
    yield "tutor", "POST", "/api/consent", sid, {"ai": True}
    yield "tutor", "POST", f"/api/tutor/{tutor['course']}/ask", sid, {"message": "Om qanunu nədir?", "mode": "explain"}
    yield "tutor", "GET", f"/api/tutor/{tutor['course']}/history", sid, None
    back, _ = yield "tutor", "POST", "/api/auth/demo", "", {"role": "teacher"}
    teacher = _sid(back, "tutor: demo login")
    for path in (f"/api/courses/{tutor['course']}/tutor/insights", f"/api/courses/{tutor['course']}/tutor/insights?weeks=26", "/api/teacher/home"):
        yield "tutor", "GET", path, teacher, None
    back, _ = yield "tutor", "POST", "/api/auth/demo", "", {"role": "admin"}
    yield "tutor", "GET", "/api/admin/ai", _sid(back, "tutor: administrator"), None


def bulk_content(data: Path, cw: dict, n: int = 2000, versions: int = 10) -> dict:
    """Task 53 (C-41, SA-C44): ``n`` teaching documents of ``versions`` versions each: 60 of the demo teacher's first
    course (whole lab works citing its material, one figure), 5 of its earlier offerings (what a copy starts from), 200
    submitted ones of the review queue in the department head's department and the rest over the load courses, in every
    state; a published one's material, notes, figures and assignment links. The course gets the demo's syllabus text."""
    import hashlib

    from zeka.modules.content import domain
    t = "2026-10-01T09:00:00"
    db = sqlite3.connect(data / "campus.db")
    try:
        cid, png = cw["course"], b"\x89PNG\r\n\x1a\n" + bytes(64)
        teacher, code = db.execute("SELECT u.id, co.code FROM users u JOIN courses co ON co.teacher_id=u.id WHERE co.id=?", (cid,)).fetchone()
        head = db.execute("SELECT id FROM users WHERE username='kafedra'").fetchone()[0]
        old = [r[0] for r in db.execute("SELECT id FROM courses WHERE code=? AND id<>? AND teacher_id=? ORDER BY id LIMIT 5", (code, cid, teacher))]
        queue = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'QP-%' ORDER BY id LIMIT 200")]
        rest = [r[0] for r in db.execute("SELECT id FROM courses WHERE code LIKE 'LT-%' ORDER BY id")]
        syl = json.loads((ROOT / "content" / "teaching-docs.json").read_text(encoding="utf-8"))["syllabus"]["data"]
        svid = db.execute("INSERT INTO syllabus_versions(course_id,version,status,data,author_id,created_at,tags,verify_code) VALUES(?,"
                          "(SELECT COALESCE(MAX(version),0)+1 FROM syllabus_versions WHERE course_id=?),'published',?,?,?,'{}',"
                          "upper(hex(randomblob(6))))", (cid, cid, json.dumps(syl, ensure_ascii=False), teacher, t)).lastrowid
        (data / "uploads").mkdir(exist_ok=True)
        (data / "uploads" / "qp-figure.bin").write_bytes(png)
        chunk = db.execute("SELECT ch.id, m.title, ch.heading FROM chunks ch JOIN materials m ON m.id=ch.material_id WHERE m.course_id=? "
                           "AND m.doc_id IS NULL ORDER BY ch.id LIMIT 1", (cid,)).fetchone()

        def work(fid: int | None) -> dict:
            """A lab work that passes the gate; without a figure two short sections (the load courses' documents)."""
            full = domain.template("lab_work", [2], syl)
            if fid is None:
                full["sections"] = full["sections"][:2]
            for s in full["sections"]:
                s["blocks"].append({**domain.block(set(), "text", "teacher", text="Yük mətni"), "cite": {"chunk_id": chunk[0], "material": chunk[1],
                                                                                                         "section": chunk[2]}})
            if fid is not None:
                full["sections"][1]["blocks"].append(domain.block(set(), "figure", "teacher", file_id=fid, caption="Qurğu", alt="Qurğunun sxemi",
                                                                  rights="own", credit="", source="", licence="", permission=False))
            for b in domain.blocks_of(full).values():
                b["checked"] = b["origin"] in domain.MARKED
            return full

        places = [cid] * 60 + old + queue
        states = ("saved", "published", "submitted", "returned", "retracted")
        docs: list[dict] = []
        for i in range(n):
            own = i < 60 + len(old)
            course = places[i] if i < len(places) else rest[i % len(rest)]
            state = "submitted" if not own and i < len(places) else states[i % len(states)]
            fid = db.execute("INSERT INTO files(owner_id,filename,mime,size,sha256,path,created_at,purpose) VALUES(?,?,'image/png',72,?,?,?,'content')",
                             (teacher, f"şəkil{i}.png", f"{i:064x}", "qp-figure.bin", t)).lastrowid
            w = work(fid if own else None)
            text, title = domain.canonical(w), f"Laboratoriya işi № {i % 99 + 1}. Yük {i}"
            meta = {"title": title, "kind": "lab_work", "weeks": [2], "lab_no": i % 99 + 1, "authors": [teacher], "reviewers": [], "city": None,
                    "year": None, "syllabus_version_id": svid, "author_names": ["Yük müəllimi"]}
            did = db.execute("INSERT INTO content_docs(course_id,kind,title,weeks,lab_no,created_by,authors,syllabus_version_id,work,rev,work_by,"
                             "work_at,created_at) VALUES(?,'lab_work',?,'[2]',?,?,?,?,?,1,?,?,?)",
                             (course, title, i % 99 + 1, teacher, f"[{teacher}]", svid, text, teacher, t, t)).lastrowid
            dig = hashlib.sha256(domain.canonical({"data": w, "meta": meta}).encode()).hexdigest()
            db.executemany("INSERT INTO content_versions(doc_id,version,status,reason,data,meta,digest,author_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                           [(did, k + 1, state if k == versions - 1 else "saved", "submit" if k == versions - 1 and state != "saved" else "manual",
                             text, domain.canonical(meta), dig, teacher, t) for k in range(versions)])
            vid = db.execute("SELECT id FROM content_versions WHERE doc_id=? AND version=?", (did, versions)).fetchone()[0]
            db.execute("INSERT INTO content_figures(doc_id,file_id,added_by,added_at) VALUES(?,?,?,?)", (did, fid, teacher, t))
            if state != "saved":
                db.execute("INSERT INTO content_steps(version_id,action,user_id,at) VALUES(?,'submit',?,?)", (vid, teacher, t))
                db.execute("INSERT INTO content_notes(doc_id,version_id,section,text,author_id,created_at) VALUES(?,?,?,'Yük qeydi',?,?)",
                           (did, vid, w["sections"][0]["id"], head, t))
            if state == "published":
                md = domain.to_markdown(title, w)
                mid = db.execute("INSERT INTO materials(course_id,title,filename,text,chunk_count,term_count,uploaded_by,created_at,doc_id) "
                                 "VALUES(?,?,?,?,1,0,?,?,?)", (course, title, f"tədris-sənədi-{did}.md", md, teacher, t, did)).lastrowid
                db.execute("INSERT INTO chunks(material_id,course_id,seq,heading,text,anchor) VALUES(?,?,0,'1. İşin məqsədi',?,?)",
                           (mid, course, md[:1000], f"qp-{did}"))
                db.execute("UPDATE content_docs SET material_id=? WHERE id=?", (mid, did))
            docs.append({"id": did, "vid": vid, "state": state, "file": fid, "section": w["sections"][0]["id"], "course": course})
        first = {st: next(d for d in docs if d["state"] == st and d["course"] == cid) for st in states}
        work_ids = [r[0] for r in db.execute("SELECT id FROM assignments WHERE published_at IS NOT NULL ORDER BY id LIMIT 1200")]
        db.executemany("INSERT INTO content_links(doc_id,version_id,kind,ref_id,created_by,at) VALUES(?,?,?,?,?,?)",
                       [(first["published"]["id"], first["published"]["vid"], "assignment", cw["assignment"], teacher, t)]
                       + [(d["id"], d["vid"], "assignment", a, teacher, t) for d, a in zip(docs, work_ids, strict=False) if a != cw["assignment"]])
        db.commit()
        return {"course": cid, "assignment": cw["assignment"], "first": first, "copy": next(d["id"] for d in docs if d["course"] in old), "docs": len(docs)}
    finally:
        db.close()


def _content(ct: dict, student: str):
    """Task 53 (C-41, SA-C44): the teaching documents as the teacher (the lists, a document, its versions, sources, copies,
    figure and links, then a document's own life: a save, a draft, a submission, a publication, a retraction), as the
    department head (the queue's pages, a document, a note, an approval) and as a student (the print, its figure, the lab
    work of an assignment)."""
    api, cid, f = "/api/teaching-docs", ct["course"], ct["first"]
    pub, sub, own = f["published"], f["submitted"], f["saved"]
    back, _ = yield "content", "POST", "/api/auth/demo", "", {"role": "teacher"}
    teacher = _sid(back, "content: demo login")
    for path in (f"{api}/courses", f"{api}/courses/{cid}", f"{api}/{pub['id']}", f"{api}/{pub['id']}/versions/{pub['vid']}",
                 f"{api}/{pub['id']}/compare?a={pub['vid'] - 1}&b={pub['vid']}", f"{api}/{pub['id']}/notes", f"{api}/{pub['id']}/sources?q=qanun",
                 f"{api}/courses/{cid}/copy-sources", f"{api}/files/{pub['file']}", f"{api}/assignment/{ct['assignment']}", f"/teaching-doc/{own['id']}"):
        yield "content", "GET", path, teacher, None
    yield "content", "POST", f"{api}/courses/{cid}/copy", teacher, {"from": ct["copy"]}
    _, raw = yield "content", "POST", f"{api}/courses/{cid}/docs", teacher, {"kind": "lab_work", "weeks": [2], "lab_no": 5}
    new = json.loads(raw)
    yield "content", "POST", f"{api}/{new['doc']['id']}/draft", teacher, {"rev": new["rev"]}
    _, raw = yield "content", "GET", f"{api}/{own['id']}", teacher, None
    doc = json.loads(raw)
    _, raw = yield "content", "PUT", f"{api}/{own['id']}", teacher, {"rev": doc["rev"], "sections": doc["sections"]}
    yield "content", "POST", f"{api}/{own['id']}/versions", teacher, {"rev": json.loads(raw)["rev"]}
    _, raw = yield "content", "GET", f"{api}/{own['id']}", teacher, None
    step = f"{api}/{own['id']}/versions/{{}}/{{}}"
    _, raw = yield "content", "POST", step.format(json.loads(raw)["versions"][0]["id"], "submit"), teacher, {}
    vid = json.loads(raw)["versions"][0]["id"]
    back, _ = yield "content", "POST", "/api/auth/demo", "", {"role": "dept_head"}
    head = _sid(back, "content: department head")
    for path in (f"{api}/queue", f"{api}/queue?page=2", f"{api}/courses", f"{api}/courses/{cid}", f"{api}/{sub['id']}", f"{api}/{sub['id']}/notes",
                 f"{api}/files/{sub['file']}", f"/teaching-doc/{sub['id']}"):
        yield "content", "GET", path, head, None
    yield "content", "POST", f"{api}/{sub['id']}/notes", head, {"version": sub["vid"], "section": sub["section"], "text": "Ölçü vahidini yazın"}
    yield "content", "POST", step.format(vid, "approve"), head, {"protocol_no": "7", "protocol_date": "2026-10-01"}
    yield "content", "POST", step.format(vid, "publish"), teacher, {}
    yield "content", "POST", f"{api}/{own['id']}/questions", teacher, {"count": 2}
    yield "content", "POST", f"{api}/{own['id']}/assignment", teacher, {"due_at": "2027-01-10T23:59", "component": "Sərbəst iş 2", "max_score": 5}
    for path in (f"/teaching-doc/{own['id']}", f"{api}/files/{own['file']}", f"{api}/assignment/{ct['assignment']}", f"/api/courses/{cid}"):
        yield "content", "GET", path, student, None
    yield "content", "POST", step.format(vid, "retract"), teacher, {"note": "Yük"}


def _pct(ms: list[float], p: float) -> float:
    s = sorted(ms)
    return round(s[min(len(s) - 1, int(p * len(s)))], 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--dataset", choices=sorted(loadtest.SIZES), default="university")
    ap.add_argument("--min-rows", type=int, default=1000)
    ap.add_argument("--port", type=int, default=0, help="the in-process server's port (default: a free one)")
    ap.add_argument("--repeat", type=int, default=1, help="send each GET of the screens and planner scenarios this many times: p50/p95 per route")
    args = ap.parse_args(argv)
    os.environ.pop("ZEKA_TX_GUARD", None)              # it installs its own trace callback on every connection
    with tempfile.TemporaryDirectory(prefix="zeka-plan-") as tmp:
        data = Path(tmp)
        loadtest.build_dataset(data, args.dataset)       # sets ZEKA_DATA before store is imported
        exam = loadtest.exam_setup(data, 1)
        bulk_exam(data, exam[0])
        tt = bulk_timetable(data)
        bulk_syllabus(data)
        from zeka.core import security, web
        from zeka.legacy import api, store
        tt = bulk_screens(data, tt)
        tt["classwork"] = bulk_classwork(data)
        tt["messaging"] = bulk_messaging(data, tt["classwork"])
        tt["tutor"] = bulk_tutor(data, tt["classwork"])
        tt["content"] = bulk_content(data, tt["classwork"])
        planner_rows = bulk_planner(data)
        security.LIMITS["login"] = security.RateLimiter(1000, 60)    # one client signs in as every role here
        seen: list[str] = []
        origin: dict[str, str] = {}                      # statement -> the scenario that first ran it
        timing: list[dict] = []
        screens: list[dict] = []
        connect = store.connect

        def traced(*args):
            c = connect(*args)
            c.set_trace_callback(seen.append)            # parameters arrive already bound into the text
            return c

        store.connect = traced                          # the read routes never search: no BM25 build needed
        store.take = traced                             # every request's own connection, never a kept one (Task 49, I-31)
        srv = web.make_server(args.port, api.R, ROOT / "frontend", api.before, api.after, lambda _msg: None)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            tokens, news = loadtest.sessions(port, data)
            steps, answer = _routes(tokens[0], news, exam, tt, tokens[1]), None
            while True:
                try:
                    name, method, path, cookie, body = steps.send(answer)
                except StopIteration:
                    break
                first, t = len(seen), time.perf_counter()
                status, back, raw = _send(port, method, path, cookie, body)
                timing.append({"scenario": name, "route": f"{method} {re.sub(r'/ical/.+', '/ical/KEY', re.sub(r'/[0-9]+', '/N', path))}",
                               "ms": round((time.perf_counter() - t) * 1000), "statements": len(seen) - first})
                origin.update({sql: name for sql in seen[first:] if sql not in origin})
                if timing[-1]["ms"] > 1000 and name != "leader":       # a slow route names what it ran
                    timing[-1]["sql"] = [q[:300] for q in seen[first:]]
                if status not in (200, 201):                     # 201: a new message, conversation or report (Task 52)
                    raise SystemExit(f"{name}: {method} {path}: HTTP {status}: {raw[:300].decode('utf-8', 'replace')}")
                answer = back, raw
                if name.startswith(("screens:", "planner")) and method == "GET":
                    ms = [timing[-1]["ms"]]
                    for _ in range(args.repeat - 1):
                        t = time.perf_counter()
                        _send(port, method, path, cookie, body)
                        ms.append((time.perf_counter() - t) * 1000)
                    screens.append({"role": name.split(":")[-1], "route": timing[-1]["route"], "bytes": len(raw),
                                    "statements": timing[-1]["statements"], "p50": _pct(ms, 0.5), "p95": _pct(ms, 0.95)})
            first = len(seen)
            c = store.connect()
            try:
                _jobs(c)
                planner_jobs = _planner_jobs(c, seen)
            finally:
                c.close()
            origin.update({sql: "jobs" for sql in seen[first:] if sql not in origin})
        finally:
            srv.shutdown()
            srv.server_close()
            store.drain()                                # Windows removes the temporary folder only once its files are closed
        db = sqlite3.connect(data / "campus.db")
        try:
            tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            sizes = {t.lower(): db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}  # nosec B608 - names from sqlite_master
            bad: dict[str, dict[str, list[str]]] = {}
            for sql in dict.fromkeys(seen):
                plan = scans(db, sql, sizes, args.min_rows) if WRITES.match(sql) else []
                if plan:
                    bad.setdefault(origin.get(sql, "setup"), {})[sql] = plan
        finally:
            db.close()
    timing.sort(key=lambda r: -r["ms"])
    print(json.dumps({"dataset": args.dataset, "statements": len(set(seen)), "scenarios": sorted({r["scenario"] for r in timing} | set(origin.values())),
                      "exam_rows": {t: n for t, n in sorted(sizes.items()) if t.startswith("exam")},
                      "tt_rows": {t: n for t, n in sorted(sizes.items()) if t.startswith("tt_")},
                      "syllabus_rows": {t: sizes[t] for t in ("courses", "syllabus_versions", "syllabus_notes")},
                      "integrity_rows": {t: sizes[t] for t in ("grade_events", "integrity_alerts", "audit", "grade_statements")},
                      "classwork_rows": {t: sizes[t] for t in ("assignments", "submissions", "submission_versions", "assignment_targets",
                                                                 "assignment_extensions", "work_comments", "class_posts", "class_post_targets",
                                                                 "enrollments", "submission_texts", "submission_flags", "push_subscriptions",
                                                                 "push_outbox", "classwork_reminders")},
                      "classwork_routes": sorted({r["route"] for r in timing if r["scenario"] == "classwork"}),
                      "messaging_rows": {t: sizes[t] for t in ("conversations", "conversation_members", "conversation_targets", "channel_reads",
                                                                 "conversation_messages", "message_files", "message_terms", "message_reports",
                                                                 "messaging_restrictions", "channel_notices", "messaging_digests", "office_hours",
                                                                 "office_bookings", "office_closures")},
                      "messaging_routes": sorted({r["route"] for r in timing if r["scenario"] == "messaging"}),
                      "messaging_timing": [r for r in timing if r["scenario"] == "messaging"],
                      "tutor_rows": {t: sizes[t] for t in ("ai_events", "ai_usage")},
                      "tutor_routes": sorted({r["route"] for r in timing if r["scenario"] == "tutor"}),
                      "planner_rows": planner_rows,
                      "planner_routes": sorted({r["route"] for r in timing if r["scenario"] == "planner"}),
                      "planner_timing": [r for r in timing if r["scenario"] == "planner"], "planner_jobs": planner_jobs,
                      "content_rows": {t: n for t, n in sorted(sizes.items()) if t.startswith("content_")},
                      "content_timing": [r for r in timing if r["scenario"] == "content"],
                      "scans": bad, "slowest": timing[:8],
                      "screens": screens},
                     ensure_ascii=False, indent=1))
    return 1 if any(k != "leader" for k in bad) else 0


if __name__ == "__main__":
    sys.exit(main())
