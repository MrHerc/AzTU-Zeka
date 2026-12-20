"""The integrity alert rules (Task 49, I-23): one severity per rule, the rules decided from a request's ledger events, the
night by the university's clock, the escalation and the acknowledgement's note; the daily jobs' time of day."""
from datetime import datetime, time, timedelta, timezone

import pytest

from zeka.core import clock, jobs
from zeka.modules.integrity import domain

PLAN = ("after_close", "bulk", "off_hours", "admin_actor", "out_of_scope", "f_to_pass", "import_overwrite", "temp_password", "mfa_reset",
        "sso_link", "staff_account", "teacher_reassigned", "rate_limited", "session_anomaly_action", "scheme_change")
CHECKS = ("check_chain", "check_roots", "check_state", "check_finals", "check_exams", "check_documents", "check_backup")


def ev(kind, actor=7, course=3, user=11, seq=1, old=None, new=None):
    return {"kind": kind, "actor_id": actor, "course_id": course, "user_id": user, "seq": seq, "old": old, "new": new}


def rules(events, admins=(), outside=(), hour=10, in_hour=None):
    return sorted(x["rule"] for x in domain.event_alerts(events, admins=set(admins), outside=set(outside), hour=hour, in_hour=in_hour or {}))


def test_every_rule_of_the_plan_and_of_the_check_has_one_severity_and_a_text():
    for rule in PLAN + CHECKS:
        assert domain.RULES[rule][0] in domain.SEVERITIES and domain.RULES[rule][1], rule
    assert domain.severity("admin_actor") == "critical", "an administrator never writes the academic record"
    assert {domain.severity(r) for r in ("check_chain", "check_roots", "check_state", "check_backup")} == {"critical"}
    assert set(CHECKS) <= domain.CHECK_RULES


def test_admin_actor_is_any_act_of_an_account_holding_the_administrator_role():
    assert rules([ev("final")], admins=[7]) == ["admin_actor"]
    assert rules([ev("scheme"), ev("final")], admins=[7]) == ["admin_actor"], "one alert per rule, actor and course"
    assert rules([ev("final")], admins=[8]) == []
    # finals an administrator's setting moved in many courses: one alert (the alert's hour row counts the courses)
    moved = domain.event_alerts([ev("final", course=k) for k in (3, 4, 5)], admins={7}, outside=set(), hour=10, in_hour={})
    assert [(x["rule"], x["course_id"], x["n"]) for x in moved] == [("admin_actor", None, 3)]
    assert rules([ev("baseline")], admins=[7]) == [], "the ledger's start is nobody's act"


def test_out_of_scope_is_a_score_or_a_mark_written_by_someone_outside_the_course():
    assert rules([ev("draft")], outside=[(7, 3)]) == ["out_of_scope"]
    assert rules([ev("attendance")], outside=[(7, 3)]) == ["out_of_scope"]
    assert rules([ev("excuse"), ev("correct"), ev("import")], outside=[(7, 3)]) == [], "offices and imports have their own rules"
    assert rules([ev("draft")], outside=[(7, 4)]) == []
    assert rules([ev("draft")], admins=[7], outside=[(7, 3)]) == ["admin_actor"], "an administrator is the critical rule"


def test_bulk_is_twenty_published_changes_in_one_request_or_fifty_in_an_hour():
    assert rules([ev("change", user=u) for u in range(19)]) == []
    assert rules([ev("change", user=u) for u in range(20)]) == ["bulk"]
    assert rules([ev("change", user=u) for u in range(5)], in_hour={7: 44}) == []
    assert rules([ev("change", user=u) for u in range(5)], in_hour={7: 45}) == ["bulk"]
    assert rules([ev("draft", user=u) for u in range(30)]) == [], "a draft is not published"
    assert rules([ev("regrade", user=u) for u in range(10)] + [ev("correct", user=u) for u in range(10)]) == ["bulk"]


@pytest.mark.parametrize("hour,night", [(22, False), (23, True), (0, True), (5, True), (6, False), (12, False)])
def test_off_hours_is_a_published_change_between_23_00_and_06_00(hour, night):
    assert rules([ev("change")], hour=hour) == (["off_hours"] if night else [])
    assert rules([ev("draft")], hour=hour) == [], "a draft at night alerts nobody (decision 17)"


def test_f_to_pass_is_a_final_grade_that_turned_from_fail_to_pass():
    fail, pass_ = '{"letter":"F","passed":0,"score":"40.00"}', '{"letter":"C","passed":1,"score":"71.00"}'
    assert rules([ev("final", old=fail, new=pass_)]) == ["f_to_pass"]
    assert rules([ev("final", old=pass_, new=fail)]) == []
    assert rules([ev("final", old=None, new=pass_)]) == [], "a first final grade turned from nothing"
    assert domain.passed("not json") is None


def test_teacher_reassigned_once_the_term_s_teaching_began():
    assert domain.teacher_reassigned(True, 5, 6) and not domain.teacher_reassigned(True, 5, 5) and not domain.teacher_reassigned(False, 5, 6)
    assert domain.teacher_reassigned(True, None, 6), "a unit with its first teacher in the middle of a term counts"


def test_an_alert_escalates_after_three_days_and_an_acknowledgement_needs_a_note():
    now = datetime(2026, 11, 19, 10)
    assert domain.due_escalation((now - timedelta(days=3)).isoformat(), now)
    assert not domain.due_escalation((now - timedelta(days=2, hours=23)).isoformat(), now)
    assert domain.ack_problem("ok") and domain.ack_problem("   ") and domain.ack_problem("yoxlandı, müəllimlə danışıldı") is None


def test_a_daily_job_runs_at_its_local_time_once_a_day():
    job = jobs.Job("t.daily", timedelta(days=1), lambda c: None, at=time(3, 0))
    baku = clock.zone()
    last = datetime(2026, 11, 19, 3, 0, 5, tzinfo=baku).astimezone(timezone.utc).isoformat()
    assert job.due_after(last) == datetime(2026, 11, 20, 3, 0, tzinfo=baku).astimezone(timezone.utc)
    early = datetime(2026, 11, 19, 1, 0, tzinfo=baku).astimezone(timezone.utc).isoformat()       # a first run before 03:00
    assert job.due_after(early) == datetime(2026, 11, 19, 3, 0, tzinfo=baku).astimezone(timezone.utc)
    assert job.first_due(datetime(2026, 11, 19, 2, 0, tzinfo=baku)) == datetime(2026, 11, 19, 3, 0, tzinfo=baku).astimezone(timezone.utc)
    plain = jobs.Job("t.plain", timedelta(hours=1), lambda c: None)
    assert plain.first_due(datetime(2026, 11, 19, tzinfo=timezone.utc)) is None
    assert plain.due_after(last) == datetime.fromisoformat(last) + timedelta(hours=1)
