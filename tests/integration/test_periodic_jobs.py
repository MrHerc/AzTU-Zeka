"""The periodic jobs Zəka registers (tasks/todo.md, Task 36, slice 1): the expected list, each running once when the
clock passes its interval and not before, and the SLA reminders sent once per threshold. They run on a copy of the test
database: the Radar snapshot and the lessons they write stay out of the other tests."""
import sqlite3
from datetime import timedelta

import pytest

from zeka.core import clock, jobs
from zeka.legacy import periodic, store  # noqa: F401  periodic registers the jobs
from zeka.modules.classwork import service as classwork

EXPECTED = ["admin_requests.expire", "ai.digest", "ai.usage_roll", "attendance.barred", "audit.export", "classwork.digest", "classwork.files",
            "classwork.publish", "classwork.remind", "classwork.similarity", "content.clean", "corrections.expire", "exam.autosubmit",
            "integrity.alerts", "integrity.check", "integrity.root", "lessons.generate", "messaging.digest", "messaging.files",
            "messaging.notify", "notify.fanout", "ops.check",
            "outbox.send", "password.links", "planner.digest", "planner.sweep", "planner.warnings", "push.send", "quiz.finish",
            "radar.snapshot", "radar.summary", "reminders.sla", "retention.purge",
            "statements.remind", "syllabus.drafts", "timetable.health", "timetable.work", "webhooks.send"]
DAY = timedelta(days=1)


@pytest.fixture
def copy(app_db, tmp_path):
    src = store.connect()
    path = tmp_path / "periodic.db"
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    dst.close()
    c = sqlite3.connect(path, timeout=15)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def test_the_registry_holds_the_expected_jobs():
    assert sorted(n for n in jobs.REGISTRY if not n.startswith("t.")) == EXPECTED


def test_each_job_runs_once_when_its_interval_passes_and_not_before(copy):
    t0 = clock.now()
    first = jobs.run_due(copy, "test", t0, names=EXPECTED)
    assert first == [(n, "ok") for n in EXPECTED], first
    assert jobs.run_due(copy, "test", t0 + timedelta(seconds=20), names=EXPECTED) == [], "the shortest interval is 30 s (timetable.work, push.send)"
    later = jobs.run_due(copy, "test", t0 + timedelta(days=8), names=EXPECTED)
    assert later == [(n, "ok") for n in EXPECTED], "every interval has passed once more: each runs once"
    assert all(copy.execute("SELECT COUNT(*) FROM job_runs WHERE name=? AND status='ok'", (n,)).fetchone()[0] == 2 for n in EXPECTED)


def test_an_overdue_request_reminds_the_dean_s_office_once(copy):
    r = copy.execute("SELECT r.id, r.student_id FROM requests r WHERE r.status IN ('submitted','in_progress') ORDER BY r.id LIMIT 1").fetchone()
    copy.execute("UPDATE requests SET due_at=? WHERE id=?", (store.iso(store.now() - timedelta(hours=1)), r["id"]))
    copy.commit()
    before = copy.execute("SELECT COUNT(*) FROM notifications WHERE link=?", (f"/office/request/{r['id']}",)).fetchone()[0]
    periodic.reminders_sla(copy)
    periodic.reminders_sla(copy)
    after = copy.execute("SELECT COUNT(*) FROM notifications WHERE link=?", (f"/office/request/{r['id']}",)).fetchone()[0]
    assert after > before and copy.execute("SELECT COUNT(*) FROM reminders_sent WHERE kind='request' AND obj_id=? AND threshold LIKE 'overdue:%'",
                                           (r["id"],)).fetchone()[0] == 1, "once per step (Checkpoint E, TE46-9)"


def test_an_assignment_due_within_a_day_is_reminded_once_by_classwork_remind_alone(copy):
    """Task 50 (CW-30): the one-day block of reminders.sla is gone; classwork.remind tells each student once per tier."""
    t = store.now()
    aid = copy.execute("INSERT INTO assignments(course_id,title,body,due_at,max_score,component,late_rule,created_by,created_at,updated_at,"
                       "published_at) SELECT 1, 'Sabahkı iş', 'x', ?, 1, 'Sərbəst iş 2', 'mark', teacher_id, ?, ?, ? FROM courses WHERE id=1",
                       ((t + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M"), store.iso(t - DAY), store.iso(t - DAY), store.iso(t - DAY))).lastrowid
    copy.commit()
    for _ in range(2):
        periodic.reminders_sla(copy)
        classwork.remind(copy)
        copy.commit()
    got = copy.execute("SELECT kind, COUNT(*) n, COUNT(DISTINCT user_id) u FROM notifications WHERE link=? GROUP BY kind",
                       (f"/student/work/{aid}",)).fetchall()
    assert [tuple(r) for r in got] == [("deadline", got[0]["u"], got[0]["u"])] and got[0]["u"] > 1, "one kind, once per student"


def test_lessons_are_made_from_tomorrow_never_into_the_past(copy):
    today = store.now().date().isoformat()
    before = copy.execute("SELECT COUNT(*) FROM lessons WHERE day<=?", (today,)).fetchone()[0]
    periodic.lessons_generate(copy)
    assert copy.execute("SELECT COUNT(*) FROM lessons WHERE day<=?", (today,)).fetchone()[0] == before
