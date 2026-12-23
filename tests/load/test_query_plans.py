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
Task 52 (SC-01): messaging's routes as a student, a teacher, the dean's office, the academic office, a department head
and the administrator (the inbox and its second page, a conversation's pages and polls, the search, the people lookup,
the badge, a message twice with one key, a read mark, a report opened and decided, office hours booked and their
statistics) over 200 000 messages, and messaging's jobs and retention (MSA-09, MSA-50, MSA-51: the exam check and the
poll are indexed). Task 54 (S-01): every route of the student's planner with its writes and questions, the badge and the
calendar feed over 200 000 study blocks, 30 000 warnings and 10 000 preferences, and its three jobs and retention: the
warnings of 200 changed courses, the sweep and 200 students' digests.
poll are indexed).
Task 53 (C-41, SA-C44): the teaching documents' lists, a document and its versions, the review queue, the figure and the
assignment link as the teacher, the department head and a student over 2 000 documents and 20 000 versions, a document's
life from a save to a retraction, and the clean-up job; the queue and a course's list ask a constant number of queries.
"""
import json
import re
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
    assert {"mixed", "exam", "leader", "timetable", "syllabus", "classwork", "messaging", "jobs", "tutor", "planner", "content"} <= set(report["scenarios"]), report["scenarios"]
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
    assert report["messaging_rows"]["conversation_messages"] >= 200_000, report["messaging_rows"]     # Task 52 (SC-01)
    small = {t: n for t, n in report["messaging_rows"].items() if n <= 1000}
    assert not small, small
    assert {"GET /api/messaging/conversations", "GET /api/messaging/conversations/N", "GET /api/messaging/conversations/N?after=999999999",
            "GET /api/messaging/conversations/N/members", "GET /api/messaging/channels/options",
            "GET /api/messaging/people?q=Test", "GET /api/messaging/reports", "GET /api/messaging/reports/N", "GET /api/badges",
            "POST /api/messaging/conversations/N/messages", "POST /api/messaging/conversations/N/read", "POST /api/messaging/messages/N/report",
            "POST /api/messaging/reports/N/open", "POST /api/messaging/reports/N/decide", "POST /api/messaging/messages/N/hide",
            "GET /api/office-hours/stats", "GET /api/office-hours/teachers/N/free", "POST /api/office-hours/book",
            "GET /api/admin/messaging"} <= set(report["messaging_routes"]), report["messaging_routes"]
    for prefix in ("GET /api/messaging/search?q=", "GET /api/messaging/conversations/N?before=", "GET /api/messaging/conversations/N?after="):
        assert any(r.startswith(prefix) for r in report["messaging_routes"]), prefix
    assert any(r.startswith("GET /api/messaging/conversations?before_at=") for r in report["messaging_routes"])
    assert min(report["tutor_rows"].values()) > 1000, report["tutor_rows"]          # Task 51 (T-30, SA-T41): a scan of these would show
    assert {"GET /api/courses/N/tutor/insights", "GET /api/admin/ai", "GET /api/teacher/home", "POST /api/tutor/N/ask",
            "GET /api/tutor/N/history"} <= set(report["tutor_routes"]), report["tutor_routes"]
    rows = report["planner_rows"]                                                   # Task 54 (S-01)
    assert rows["planner_blocks"] >= 200_000 and rows["planner_warnings"] >= 30_000 and rows["planner_prefs"] >= 10_000, rows
    assert rows["planner_skips"] > 1000, rows
    assert {f"GET /api/planner/{x}" for x in ("week", "today", "deadlines", "deadlines?course=1", "deadlines?open=1", "warnings", "prefs")} \
        | {"POST /api/planner/blocks", "PUT /api/planner/blocks/N", "DELETE /api/planner/blocks/N", "PUT /api/planner/skips",
           "DELETE /api/planner/skips", "PUT /api/planner/prefs", "POST /api/planner/ask", "GET /api/badges", "GET /ical/KEY"} \
        <= set(report["planner_routes"]), report["planner_routes"]
    done = {k: v["answer"] for k, v in report["planner_jobs"].items()}
    first, again = ([int(x) for x in re.match(r"courses (\d+)/(\d+)", done[k]).groups()] for k in ("planner.warnings", "planner.warnings again"))
    # a slow machine may use up the job's 20 seconds: the second run then takes the rest, and no course is worked twice or lost
    assert first[1] == 200 and first[0] > 0 and again == [200 - first[0]] * 2, done
    assert done["planner.digest"] == "digests 200 of 200" and done["planner.sweep"].startswith(("courses", "waiting: ")), done
    assert "blocks 0" not in done["retention.purge"] and "settled warnings 0" not in done["retention.purge"], done
    assert report["content_rows"]["content_docs"] >= 2000 and report["content_rows"]["content_versions"] >= 20_000, report["content_rows"]
    assert min(report["content_rows"].values()) > 1000, report["content_rows"]      # Task 53 (C-41): a scan of these would show
    ct = {r["route"]: r["statements"] for r in report["content_timing"]}
    assert {"GET /api/teaching-docs/courses", "GET /api/teaching-docs/N", "GET /api/teaching-docs/N/versions/N", "GET /api/teaching-docs/files/N",
            "GET /api/teaching-docs/assignment/N", "GET /teaching-doc/N", "GET /api/teaching-docs/courses/N/copy-sources",
            "POST /api/teaching-docs/N/draft", "POST /api/teaching-docs/N/versions/N/publish",
            "POST /api/teaching-docs/N/versions/N/retract"} <= set(ct), sorted(ct)
    assert ct["GET /api/teaching-docs/queue"] == ct["GET /api/teaching-docs/queue?page=2"] <= 10, ct    # 200 waiting documents
    assert ct["GET /api/teaching-docs/courses/N"] <= 15, ct                         # 60 documents of one course: no query per document
    tt = {t for t, n in report["tt_rows"].items() if n > 1000}
    assert {"tt_availability", "tt_availability_status", "tt_placements", "tt_runs", "tt_unit_needs", "tt_unplaced"} <= tt, report["tt_rows"]
    scans = {k: v for k, v in report["scans"].items() if k != "leader"}
    assert scans == {}, json.dumps(scans, ensure_ascii=False, indent=1)
