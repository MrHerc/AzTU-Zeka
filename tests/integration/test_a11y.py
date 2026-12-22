"""axe-core on the ten main pages (tasks/todo.md, Task 42): no WCAG 2.2 AA violation of impact "serious" or "critical",
on a desktop and on a phone, in the light and the dark theme (tests/e2e/a11y.js). The screens added since Checkpoint F (the login page with every role
card, the syllabus editor with the framework picker open, the reviewer's window, the print view, the framework coverage
report, the timetable hours report and the builder's pages and the notification settings, the journal's grades, standing and debts as roles that only
read them, a lesson's marks as the department head who corrects them) have no WCAG 2.2 AA violation at all, at 1280 and 390 px, in
the light and the dark theme, and none scrolls sideways (1.4.10, which axe does not check); the user menu and the picker work by keyboard. The syllabus program's screens (S16): the
overview of the department head, the read screen of the dean's office with its notes and the public verification page. axe-core is tests/e2e/node_modules/axe-core
(npm ci --prefix tests/e2e) or the axe.min.js named by AXE_CORE; skipped without it, or without node and Playwright."""
import json
from datetime import timedelta
import os
import shutil
import subprocess
from pathlib import Path

import pytest

import manage
from tests.integration import contentfix
from tests.integration.classfix import assignment, due
from tests.sylhelp import aligned
from zeka.legacy import store

SCRIPT = Path(__file__).resolve().parents[1] / "e2e" / "a11y.js"
SAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "nice_sample.json"
PAGES = ("sign-in", "student-home", "student-schedule", "tutor", "e-services", "teacher-home", "teacher-course",
         "office-requests", "leader-dashboard", "admin-settings")
SCREENS = ("login", "syllabus-picker", "syllabus-review", "syllabus-print", "framework-coverage", "hours-report",
           "timetable-builder", "timetable-version", "dept-timetable", "teacher-availability", "faculty-timetable",
           "syllabus-overview", "syllabus-read", "syllabus-verify",
           "admin-requests", "password-reset", "integrity-alerts", "integrity-runs", "integrity-ledger", "course-ledger", "admin-audit",
           "office-statements", "office-statement", "office-corrections", "journal-corrections", "academic-records", "academic-orders",
           "academic-term", "step-up", "password-forgot",
           "notification-settings", "student-work", "student-assignment", "teacher-classes", "teacher-class", "assignment-status",
           "teacher-grading", "class-stream", "student-stream", "dept-classes", "dept-class", "rubric-grading", "rubric-assignment",
           "journal-grades", "journal-standing", "journal-debts", "journal-lesson",
           "office-hours-teacher", "office-hours-student", "staff-office-hours",
           "inbox", "inbox-conversation", "inbox-new", "class-channel", "message-reports", "message-report",
           "tutor-chat", "teacher-tutor-insights", "admin-ai", "quiz-start", "quiz-answers",
           "student-home", "student-week", "student-week-deadlines", "student-week-warnings", "student-week-move", "student-week-settings",
           "student-week-export",
           "teaching-docs", "teaching-docs-course", "teaching-doc-editor", "teaching-docs-queue", "teaching-doc-review", "teaching-doc-print",
           "radar", "support-queue", "feedback", "contact", "profile")
VIEWS = ("1280/light", "1280/dark", "390/light", "390/dark")
# Rules not held against the screens since Checkpoint F, each with its reason. Empty: every rule of the tags applies.
EXCLUDED: dict[str, str] = {}


def _node_has(expr: str) -> bool:
    node = shutil.which("node")
    return bool(node) and subprocess.run([node, "-e", expr], capture_output=True, timeout=30, cwd=SCRIPT.parent).returncode == 0


def _axe() -> bool:
    return os.path.isfile(os.environ.get("AXE_CORE", "")) or _node_has("require.resolve('axe-core')")


pytestmark = [pytest.mark.skipif(not _node_has("require('playwright')"), reason="node with Playwright is not installed"),
              pytest.mark.skipif(not _axe(), reason="axe-core not found: npm ci --prefix tests/e2e, or AXE_CORE=<path of axe.min.js>")]


def _syllabus(teacher, code: str, submit: bool) -> tuple[int, int]:
    """A syllabus of the demo teacher's course with two outcomes, a week and a book, N1 tagged with Bloom and NICE (what
    the picker and the reviewer show); submitted to the department head when ``submit``, then aligned first (N2 taught,
    both assessed by the exam: the submission's blocks, C2), the components' empty outcomes stay a warning. Returns
    (course, version)."""
    c = store.connect()
    try:
        cid = store.row(c, "SELECT id FROM courses WHERE code=?", (code,))["id"]
    finally:
        c.close()
    d = teacher.post(f"/api/syllabi/{cid}/draft", {}).json["data"]
    d["outcomes"] = [{"id": "N1", "text": "Kirxhof qanunlarını tətbiq edərək cərəyan və gərginlikləri hesablayır", "bloom": "apply"},
                     {"id": "N2", "text": "RC dövrəsinin keçid prosesini izah edir", "bloom": "understand"}]
    d["plan"] = [{"week": 1, "topic": "Om qanunu və sabit cərəyan dövrələri", "outcomes": ["N1"], "activity": "Mühazirə və məsələ həlli"}]
    d["literature"] = [{"title": "Elektrik dövrələrinin nəzəriyyəsi, dərslik", "kind": "main"}]
    for a in d["assessment"]:
        a["outcomes"] = []
    if submit:
        aligned(d)
    assert teacher.put(f"/api/syllabi/{cid}", {"data": d}).status == 200
    fws = teacher.get("/api/frameworks").json
    bloom = next(f for f in fws if f["key"] == "bloom")
    nice = next(f for f in fws if f["key"] == "nice")
    apply_ = next(i for i in teacher.get(f"/api/frameworks/{bloom['id']}/items?size=10").json["items"] if i["code"] == "apply")
    task = teacher.get(f"/api/frameworks/{nice['id']}/items?kind=task&size=1").json["items"][0]
    assert teacher.put(f"/api/syllabi/{cid}/outcomes/N1/items", {"items": [apply_["id"], task["id"]]}).status == 200
    vid = teacher.get(f"/api/syllabi/{cid}").json["latest"]["id"]
    if submit:
        assert teacher.post(f"/api/syllabi/{cid}/versions/{vid}/submit", {}).status == 200
    return cid, vid


def _published(app_db, teacher) -> tuple[int, str]:
    """A course of the demo department head's department with a published syllabus (submitted, approved with the
    department meeting's protocol, published with the permission) and an open note of the dean's office: the read screen
    with its notes and the public verification page (S16). Returns (course, verification code)."""
    c = store.connect()
    try:
        term = store.row(c, "SELECT id FROM academic_terms WHERE active=1")["id"]
        dep = store.row(c, "SELECT department_id FROM users WHERE username='kafedra'")["department_id"]
    finally:
        c.close()
    cid = app_db.client("admin").post("/api/directory/courses", {"code": "A11-SYL", "name": "Elektrik ölçmələri", "credits": 5, "term_id": term,
                                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    d = teacher.post(f"/api/syllabi/{cid}/draft", {}).json["data"]
    d["aim"] = "Elektrik kəmiyyətlərinin ölçülməsi üzrə bacarıq formalaşdırmaq"
    d["outcomes"] = [{"id": "N1", "text": "Ölçü cihazlarının xətasını hesablayır", "bloom": "apply"}]
    d["literature"] = [{"title": "Elektrik ölçmələri, dərslik", "kind": "main"}]
    vid = teacher.put(f"/api/syllabi/{cid}", {"data": aligned(d)}).json["latest"]["id"]
    base = f"/api/syllabi/{cid}/versions/{vid}"
    assert teacher.post(f"{base}/submit", {}).status == 200
    assert app_db.client("dept_head").post(f"{base}/approve", {"protocol_no": "4", "protocol_date": "2026-11-18"}).status == 200
    registrar = app_db.client("academic_office")
    assert registrar.post(f"{base}/publish", {"override": True, "note": "Kafedranın qərarı"}).status == 200
    assert app_db.client("office").post(f"/api/syllabi/{cid}/notes", {"version": vid, "section": "outcomes", "item": "N1",
                                                                     "text": "Nəticənin ölçü vahidini göstərin"}).status == 200
    return cid, registrar.get(f"/api/syllabi/{cid}").json["published"]["verify_code"]


def _docs(app_db, teacher) -> dict:
    """Task 53 (C-35): a course with a published syllabus and a material, its lab work submitted with an open note (the
    queue, the reading page, the print), then drafted from the material again: marked blocks, a formula, tables, a rubric."""
    dep = contentfix.q("SELECT department_id FROM users WHERE username='kafedra'")[0]["department_id"]
    term = contentfix.q("SELECT id FROM academic_terms WHERE active=1")[0]["id"]
    cid = app_db.client("admin").post("/api/directory/courses", {"code": "A11-DOC", "name": "Dövrələr laboratoriyası", "credits": 5, "term_id": term,
                                                                   "teacher_id": teacher.user["id"], "department_id": dep}).json["id"]
    contentfix.publish_syllabus(cid)
    contentfix.material(cid, "Mühazirə 1", "# Om qanunu\n\nOm qanunu dövrə hissəsində cərəyan şiddəti, gərginlik və müqavimət arasındakı "
                        "əlaqəni ifadə edir: cərəyan şiddəti gərginliklə düz mütənasibdir.\n\n$$I = \\frac{U}{R}$$\n", teacher.user["id"])
    base = "/api/teaching-docs"
    doc = teacher.post(f"{base}/courses/{cid}/docs", {"kind": "lab_work", "weeks": [1], "lab_no": 1}).json
    did = doc["doc"]["id"]
    assert teacher.post(f"{base}/{did}/draft", {"rev": doc["rev"]}).status == 200
    vid = contentfix.keep(teacher, did).json["version"]["id"]
    contentfix.move(vid, "submitted")
    theory = next(x["id"] for x in doc["sections"] if x["key"] == "theory")
    assert app_db.client("dept_head").post(f"{base}/{did}/notes", {"version": vid, "section": theory, "text": "Ölçü vahidini göstərin"}).status == 201
    return {"doc": did, "doc_course": cid, "doc_section": theory}


def _draft(office) -> int:
    """A builder draft of the demo term over a synthetic department (the demo's own units have hand-written rows and stay
    out of the builder): a course's lecture, seminars and lab, placed once a week, so the hours report and the version
    page have lines; written straight into the tables a solve run fills, as the job runner is not part of this check."""
    c = store.connect()
    try:
        now = store.iso(store.now())
        dep = c.execute("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(1,'A11','Sınaq kafedrası',1,?,?)",
                        (now, now)).lastrowid
        groups = [c.execute("INSERT INTO study_groups(name,year,faculty_id,active) VALUES(?,2025,1,1)", (f"A11-{i}",)).lastrowid for i in (1, 2)]
        teacher = c.execute("INSERT INTO users(username,full_name,role,title,color,department_id,consent_at) VALUES('a11.t','Müəllim A11',"
                            "'teacher','','#333',?,?)", (dep, now)).lastrowid
        co = c.execute("INSERT INTO courses(code,name,teacher_id,credits,color,department_id,term_id,active,created_at,updated_at) "
                       "VALUES('A11-1','Sınaq fənni',?,5,'#777',?,1,1,?,?)", (teacher, dep, now, now)).lastrowid
        for kind, gs, hours in (("lecture", groups, 30), ("seminar", groups[:1], 15), ("seminar", groups[1:], 15), ("lab", groups[:1], 15)):
            u = c.execute("INSERT INTO teaching_units(course_id,kind,teacher_id,active,created_at,updated_at,hours,students) "
                          "VALUES(?,?,?,1,?,?,?,20)", (co, kind, teacher, now, now, hours)).lastrowid
            c.executemany("INSERT INTO teaching_unit_groups(unit_id,group_id) VALUES(?,?)", [(u, g) for g in gs])
        units = store.rows(c, "SELECT id FROM teaching_units WHERE course_id=? ORDER BY id", (co,))
        vid = c.execute("INSERT INTO tt_versions(term_id,status,name,rev,checked_rev,violations,scope,created_by,created_at) "
                        "VALUES(1,'draft','Sınaq',0,NULL,NULL,'{\"all\":true}',?,?)", (office.user["id"], now)).lastrowid
        c.executemany("INSERT INTO tt_placements(version_id,meeting_key,unit_id,part,weekday,period,duration,weeks,origin) "
                      "VALUES(?,?,?,0,?,?,1,'all','solver')",
                      [(vid, f"{u['id']}:0", u["id"], 1 + k % 5, 1 + k // 5) for k, u in enumerate(units)])
        c.commit()
    finally:
        c.close()
    assert units
    r = office.get(f"/api/timetable/versions/{vid}/hours")
    assert r.status == 200 and r.json["items"], r.text
    return vid


def _admin_request(app_db):
    """Task 49 (I-17): a pending request another administrator opened, for the requests page (with its address line)."""
    c = store.connect()
    try:
        other = c.execute("INSERT INTO users(username, full_name, role, title, color, status) VALUES('a11y.admin', 'İkinci Admin', 'admin', '', "
                          "'#333', 'active')").lastrowid
        teacher = store.row(c, "SELECT id FROM users WHERE username=?", (store.setting(c, "demo_logins")["teacher"],))["id"]
        now = store.iso(store.now())
        c.execute("INSERT INTO admin_requests(kind, user_id, payload, reason, status, requested_by, requested_at, expires_at) "
                  "VALUES('temp_password', ?, '{}', 'Müəllim parolunu unudub, ərizə verdi', 'pending', ?, ?, '2999-01-01T00:00:00')",
                  (teacher, other, now))
        c.commit()
    finally:
        c.close()


def _integrity():
    """Task 49 (I-23): an alert of each severity and a run of the nightly check, for the integrity screen's tabs."""
    from zeka.modules.integrity import check, service as integrity
    c = store.connect()
    try:
        course = store.row(c, "SELECT id FROM courses ORDER BY id LIMIT 1")["id"]
        integrity.alert(c, "bulk", actor_id=None, course_id=course, detail="25 · 25/h")
        integrity.alert(c, "staff_account", detail="create · teacher")
        integrity.record_check(c, check.run(c))
        c.commit()
    finally:
        c.close()


def _work(teacher, app_db) -> int:
    """Task 50: an assignment of the demo teacher's course with a version the demo student handed in (text and a file), so
    "My work" lists it and its page shows the form, the version, its file and the comment thread."""
    c = store.connect()
    try:
        cid = store.row(c, "SELECT id FROM courses WHERE code='ELM-2105'")["id"]
    finally:
        c.close()
    a = teacher.post(f"/api/courses/{cid}/assignments", {"title": "Om qanunu üzrə hesabat", "body": "Üç məsələni həll edin.",
                                                         "due_at": (store.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
                                                         "max_score": 3, "component": "Sərbəst iş 2", "late_rule": "mark"}).json["id"]
    s = app_db.client("student")
    f = s.request("POST", "/api/classwork/files?name=hesabat.pdf", raw=store.demo_pdf(["Hesabat"]),
                  headers={"Content-Type": "application/octet-stream"}).json["id"]
    assert s.post(f"/api/assignments/{a}/submit", {"text": "R = U / I", "file_ids": [f]}).status == 200
    assert s.post(f"/api/assignments/{a}/comments", {"body": "Üçüncü məsələdə şərt aydın deyil."}).status == 200
    return a


def _class(teacher) -> dict:
    """Task 50 (CW-23, CW-24): the demo teacher's class of the demo student's group in ELM-2105, with a post that has a file."""
    c = store.connect()
    try:
        cid = store.row(c, "SELECT id FROM courses WHERE code='ELM-2105'")["id"]
        group = store.row(c, "SELECT group_id FROM users WHERE username='aysel'")["group_id"]
    finally:
        c.close()
    f = teacher.request("POST", "/api/classwork/files?name=plan.pdf", raw=store.demo_pdf(["Plan"]),
                        headers={"Content-Type": "application/octet-stream"}).json["id"]
    assert teacher.post(f"/api/courses/{cid}/posts", {"body": "Sabahkı laboratoriya 304-cü otaqdadır.", "file_ids": [f]}).status == 200
    return {"cw_course": cid, "cw_group": group}


def _rubric() -> int:
    """Task 50 (CW-53): the demo's published assignment with a rubric."""
    c = store.connect()
    try:
        return store.row(c, "SELECT id FROM assignments WHERE rubric IS NOT NULL AND published_at IS NOT NULL ORDER BY id LIMIT 1")["id"]
    finally:
        c.close()


def _messaging(app_db, course: int, group: int) -> dict:
    """Task 52 (UI-07): the demo student's conversation with the demo teacher (Markdown, a list, a link and an answer), the
    class chat of her group in ELM-2105 with a message of each, and her report of the answer for the academic office."""
    api = "/api/messaging"
    student, teacher = app_db.client("student"), app_db.client("teacher")
    dm = student.post(f"{api}/conversations", {"user_id": teacher.user["id"]}).json["id"]
    assert student.post(f"{api}/conversations/{dm}/messages",
                        {"text": "Salam, müəllim! **Laboratoriya** işi haqqında iki sualım var:\n- vaxt\n- otaq\nhttps://aztu.edu.az"}).status == 201
    answer = teacher.post(f"{api}/conversations/{dm}/messages", {"text": "Salam! Sabah saat 14:00-da, 304-cü otaqda."})
    assert answer.status == 201, answer.text
    report = student.post(f"{api}/messages/{answer.json['id']}/report", {"reason": "other", "note": "Yoxlama üçün"}).json["id"]
    opts = [o for o in teacher.get(f"{api}/channels/options").json["items"] if o["course"]["id"] == course]
    opt = next((o for o in opts if o["group_id"] == group and o["subgroup"] is None), opts[0])
    ch = opt["conversation_id"] or teacher.post(f"{api}/channels", {"course_id": course, "targets": [{"group_id": opt["group_id"],
                                                                                                    "subgroup": opt["subgroup"]}]}).json["id"]
    assert teacher.post(f"{api}/conversations/{ch}/messages", {"text": "Sabahkı laboratoriyaya kalkulyator gətirin."}).status == 201
    assert student.post(f"{api}/conversations/{ch}/messages", {"text": "Aydındır, təşəkkürlər!"}).status == 201
    return {"dm": dm, "channel": ch, "report": report, "teacher_name": teacher.user["full_name"].split()[0]}


def _tutor(app_db, course: int):
    """Task 51 (T-34): the tutor's chat with a stored answer's code block and formulas, an explanation with its check
    question and a hints-only answer about the demo's open assignment, so each new element is in the page axe reads."""
    c = store.connect()
    try:
        uid = store.row(c, "SELECT id FROM users WHERE username='aysel'")["id"]
        c.execute("INSERT INTO messages(user_id,course_id,channel,role,content,cites,meta,created_at) VALUES(?,?,'tutor','assistant',?,'[]',?,?)",
                  (uid, course, "Kod:\n\n```python\nprint(\"Om\")\n```\n\nDüstur: $I = \\frac{U}{R}$\n\n$$P = I^2 R$$",
                   '{"mode": "explain"}', store.iso(store.now())))
        c.commit()
    finally:
        c.close()
    s = app_db.client("student")
    assert s.post("/api/consent", {"ai": True}).status == 200
    for text in ("Om qanunu nədir?", "Ulduz və üçbucaq birləşmələrində xətt və faza gərginlikləri arasındakı əlaqəni necə çıxarım?"):
        assert s.post(f"/api/tutor/{course}/ask", {"message": text, "mode": "explain"}).status == 200


def _week(app_db, course: int):
    """Task 54 (U-08): an accepted block, an attendance warning beside the overdue work's, a muted kind and a calendar
    feed with its extras on, so that every part of «Mənim həftəm» is in the pages axe reads."""
    s, api, now = app_db.client("student"), "/api/planner", store.now()
    assignment(app_db.client("teacher"), course, title="Həftənin hesabatı", due_at=due(2))
    items = [x for d in s.get(f"{api}/week").json["days"] for x in d["items"]]
    own = next(x for x in items if x["type"] == "suggestion" and x["title"] == "Həftənin hesabatı")
    assert s.post(f"{api}/blocks", {k: own[k] for k in ("kind", "ref", "day", "start")}).status == 201
    c = store.connect()
    try:
        t = store.iso(now)
        c.execute("INSERT OR REPLACE INTO planner_warnings(student_id,course_id,kind,level,facts,first_at,updated_at,level_since) "
                  "VALUES(?,?,'attendance','critical',?,?,?,?)", (s.user["id"], course, json.dumps({
                      "planned_hours": 60, "missed_hours": 14, "unexcused_hours": 12, "excused_hours": 2, "allowed_hours": 15,
                      "limit_percent": 25, "per_lesson": 2, "left": 0}), t, t, t))
        c.commit()
    finally:
        c.close()
    assert s.put(f"{api}/prefs", {"mute": ["score"], "feed_extra": True}).status == 200
    assert s.post("/api/me/calendar").status == 200


@pytest.fixture(scope="module")
def seen(app_db):
    course = app_db.client("teacher").get("/api/courses").json[0]["id"]
    teacher = app_db.client("teacher")                     # the demo teacher heads the faculty's departments for dept-timetable
    faculty = app_db.client("admin").get("/api/directory/faculties").json["items"][0]["id"]
    assert app_db.client("admin").post(f"/api/admin/users/{teacher.user['id']}/roles",
                                       {"role": "dept_head", "scope_type": "faculty", "scope_id": faculty}).status == 200
    assert manage.main(["import-framework", "--file", str(SAMPLE)]) == 0
    syl, version = _syllabus(teacher, "ELM-2105", submit=True)        # the reviewer's version
    editor, _ = _syllabus(teacher, "ELM-2105", submit=False)          # the teacher's next draft, open in the editor
    office = app_db.client("office")
    assert office.post("/api/me/role", {"role": "academic_office"}).status == 200
    published, code = _published(app_db, teacher)
    c = store.connect()
    try:
        summer = store.row(c, "SELECT id FROM academic_terms WHERE code LIKE '%-S'")["id"]          # the demo's closed statement
    finally:
        c.close()
    head = app_db.client("dept_head")                      # a held lesson of the course: its marks are the head's to correct
    today = store.now().date().isoformat()
    lesson = next(x["id"] for x in head.get(f"/api/journal/courses/{course}/lessons").json if x["day"] < today and x["status"] != "cancelled")
    view = head.get(f"/api/journal/lessons/{lesson}").json
    assert view["can_mark"] and view["students"], view
    more = {"editor": editor, "course": syl, "version": version, "draft": _draft(office), "published": published, "code": code,
            "summer": summer, "work": _work(teacher, app_db), **_class(teacher), "rubric": _rubric(), "lesson": lesson}
    more["quizzes"] = [x["id"] for x in app_db.client("student").get("/api/quizzes").json if x["can_start"] and not x["open"]][:2]
    more.update(_messaging(app_db, more["cw_course"], more["cw_group"]))
    more.update(_docs(app_db, teacher))
    _admin_request(app_db)
    _integrity()
    _tutor(app_db, course)
    _week(app_db, more["cw_course"])
    run = subprocess.run([shutil.which("node"), str(SCRIPT), app_db.url, str(course), json.dumps(more)],
                         capture_output=True, text=True, timeout=1200)
    assert run.stdout.strip(), run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])
    assert "fatal" not in out, out["fatal"]
    assert {k.split("/")[0] for k in out} == set(PAGES) | set(SCREENS) | {"keys"}
    return out


def _lines(got: dict, bad: list) -> str:
    return f"{got['url']}:\n" + "\n".join(f"{v['impact']} {v['id']} ({v['help']}), {v['count']}×: {v['targets']}" for v in bad)


@pytest.mark.parametrize("page", PAGES)
def test_no_serious_or_critical_violation(seen, page):
    for view in ("desktop", "mobile", "desktop/dark", "mobile/dark"):    # dark: the coral badges were 3.3:1 (2026-12-20)
        got = seen[f"{page}/{view}"]
        assert "error" not in got, got["error"]
        bad = [v for v in got["violations"] if v["impact"] in ("serious", "critical")]
        assert not bad, f"({view}) " + _lines(got, bad)


@pytest.mark.parametrize("screen", SCREENS)
def test_a_screen_since_checkpoint_f_has_no_violation_in_either_theme_or_width(seen, screen):
    said = []
    for view in VIEWS:
        got = seen[f"{screen}/{view}"]
        assert "error" not in got, got["error"]
        bad = [v for v in got["violations"] if v["id"] not in EXCLUDED]
        if bad:
            said.append(f"({view}) " + _lines(got, bad))
        if got["wide"] > 0:                         # WCAG 1.4.10 Reflow: nothing pushes the page sideways (Q-1)
            said.append(f"({view}) {got['url']}: the page scrolls {got['wide']} px sideways")
    assert not said, "\n".join(said)


@pytest.mark.parametrize("view", ("1280/light", "1280/dark"))
def test_the_user_menu_works_by_keyboard(seen, view):
    # Enter opens it with the focus on its first item, Tab moves within it and shows where, Escape closes it and gives the
    # focus back to the profile button (it was lost to the page's body)
    got = seen[f"keys/{view}"]
    assert "error" not in got, got["error"]
    m = got["menu"]
    assert m["first"]["inside"] and m["first"]["ring"] and m["next"]["inside"] and m["next"]["ring"], m
    assert m["closed"] and m["back"] == "BUTTON#user-btn", m


@pytest.mark.parametrize("view", ("1280/light", "1280/dark"))
def test_the_framework_picker_works_by_keyboard(seen, view):
    # Enter on «Bəndlər» opens it, the focus stays inside and shows on each step, Escape closes it and returns to the button
    got = seen[f"keys/{view}"]
    assert "error" not in got, got["error"]
    p = got["picker"]
    assert all(s["inside"] and s["ring"] for s in p["steps"]), p
    assert p["closed"] and p["back"] == "N1", p
