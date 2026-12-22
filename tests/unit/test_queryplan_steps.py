"""tools/queryplan.py (Checkpoint F, PY-F5): the exam's entry and start, the leader's sign-in and the academic office's
sign-in and role switch (Task 48) are steps of their own, timed and labelled with their scenario, not requests made while
the next step is fetched."""
import json
import re

import queryplan


def test_every_exam_request_and_the_leader_s_sign_in_is_a_step(monkeypatch):
    def outside(*_a, **_k):
        raise AssertionError("a request sent from inside the step generator is neither timed nor labelled")
    monkeypatch.setattr(queryplan, "_send", outside)
    answers = {"/api/exams/3/enter": ("zeka_sid=sitting; Path=/; HttpOnly", b"{}"),
               "/api/exams/3/start": ("", json.dumps({"questions": [{"id": 11}, {"id": 12}]}).encode()),
               "/api/auth/demo": ("zeka_sid=leader; Path=/", b"{}"), "/api/me/role": ("zeka_sid=ao; Path=/", b"{}"),
               # Task 52: the inbox's last row opens its second page, a free seat is booked, a sent message is read
               "/api/messaging/conversations": ("", json.dumps({"items": [{"id": 21, "last_at": "2026-11-01T09:00:00"}]}).encode()),
               "/api/office-hours/teachers/15/free": ("", json.dumps([{"hours_id": 31, "day": "2026-11-20", "start": "09:00"}]).encode()),
               "/api/messaging/conversations/16/messages": ("", b'{"id": 41}'),
               # Task 54: a suggestion of the week is accepted and its block moved, the feed is read at its own address
               "/api/planner/week": ("", json.dumps({"days": [{"items": [{"type": "lesson"}, {"type": "suggestion", "kind": "work",
                                                     "ref": "12", "day": "2026-11-20", "start": "14:00"}]}]}).encode()),
               "/api/planner/blocks": ("", b'{"id": 51}'), "/api/me/calendar": ("", b'{"url": "http://h/ical/x7/key.ics"}'),
               # Task 53: a new document is drafted, the teacher's own one is saved as a version and that version submitted
               "/api/teaching-docs/courses/11/docs": ("", b'{"doc": {"id": 51}, "rev": 0}'),
               "/api/teaching-docs/52": ("", b'{"rev": 1, "sections": [], "versions": [{"id": 53}]}'),
               "/api/teaching-docs/52/versions/53/submit": ("", b'{"versions": [{"id": 53}]}')}
    tt = {"term": 1, "version": 2, "group": 3, "teacher": 4, "room": 5, "placement": {"id": 6, "weekday": 1, "period": 2, "room_id": 5},
          "programme": 8, "course": 9, "department": 10, "work_role": "DD-WRL-001", "verify": "ABCDEFGHJKMN", "qp_course": 11,
          "integrity": {"student": 11, "actor": 12, "day": "2026-09-01", "request": "ab" * 16},
          "classwork": {"course": 11, "assignment": 12, "group": 3, "post": 13, "submission": 14},
          "messaging": {"teacher": 15, "direct": 16, "chat": 17, "report": 18, "word": "sual", "before": 19, "student_msg": 20},
          "tutor": {"course": 11},
          "content": {"course": 11, "assignment": 12, "copy": 54, "first": {
              "published": {"id": 55, "vid": 56, "file": 57}, "submitted": {"id": 58, "vid": 59, "file": 60, "section": "s1"}, "saved": {"id": 52, "file": 61}}}}
    steps, answer, seen = queryplan._routes("zeka_sid=student", [7], (3, ["zeka_sid=entry"], "zeka_sid=proctor"), tt, "zeka_sid=other"), None, []
    while True:
        try:
            step = steps.send(answer)
        except StopIteration:
            break
        seen.append(step)
        answer = answers.get(step[2], ("", b"{}"))
    screens = [(name, method, path, cookie) for name, method, path, cookie, _ in seen if name.startswith("screens:")]
    seen = [s for s in seen if not s[0].startswith("screens:")]
    # the screens of 2026-11-23/24: each role signs in as a step of its own, then each GET carries that role's session;
    # the syllabus program (S17): a department head signs in again and switches to its faculty's academic office
    assert [x[:2] for x in screens[:8]] == [("screens:login", "POST")] * 8 and all(m == "GET" for _, m, _, _ in screens[8:]), screens
    assert screens[7][2:] == ("/api/me/role", "zeka_sid=leader"), screens[7]
    assert {n.split(":")[1] for n, *_ in screens[8:]} == {"academic_office", "office", "leader", "dept_head", "admin", "teacher", "faculty_office"}
    assert all(c == "zeka_sid=ao" for n, _, _, c in screens[8:] if n == "screens:faculty_office")
    assert any(p.startswith("/api/syllabi/9/prerequisites?q=") for _, _, p, _ in screens) and len(screens) == 8 + 70 + 25 + 8, len(screens)       # Task 49: the statements list (I-29)
    # Task 49: the grade ledger (11 reads), the alerts (5) and the audit log (9), each with its role's session
    assert sum(p.startswith(("/api/integrity/", "/api/admin/audit")) for _, _, p, _ in screens) == 25
    assert [(n, p) for n, _, p, _ in screens if p.endswith("/notes")] == [
        ("screens:teacher", "/api/syllabi/9/notes"), ("screens:academic_office", "/api/syllabi/9/notes"), ("screens:dept_head", "/api/syllabi/11/notes"),
        ("screens:office", "/api/syllabi/11/notes"), ("screens:faculty_office", "/api/syllabi/11/notes")]
    assert [(n, p) for n, _, p, _ in screens if p.endswith("/mine")] == [
        ("screens:teacher", "/api/timetable/courses/9/mine"), ("screens:academic_office", "/api/timetable/courses/9/mine"),
        ("screens:office", "/api/timetable/courses/9/mine"), ("screens:dept_head", "/api/timetable/courses/11/mine"),
        ("screens:faculty_office", "/api/timetable/courses/11/mine")]
    later = [(name, method, re.sub(r"\d+", "N", path), cookie) for name, method, path, cookie, _ in seen if name != "mixed"]
    planner = [("planner", m, x, c) for m, x, c in (                                                                # Task 54 (S-01)
        *(("GET", f"/api/planner/{x}", "zeka_sid=other") for x in ("week", "week?offset=N", "week?offset=-N", "today", "deadlines",
                                                                 "deadlines?course=N", "deadlines?open=N", "warnings", "prefs")),
        ("GET", "/api/badges", "zeka_sid=other"), ("POST", "/api/planner/blocks", "zeka_sid=other"),
        ("PUT", "/api/planner/blocks/N", "zeka_sid=other"), ("DELETE", "/api/planner/blocks/N", "zeka_sid=other"),
        ("PUT", "/api/planner/skips", "zeka_sid=other"), ("DELETE", "/api/planner/skips", "zeka_sid=other"),
        ("PUT", "/api/planner/prefs", "zeka_sid=other"), *[("POST", "/api/planner/ask", "zeka_sid=other")] * 4,
        ("POST", "/api/me/calendar", "zeka_sid=other"), ("GET", "/ical/xN/key.ics", ""))]
    assert later[:-len(planner)] == [
        ("exam", "POST", "/api/exams/N/enter", "zeka_sid=entry"), ("exam", "POST", "/api/exams/N/start", "zeka_sid=sitting"),
        ("exam", "PUT", "/api/exams/N/answers/N", "zeka_sid=sitting"), ("exam", "PUT", "/api/exams/N/answers/N", "zeka_sid=sitting"),
        ("exam", "GET", "/api/exams/N", "zeka_sid=sitting"), ("exam", "GET", "/api/exams/N/board?after=N", "zeka_sid=proctor"),
        ("exam", "POST", "/api/exams/N/submit", "zeka_sid=sitting"), ("leader", "POST", "/api/auth/demo", ""),
        ("leader", "GET", "/api/analytics", "zeka_sid=leader"), ("leader", "GET", "/api/insight/evidence", "zeka_sid=leader"),
        ("leader", "GET", "/api/radar", "zeka_sid=leader"), ("timetable", "POST", "/api/auth/demo", ""),
        ("timetable", "POST", "/api/me/role", "zeka_sid=leader")] + [("timetable", "GET", x, "zeka_sid=ao") for x in (
        "/api/timetable/build/N", "/api/timetable/build/N/readiness", "/api/timetable/build/N/units", "/api/timetable/build/N/groups",
        "/api/timetable/build/N/versions", "/api/timetable/build/N/teachers", "/api/timetable/build/N/teachers/N/availability", "/api/timetable/versions/N/grid?group_id=N",
        "/api/timetable/versions/N/grid?teacher_id=N", "/api/timetable/versions/N/grid?room_id=N", "/api/timetable/versions/N/unplaced",
        "/api/timetable/versions/N/scorecard", "/api/timetable/versions/N/hours", "/api/timetable/versions/N/placements/N/options",
        "/api/timetable/settings")] + [
        ("timetable", "POST", "/api/timetable/versions/N/placements/N/move", "zeka_sid=ao")] + [
        ("syllabus", "GET", x, "zeka_sid=ao") for x in ("/api/syllabi/queue", "/api/syllabi/queue?page=N", "/api/syllabi/overview?term=N",
                                                       "/api/syllabi/overview?term=N&state=none&format=csv")] + [
        ("syllabus", "POST", "/api/auth/demo", ""), ("syllabus", "GET", "/api/syllabi/overview?term=N&q=QP", "zeka_sid=leader"),
        ("syllabus", "GET", "/verify/syllabus/ABCDEFGHJKMN", "")] + [
        ("classwork", "POST", "/api/auth/demo", "")] + [("classwork", "GET", x, "zeka_sid=leader") for x in (     # Task 50: the teacher
        "/api/classes", "/api/classes/review", "/api/classes/review?page=N", "/api/classes/N/N", "/api/assignments/N/status",
        "/api/assignments/N/status?group=N", "/api/assignments/N", "/api/courses/N/assignments", "/api/courses/N/posts",
        "/api/courses/N/posts?before=N", "/api/submissions/N", "/api/courses/N/weeks", "/api/courses/N/assignments/sources")] + [
        ("classwork", "GET", x, "zeka_sid=other") for x in (                                                         # and a student
        "/api/me/work", "/api/me/work?days=N", "/api/me/work?status=returned", "/api/courses/N/posts", "/api/courses/N/assignments",
        "/api/assignments/N", "/api/assignments/N/comments")] + [
        ("classwork", "POST", "/api/auth/demo", ""), ("classwork", "GET", "/api/classes/department", "zeka_sid=leader"),   # the head
        ("classwork", "GET", "/api/classes/department/N", "zeka_sid=leader")] + [
        ("messaging", m, x, c) for m, x, c in (                                                                     # Task 52 (SC-01)
            ("GET", "/api/messaging/conversations", "zeka_sid=other"),
            ("GET", "/api/messaging/conversations?before_at=N-N-NTN%NAN%NAN&before_id=N", "zeka_sid=other"),
            *(("GET", x, "zeka_sid=other") for x in (
                "/api/messaging/conversations/N", "/api/messaging/conversations/N?before=N", "/api/messaging/conversations/N?after=N",
                "/api/messaging/conversations/N?after=N", "/api/messaging/conversations/N", "/api/messaging/conversations/N/members",
                "/api/messaging/search?q=sual", "/api/messaging/search?q=sual%Ns%CN%BNzN", "/api/messaging/people?q=Test", "/api/badges",
                "/api/office-hours/teachers", "/api/office-hours/bookings", "/api/office-hours/teachers/N/free")),
            ("POST", "/api/office-hours/book", "zeka_sid=other"), ("POST", "/api/messaging/conversations/N/messages", "zeka_sid=other"),
            ("POST", "/api/messaging/conversations/N/messages", "zeka_sid=other"), ("POST", "/api/messaging/conversations/N/read", "zeka_sid=other"),
            ("POST", "/api/messaging/conversations/N/messages", "zeka_sid=other"), ("POST", "/api/messaging/conversations/N/read", "zeka_sid=other"),
            ("POST", "/api/messaging/messages/N/report", "zeka_sid=other"), ("POST", "/api/auth/demo", ""),
            *(("GET", x, "zeka_sid=leader") for x in (
                "/api/messaging/conversations", "/api/messaging/conversations/N", "/api/messaging/conversations/N",
                "/api/messaging/conversations/N?after=N", "/api/messaging/channels/options", "/api/messaging/conversations/N/members",
                "/api/messaging/search?q=sual", "/api/messaging/people?q=Test", "/api/badges", "/api/office-hours", "/api/office-hours/bookings",
                "/api/office-hours/closed")),
            ("POST", "/api/messaging/conversations/N/messages", "zeka_sid=leader"), ("POST", "/api/messaging/messages/N/hide", "zeka_sid=leader"),
            ("POST", "/api/auth/demo", ""),
            *(("GET", x, "zeka_sid=leader") for x in ("/api/office-hours/stats", "/api/messaging/conversations", "/api/messaging/people?q=Test", "/api/badges")),
            ("POST", "/api/me/role", "zeka_sid=leader"),
            *(("GET", x, "zeka_sid=ao") for x in ("/api/messaging/reports", "/api/messaging/reports?status=closed",
                                                 "/api/messaging/reports?status=closed&before=N-N-NTN:N:N", "/api/messaging/reports/N", "/api/badges")),
            ("POST", "/api/messaging/reports/N/open", "zeka_sid=ao"), ("POST", "/api/messaging/reports/N/decide", "zeka_sid=ao"),
            ("POST", "/api/auth/demo", ""),
            *(("GET", x, "zeka_sid=leader") for x in ("/api/office-hours/stats", "/api/messaging/conversations", "/api/messaging/people?q=Test", "/api/badges")),
            ("POST", "/api/auth/demo", ""), ("GET", "/api/admin/messaging", "zeka_sid=leader"))] + [
        ("tutor", "POST", "/api/consent", "zeka_sid=other"), ("tutor", "POST", "/api/tutor/N/ask", "zeka_sid=other"),   # Task 51: a student
        ("tutor", "GET", "/api/tutor/N/history", "zeka_sid=other"),
        ("tutor", "POST", "/api/auth/demo", "")] + [("tutor", "GET", x, "zeka_sid=leader") for x in (               # the teacher
        "/api/courses/N/tutor/insights", "/api/courses/N/tutor/insights?weeks=N", "/api/teacher/home")] + [
        ("tutor", "POST", "/api/auth/demo", ""), ("tutor", "GET", "/api/admin/ai", "zeka_sid=leader")] + [              # the administrator
        ("content", m, x, c) for m, x, c in (                                                                       # Task 53 (C-41): the teacher
            ("POST", "/api/auth/demo", ""),
            *(("GET", x, "zeka_sid=leader") for x in (
                "/api/teaching-docs/courses", "/api/teaching-docs/courses/N", "/api/teaching-docs/N", "/api/teaching-docs/N/versions/N",
                "/api/teaching-docs/N/compare?a=N&b=N", "/api/teaching-docs/N/notes", "/api/teaching-docs/N/sources?q=qanun",
                "/api/teaching-docs/courses/N/copy-sources", "/api/teaching-docs/files/N", "/api/teaching-docs/assignment/N", "/teaching-doc/N")),
            ("POST", "/api/teaching-docs/courses/N/copy", "zeka_sid=leader"), ("POST", "/api/teaching-docs/courses/N/docs", "zeka_sid=leader"),
            ("POST", "/api/teaching-docs/N/draft", "zeka_sid=leader"), ("GET", "/api/teaching-docs/N", "zeka_sid=leader"),
            ("PUT", "/api/teaching-docs/N", "zeka_sid=leader"), ("POST", "/api/teaching-docs/N/versions", "zeka_sid=leader"),
            ("GET", "/api/teaching-docs/N", "zeka_sid=leader"), ("POST", "/api/teaching-docs/N/versions/N/submit", "zeka_sid=leader"),
            ("POST", "/api/auth/demo", ""),                                                                         # the department head
            *(("GET", x, "zeka_sid=leader") for x in (
                "/api/teaching-docs/queue", "/api/teaching-docs/queue?page=N", "/api/teaching-docs/courses", "/api/teaching-docs/courses/N",
                "/api/teaching-docs/N", "/api/teaching-docs/N/notes", "/api/teaching-docs/files/N", "/teaching-doc/N")),
            ("POST", "/api/teaching-docs/N/notes", "zeka_sid=leader"),
            *(("POST", x, "zeka_sid=leader") for x in (
                "/api/teaching-docs/N/versions/N/approve", "/api/teaching-docs/N/versions/N/publish", "/api/teaching-docs/N/questions",
                "/api/teaching-docs/N/assignment")),
            *(("GET", x, "zeka_sid=other") for x in ("/teaching-doc/N", "/api/teaching-docs/files/N", "/api/teaching-docs/assignment/N", "/api/courses/N")),
            ("POST", "/api/teaching-docs/N/versions/N/retract", "zeka_sid=leader"))]
    assert later[-len(planner):] == planner
    assert len(seen) - len(later) == 6, "the mixed scenario's read and write routes (a teacher's /api/classes is classwork's)"
