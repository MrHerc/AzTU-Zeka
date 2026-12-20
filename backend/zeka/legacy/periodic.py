"""The periodic jobs of Zəka (tasks/todo.md, Task 36, slice 1), registered on import with ``core.jobs.periodic``.

- ``retention.purge``, daily: AI conversations, club messages, notifications, the audit log and the technical logs past
  their retention periods (university settings, Task 40), spent one-time keys, rate-limit events, old sign-in blocks,
  sessions past every idle limit and events older than a year (Task 39).
- ``reminders.sla``, every 15 minutes: a request about to pass its SLA and one past it (to the dean's office), a support
  ticket past its SLA (to whoever holds it), an assignment due within a day (to its students who have not submitted);
  each threshold once per object.
- ``lessons.generate``, daily: the current term's lessons from tomorrow on, as Task 19 makes them (idempotent).
- ``radar.snapshot``, weekly: this week's Zəka Radar counts, which only the demo seed wrote before.
- ``radar.summary``, every 15 minutes: the campus-wide Radar counts and the plans' impact that the leadership dashboard
  and the staff's badge read (Task 42, PERF-F1), with the time they were computed.
- ``timetable.work``, every 30 seconds: one chunk of the timetable builder's oldest active run (snapshot, solve, check,
  or a step of a publication; Task 48).
- ``timetable.health``, daily: the published version of each open term checked against the term as it is now; the
  timetable office is told once of each new problem (Task 48).
- ``ops.check``, hourly: the server's warning signs (``core.ops``: backup age, free disk, a job failing in a row, the
  runner's lease); the administrators are told of each problem once a day, in the portal and by e-mail.
- ``statements.remind``, daily: 14 days after a term's last day each dean's office hears of its statements not yet
  closed, 30 days after it the academic office (Task 49, I-11; once each).
- ``corrections.expire``, hourly: a correction of a closed statement not applied within 30 days expires (Task 49, I-14).
- ``integrity.check``, daily at 03:00 (every 30 minutes while an exam is open): the open final grades refreshed, then
  the seven checks of the grade ledger (``modules/integrity/check.py``), the result kept and its findings alerts.
- ``integrity.root``, daily at 00:10: yesterday's root of the ledger to ``integrity_roots``, the outside folder and the
  academic office's and the security contact's mail; every earlier root not yet delivered is tried again.
- ``integrity.alerts``, hourly: a high alert unacknowledged for three days goes to leadership; the alert e-mails held
  back in an hour go as one summary (Task 49, I-23, SA-29).
- ``audit.export``, every 30 seconds: the new audit rows and the ledger's head to ``ZEKA_AUDIT_SINK`` (Task 49, I-26).

The identity module adds ``password.links`` (every 30 seconds: the password links asked for, made and e-mailed) and
``admin_requests.expire`` (hourly: an administrator's request nobody approved within a day expires; Task 49, I-17, I-18).

Task 26 adds ``exam.autosubmit`` from the exam module.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from datetime import time as dt_time

from ..core import clock, jobs, ops
from ..core.i18n import T3, Lit, num3
from . import radar, store, support
from .common import step_actors
from .store import J, iso, notify, now, rows
from ..modules.identity import domain as identity
from ..modules.identity import privacy
from ..modules.comms import service as _comms  # noqa: F401  registers outbox.send (Task 36, slice 2)
from ..modules.identity import recovery as _recovery  # noqa: F401  registers password.links (Task 49, I-18)
from ..modules.identity import requests as _requests  # noqa: F401  registers admin_requests.expire (Task 49, I-17)

DAY = timedelta(days=1)


def retention_purge(c) -> str:
    """Every period is a university setting (Task 40, privacy.RETENTION; docs/privacy/data-inventory.md)."""
    t = now()
    keep = privacy.retention(c)
    logs = timedelta(days=keep["logs_days"])
    purge = store.purge                  # batches of store.PURGE_BATCH, each its own transaction (Checkpoint F, AR-F5)
    chats = store.purge_expired(c)
    keys = purge(c, "doc_keys", "expires_at<?", (iso(t),))
    hits = purge(c, "rate_hits", "ts<?", (time.time() - 86400,))        # the longest window is minutes
    blocks = purge(c, "login_blocks", "COALESCE(until, first)<?", (time.time() - 86400,))
    sessions = purge(c, "sessions", "last_seen<?", (iso(t - timedelta(seconds=identity.MAX_IDLE)),))
    old = (clock.now() - logs).isoformat(timespec="seconds")   # job and outbox times are aware UTC (Checkpoint D, AR-13)
    runs = purge(c, "job_runs", "started_at<? AND status<>'running'", (old,))
    mails = purge(c, "outbox", "created_at<? AND status IN ('sent','failed','skipped')", (old,))
    from ..modules.community import service as community     # club messages past their retention period (Task 35)
    club = community.purge(c)
    hooks = purge(c, "webhook_deliveries", "status IN ('sent','failed') AND created_at<?", (iso(t - logs),))   # Checkpoint E (AR-E7)
    notes = purge(c, "notifications", "created_at<?", (iso(t - timedelta(days=keep["notifications_days"])),))
    logged = purge(c, "audit", "ts<?", (iso(t - timedelta(days=keep["audit_days"])),))
    events = purge(c, "events", "created_at<?", (iso(t - KEEP_EVENTS),))
    links = purge(c, "password_resets", "expires_at<?", (iso(t - timedelta(days=30)),))     # Task 49 (SA-31): a month after they end
    counters = purge(c, "integrity_mail", "hour<?", ((t - timedelta(days=keep["audit_days"])).strftime("%Y-%m-%dT%H"),))   # SA-29
    c.execute("DELETE FROM active_days WHERE day<?", (iso(t - KEEP_EVENTS)[:10],))   # the days of those events (Task 42); WITHOUT ROWID, so not store.purge
    return (f"chats {chats} · keys {keys} · rate hits {hits} · sign-in blocks {blocks} · sessions {sessions} · job runs {runs} · mails {mails}"
            f" · club messages {club} · webhook deliveries {hooks} · notifications {notes} · audit {logged} · events {events}"
            f" · password links {links} · alert mail counters {counters}")


KEEP_EVENTS = timedelta(days=365)       # Task 39: one academic year of activity for the measured indicators and the evidence


def _once(c, kind: str, obj_id: int, threshold: str) -> bool:
    """True the first time this reminder is due (and records it), False afterwards."""
    return c.execute("INSERT OR IGNORE INTO reminders_sent(kind,obj_id,threshold,sent_at) VALUES(?,?,?,?)",
                     (kind, obj_id, threshold, iso(now()))).rowcount == 1


def reminders_sla(c) -> str:
    t = now()
    sent = 0
    for r in rows(c, "SELECT r.id, r.student_id, r.due_at, r.step, r.data, rt.name, rt.step_roles FROM requests r JOIN request_types rt "
                     "ON rt.code=r.type_code WHERE r.status IN ('submitted','in_progress') AND r.due_at IS NOT NULL AND r.due_at<?",
                  (iso(t + DAY),)):
        due = datetime.fromisoformat(r["due_at"])
        threshold = "overdue" if due <= t else "soon"
        roles = J(r["step_roles"], []) or ["office"]
        office = step_actors(c, roles[min(r["step"], len(roles) - 1)], r["student_id"], J(r["data"], {}) or {})   # the step's role (Task 46)
        # once per threshold and step: the role of a later step hears about it too (TE46-9)
        if not office or not _once(c, "request", r["id"], f"{threshold}:{r['step']}"):   # nobody to tell yet: try again next run (SF-8)
            continue
        title = (T3("Müraciətin müddəti keçdi: {name}", name=r["name"]) if threshold == "overdue"
                 else T3("Müraciətin müddəti bir gündən az qalıb: {name}", name=r["name"]))
        notify(c, office, "request", title, r["due_at"].replace("T", " ")[:16], f"/office/request/{r['id']}")   # the page's route (OLD-2)
        sent += 1
    for k in rows(c, "SELECT id, subject, priority, created_at, assignee_id FROM support_tickets WHERE status IN ('open','in_progress') "
                     "AND assignee_id IS NOT NULL"):
        due = datetime.fromisoformat(k["created_at"]) + timedelta(hours=support.SLA_HOURS.get(k["priority"], 24))
        if due <= t and _once(c, "ticket", k["id"], "overdue"):
            notify(c, [k["assignee_id"]], "support", T3("Dəstək sorğusunun müddəti keçdi: {subject}", subject=k["subject"]), "",
                   f"/staff/support/{k['id']}")
            sent += 1
    for a in rows(c, "SELECT a.id, a.course_id, a.title, a.due_at FROM assignments a WHERE a.due_at>? AND a.due_at<=?",
                  (t.strftime("%Y-%m-%dT%H:%M"), (t + DAY).strftime("%Y-%m-%dT%H:%M"))):
        if not _once(c, "assignment", a["id"], "soon"):
            continue
        waiting = [x["user_id"] for x in rows(c, "SELECT e.user_id FROM enrollments e WHERE e.course_id=? AND NOT EXISTS "
                                                 "(SELECT 1 FROM submissions s WHERE s.assignment_id=? AND s.student_id=e.user_id)",
                                              (a["course_id"], a["id"]))]
        if waiting:
            notify(c, waiting, "assignment", T3("Tapşırığın son tarixi sabahdır: {title}", title=a["title"]), a["due_at"].replace("T", " "),
                   f"/student/course/{a['course_id']}")
            sent += 1
    from ..modules.qa import office_hours                     # here: that module imports the legacy layer
    sent += office_hours.remind(c, _once)                     # office hours within two hours (Task 34)
    return f"reminders {sent}"


def lessons_generate(c) -> str:
    from ..modules.timetable import service as timetable     # here: that module imports the legacy layer
    t = timetable.term(c, None)
    if not t:
        return "no current term"
    made = timetable.make_lessons(c, timetable.term_rows(c, t["id"]), t, now().date() + DAY)   # never into the past
    return f"{t['code']} · lessons {made}"


def timetable_work(c) -> str:
    from ..modules.timetable import builder                  # here: that module imports the legacy layer
    return builder.work(c)


def timetable_health(c) -> str:
    from ..modules.timetable import builder                  # here: that module imports the legacy layer
    return builder.health(c)


def syllabus_drafts(c) -> str:
    from ..modules.syllabus import service as syllabus       # here: that module imports the legacy layer
    return syllabus.drafts_work(c)


def radar_snapshot(c) -> str:
    return f"week {radar.snapshot_week(c)}"


def radar_summary(c) -> str:
    s = radar.summarize(c)
    return f"high {s['high']} · watch {s['watch']} · students {s['students']}"


def admins(c) -> list[int]:
    """The active administrators: the primary role or a grant without a scope."""
    return [r["id"] for r in rows(c, "SELECT id FROM users WHERE role='admin' AND status='active' UNION SELECT u.id FROM role_grants g "
                                     "JOIN users u ON u.id=g.user_id WHERE g.role='admin' AND g.scope_type IS NULL AND u.status='active' ORDER BY 1")]


def ops_title(x: dict):
    if x["key"] == "backup":
        return (T3("Ehtiyat nüsxə tapılmadı") if x["newest"] is None
                else T3("Ən yeni ehtiyat nüsxə {age} saat əvvəl alınıb (hədd {limit} saat)", age=num3(x["age_h"]), limit=num3(x["limit"])))
    if x["key"] == "disk":
        return T3("Diskdə boş yer {pct}% qalıb (hədd {limit}%)", pct=num3(x["free_pct"]), limit=num3(x["limit"]))
    if x["key"] == "jobs":
        return T3("Dövri işlər ardıcıl uğursuz olur: {names}", names=Lit(", ".join(f"{j['name']} ({j['fails']})" for j in x["failing"])))
    if x["key"] == "seal":
        return T3("Dərc olunmuş sillabusun bütövlük yoxlaması keçmədi: {names}", names=Lit(", ".join(x["versions"])))
    if x["key"] == "integrity":
        return T3("Qiymət dəftərinin qorunması: {problems}", problems=Lit(", ".join(x["problems"])))
    return (T3("Dövri işlərin icraçısı heç işləməyib") if x["expired_min"] is None
            else T3("Dövri işlərin icraçısı {n} dəqiqədir işləmir", n=x["expired_min"]))


def ops_marks(x: dict) -> list[str]:
    """What one check's problem is: each failing job is its own, and no backup is another problem than an old one (WF27F-3)."""
    if x["key"] == "jobs":
        return [f"jobs:{j['name']}" for j in x["failing"]]
    if x["key"] == "backup":
        return ["backup:none" if x["newest"] is None else "backup:old"]
    if x["key"] == "runner":
        return ["runner:never" if x["expired_min"] is None else "runner:stopped"]
    if x["key"] == "seal":
        return [f"seal:{v}" for v in x["versions"]]      # each changed publication is its own problem
    if x["key"] == "integrity":
        return [f"integrity:{p}" for p in x["problems"]]
    return [x["key"]]


def ops_check(c) -> str:
    bad = ops.problems(c, store.DATA)
    told = 0
    to = admins(c)
    day = now().date().isoformat()
    for x in bad:
        new = [m for m in ops_marks(x) if _once(c, "ops", 0, f"{m}:{day}")] if to else []   # every mark is recorded
        if new:                                    # once a day per problem: a lasting one is not an hourly flood
            notify(c, to, "ops", ops_title(x), "", "/admin")
            told += 1
    return f"problems {len(bad)} · told {told}" + "".join(f" · {x['key']}" for x in bad)


jobs.periodic("retention.purge", DAY, retention_purge)
jobs.periodic("reminders.sla", timedelta(minutes=15), reminders_sla)
jobs.periodic("lessons.generate", DAY, lessons_generate)
jobs.periodic("radar.snapshot", timedelta(days=7), radar_snapshot)
jobs.periodic("radar.summary", timedelta(minutes=15), radar_summary)
jobs.periodic("timetable.work", timedelta(seconds=30), timetable_work)
jobs.periodic("timetable.health", DAY, timetable_health)
jobs.periodic("syllabus.drafts", timedelta(seconds=30), syllabus_drafts)
jobs.periodic("ops.check", timedelta(hours=1), ops_check)


def statements_remind(c) -> str:
    from ..modules.journal import service as journal          # here: the journal imports the legacy layer
    return journal.remind_statements(c, _once)


def corrections_expire(c) -> str:
    from ..modules.journal import service as journal
    return journal.expire_corrections(c)


jobs.periodic("statements.remind", DAY, statements_remind)
jobs.periodic("corrections.expire", timedelta(hours=1), corrections_expire)


def integrity_check(c) -> str:
    """Task 49 (I-24): at 03:00, unless an exam is open (then every 30 minutes until none is): the open final grades
    brought up to the calendar, then the seven checks on one reading, the result kept and each check that found something
    an alert (never to an administrator)."""
    from ..modules.exam import service as exam
    from ..modules.integrity import check, service as integrity
    from ..modules.journal import service as journal
    if exam.open_count(c):
        raise jobs.Wait("waiting: an exam is open")
    try:
        refreshed = journal.refresh_open_finals(c)
        r = check.run(c)
        rid = integrity.record_check(c, r)
    except Exception as ex:
        c.rollback()                         # the alert is kept although the run fails (the runner rolls back its own work)
        integrity.check_failed(c, ex)
        c.commit()
        raise
    return (f"run #{rid} · {r['status']} · finals refreshed {refreshed}"
            + "".join(f" · {k} {v['findings_total']}" for k, v in r["checks"].items() if v["status"] != "ok"))


def integrity_root(c) -> str:
    from ..modules.integrity import service as integrity
    return integrity.daily_root(c)


def integrity_alerts(c) -> str:
    from ..modules.integrity import service as integrity
    return integrity.escalate(c)


def audit_export(c) -> str:
    from ..modules.integrity import export
    from ..modules.integrity import service as integrity
    sunk = integrity.sink_roots(c)                  # a root whose act committed but whose line never went out (a crash)
    return export.run(c) + (f" · roots outside {sunk}" if sunk else "")


jobs.periodic("integrity.check", DAY, integrity_check, at=dt_time(3, 0))
jobs.periodic("integrity.root", DAY, integrity_root, at=dt_time(0, 10))
jobs.periodic("integrity.alerts", timedelta(hours=1), integrity_alerts)
jobs.periodic("audit.export", timedelta(seconds=30), audit_export)
from ..modules.integration import webhooks as _webhooks  # noqa: E402,F401  (Task 37: webhooks.send, attendance.barred)
from ..modules.exam import service as _exam  # noqa: E402,F401  registers exam.autosubmit (Task 26)
