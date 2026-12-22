"""No full scan of a large table on the routes of the load scenarios (tasks/todo.md, Tasks 7 and 42).

tools/queryplan.py builds the university dataset (10 000 students, 100 000 attempts, 100 000 chunks) in its own process,
sends the mixed scenario (read and write routes) as a student, the exam scenario as a student and its proctor board (with a
released exam of 1 200 students beside it, so every exam table is large), and the leader's dashboard and Radar page, and
explains every statement the handlers ran. The leader's scans are reported, not failed: the dashboard counts every
course's rows and the Radar page reads every student's records (docs/perf/task42.md). The timetable builder's read routes
and a move run as the academic office over a term whose builder tables are all large (Task 48); the syllabus approval
queue and a term's overview over more than 1 000 versions and courses (AR-11). The screens of 2026-11-23/24 run as each
of their callers (``screens:<role>``): the overview with every filter and its CSV, the queue pages, the hours report of a
3 000-unit version and its CSV, a 300-course programme's coverage report and its CSV, the copy sources and the editor's
prerequisite lookup (docs/perf/baseline.md); the syllabus program's queue and overview as a faculty's academic office and
a department head, review notes and «Cədvəlim» as each reviewer, and the public verification page (S17). Task 49: the
grade ledger, the integrity alerts and the audit log's filters over thousands of rows each, and the term's statements
list over 1 500 statements. The classroom's screens (Task 50) run as the teacher, a student and the
department head over large classwork tables, and its jobs and the push channel's (scenario ``jobs``, SA-61) over the same.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.slow


def test_the_mixed_and_exam_routes_never_scan_a_table_with_more_than_1000_rows():
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZEKA_")}
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "queryplan.py"), "--dataset", "university"],
                         env={**env, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert run.returncode in (0, 1), run.stderr[-2000:]
    report = json.loads(run.stdout)
    assert report["statements"] > 50, report          # the routes really ran
    assert {"mixed", "exam", "leader", "timetable", "syllabus", "classwork", "jobs", "tutor"} <= set(report["scenarios"]), report["scenarios"]
    screens = {(s["role"], s["route"].split("?")[0]) for s in report["screens"]}
    assert {("teacher", "GET /api/syllabi/N/prerequisites"), ("teacher", "GET /api/syllabi/N/sources"), ("leader", "GET /api/frameworks/coverage"),
            ("academic_office", "GET /api/timetable/versions/N/hours"), ("dept_head", "GET /api/syllabi/queue"),
            ("office", "GET /api/syllabi/overview"), ("teacher", "GET /api/syllabi/N/notes"),
            ("academic_office", "GET /api/syllabi/N/notes"), ("faculty_office", "GET /api/syllabi/queue"),
            ("faculty_office", "GET /api/syllabi/overview"), ("dept_head", "GET /api/syllabi/overview"), ("dept_head", "GET /api/syllabi/N/notes"),
            ("office", "GET /api/timetable/courses/N/mine"), ("dept_head", "GET /api/timetable/courses/N/mine"),
            ("faculty_office", "GET /api/timetable/courses/N/mine"), ("academic_office", "GET /api/integrity/ledger"),
            ("teacher", "GET /api/integrity/ledger"), ("academic_office", "GET /api/integrity/alerts"), ("admin", "GET /api/admin/audit"),
            ("office", "GET /api/journal/statements"), ("academic_office", "GET /api/journal/statements"),
            ("teacher", "GET /api/journal/statements")} <= screens, screens
    assert min(report["integrity_rows"].values()) > 1000, report["integrity_rows"]     # Task 49: a scan of these would show
    assert min(report["syllabus_rows"].values()) > 1000, report["syllabus_rows"]      # the syllabus queue, overview (AR-11) and notes (S4)
    big = {t for t, n in report["exam_rows"].items() if n > 1000}      # Checkpoint F (TE-F6): a scan of these would show
    assert {"exam_answers", "exam_attempts", "exam_events", "exam_forms", "exam_roster"} <= big, report["exam_rows"]
    cw = {t for t, n in report["classwork_rows"].items() if n > 1000}             # Task 50: «Siniflərim», «İşlərim», the feed
    assert {"assignments", "submissions", "submission_versions", "assignment_extensions", "work_comments", "class_posts",
            "submission_texts", "submission_flags", "push_subscriptions", "push_outbox", "classwork_reminders"} <= cw, report["classwork_rows"]
    assert {"GET /api/classes/department", "GET /api/classes/department/N", "GET /api/submissions/N", "GET /api/courses/N/weeks",
            "GET /api/courses/N/assignments/sources", "GET /api/me/work", "GET /api/classes"} <= set(report["classwork_routes"])
    assert min(report["tutor_rows"].values()) > 1000, report["tutor_rows"]          # Task 51 (T-30, SA-T41): a scan of these would show
    assert {"GET /api/courses/N/tutor/insights", "GET /api/admin/ai", "GET /api/teacher/home", "POST /api/tutor/N/ask",
            "GET /api/tutor/N/history"} <= set(report["tutor_routes"]), report["tutor_routes"]
    tt = {t for t, n in report["tt_rows"].items() if n > 1000}
    assert {"tt_availability", "tt_availability_status", "tt_placements", "tt_runs", "tt_unit_needs", "tt_unplaced"} <= tt, report["tt_rows"]
    scans = {k: v for k, v in report["scans"].items() if k != "leader"}
    assert scans == {}, json.dumps(scans, ensure_ascii=False, indent=1)
