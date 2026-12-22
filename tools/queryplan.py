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
``jobs``: classwork.remind, .digest, .publish, .similarity, .files, push.send, the retention of hints and work files). Records each SQL statement the handlers run and prints, as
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
    yield from _tutor(tt["tutor"], other)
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


def _pct(ms: list[float], p: float) -> float:
    s = sorted(ms)
    return round(s[min(len(s) - 1, int(p * len(s)))], 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--dataset", choices=sorted(loadtest.SIZES), default="university")
    ap.add_argument("--min-rows", type=int, default=1000)
    ap.add_argument("--repeat", type=int, default=1, help="send each GET of the screens scenario this many times: p50/p95 per route")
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
        tt["tutor"] = bulk_tutor(data, tt["classwork"])
        security.LIMITS["login"] = security.RateLimiter(1000, 60)    # one client signs in as every role here
        seen: list[str] = []
        origin: dict[str, str] = {}                      # statement -> the scenario that first ran it
        timing: list[dict] = []
        screens: list[dict] = []
        connect = store.connect

        def traced():
            c = connect()
            c.set_trace_callback(seen.append)            # parameters arrive already bound into the text
            return c

        store.connect = traced                          # the read routes never search: no BM25 build needed
        store.take = traced                             # every request's own connection, never a kept one (Task 49, I-31)
        srv = web.make_server(0, api.R, ROOT / "frontend", api.before, api.after, lambda _msg: None)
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
                timing.append({"scenario": name, "route": f"{method} {re.sub(r'/[0-9]+', '/N', path)}",
                               "ms": round((time.perf_counter() - t) * 1000), "statements": len(seen) - first})
                origin.update({sql: name for sql in seen[first:] if sql not in origin})
                if status != 200:
                    raise SystemExit(f"{name}: {method} {path}: HTTP {status}: {raw[:300].decode('utf-8', 'replace')}")
                answer = back, raw
                if name.startswith("screens:") and method == "GET":
                    ms = [timing[-1]["ms"]]
                    for _ in range(args.repeat - 1):
                        t = time.perf_counter()
                        _send(port, method, path, cookie, body)
                        ms.append((time.perf_counter() - t) * 1000)
                    screens.append({"role": name.split(":", 1)[1], "route": timing[-1]["route"], "bytes": len(raw),
                                    "statements": timing[-1]["statements"], "p50": _pct(ms, 0.5), "p95": _pct(ms, 0.95)})
            first = len(seen)
            c = store.connect()
            try:
                _jobs(c)
            finally:
                c.close()
            origin.update({sql: "jobs" for sql in seen[first:] if sql not in origin})
        finally:
            srv.shutdown()
            srv.server_close()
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
                      "tutor_rows": {t: sizes[t] for t in ("ai_events", "ai_usage")},
                      "tutor_routes": sorted({r["route"] for r in timing if r["scenario"] == "tutor"}),
                      "scans": bad, "slowest": timing[:8],
                      "screens": screens},
                     ensure_ascii=False, indent=1))
    return 1 if any(k != "leader" for k in bad) else 0


if __name__ == "__main__":
    sys.exit(main())
