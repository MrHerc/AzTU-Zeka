"""Task 50 (CW-30; decisions 3 to 6; SA-40, SA-41): the job classwork.remind.

Only a student of the assignment's audience at the moment of sending who still owes the work hears of it: one who handed
it in, whose enrolment ended, whose account is not active or whose group the assignment is not for hears nothing, nor
anyone of an archived or unpublished assignment. Each tier goes once per due time: a second run sends nothing, a job that
stood still for 30 hours sends one reminder, an extension plans the tiers again for its student only (a tier before it is
not sent: the student was just told). The text names the real due time; e-mail goes on the 24-hour tier only; the
deadline tier within the quiet hours stays in the portal. One run for 300 students keeps each write transaction within the
request guard (200 ms of CPU, 1 s). The old one-day block of reminders.sla is gone: nobody hears twice."""
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from tests.integration.classfix import assignment, build_class, enrol, q, run, uid
from tests.integration.pushfake import Browser
from zeka.core import clock
from zeka.legacy import periodic, store
from zeka.modules.classwork import service as classwork

REAL = clock.now


@pytest.fixture(scope="module")
def k(app_db):
    return build_class(app_db, "CW-601")


@pytest.fixture
def at(monkeypatch):
    """Put the clock at a local wall time (the job, the service and the server read it); back to the suite's after."""
    def set_(local: datetime) -> datetime:
        aware = local.replace(tzinfo=clock.zone()).astimezone(timezone.utc)
        monkeypatch.setattr(clock, "now", lambda: aware)
        return local
    yield set_
    monkeypatch.setattr(clock, "now", REAL)


def day(n: int, hour: int = 12, minute: int = 0) -> datetime:
    """``n`` days after the suite's today, at a local time."""
    return datetime.combine(store.now().date() + timedelta(days=n), datetime.min.time()).replace(hour=hour, minute=minute)


def due_of(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M")


def job(conn=None) -> str:
    c = conn or store.connect()
    try:
        return classwork.remind(c)
    finally:
        if conn is None:
            c.close()


def told(aid: int) -> dict[str, list[dict]]:
    """The deadline notifications of an assignment by student username, oldest first, with their texts in Azerbaijani."""
    out: dict[str, list[dict]] = {}
    for r in q("SELECT u.username, n.title, n.body, n.created_at FROM notifications n JOIN users u ON u.id = n.user_id "
               "WHERE n.kind = 'deadline' AND n.link = ? ORDER BY n.id", (f"/student/work/{aid}",)):
        out.setdefault(r["username"], []).append({"title": json.loads(r["title"])["az"], "body": json.loads(r["body"])["az"],
                                                  "en": json.loads(r["title"])["en"], "at": r["created_at"]})
    return out


def tiers(aid: int, username: str) -> dict[str, str | None]:
    return {r["tier"]: r["sent_at"] for r in q("SELECT tier, sent_at FROM classwork_reminders WHERE assignment_id=? AND student_id=?",
                                               (aid, uid(username)))}


def student_row(username: str, status: str = "active") -> int:
    g = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    return run("INSERT INTO users(username,full_name,role,title,group_id,status,student_no) VALUES(?,?,'student','',?,?,?)",
               (username, f"Tələbə {username}", g, status, username.upper()))


def test_only_students_of_the_audience_who_owe_the_work_hear_of_it(k, at):
    d0 = day(3)
    whole = assignment(k["lead"], k["course"], title="Bütün fənn", due_at=due_of(d0))
    own = assignment(k["ta"], k["course"], title="Yalnız İT-25-1", due_at=due_of(d0))
    assert whole["targets"] == [] and [t["group_id"] for t in own["targets"]] == [k["groups"][0]]
    assert k["s1"].post(f"/api/assignments/{whole['id']}/submit", {"text": "Hazırdır"}).status == 200
    student_row("cw601_left")
    enrol(k["course"], "cw601_left", end=(d0 - timedelta(days=4)).date().isoformat())
    student_row("cw601_off", status="inactive")
    enrol(k["course"], "cw601_off")
    at(d0 - timedelta(hours=48))
    assert job().startswith("reminders 3")
    assert set(told(whole["id"])) == {"s002", "s003"}, "the one who handed it in, an ended enrolment and an inactive account hear nothing"
    assert set(told(own["id"])) == {"aysel"}, "another group's students hear nothing of a seminar's work"
    assert job() == "reminders 0 · passed 0", "a second run sends nothing"
    at(d0 - timedelta(hours=48) + timedelta(minutes=5))
    assert job() == "reminders 0 · passed 0"
    # SA-41: the audience is read at each sending, never kept: an enrolment that ends after the first tier ends the reminders
    run("UPDATE enrollments SET end_date=? WHERE user_id=? AND course_id=?", ((d0 - timedelta(days=1)).date().isoformat(), uid("s003"), k["course"]))
    run("UPDATE assignments SET active=0 WHERE id=?", (own["id"],))
    at(d0 - timedelta(hours=24))
    job()
    assert [len(told(whole["id"])[u]) for u in ("s002", "s003")] == [2, 1] and len(told(own["id"])["aysel"]) == 1, "nor an archived one"
    run("UPDATE enrollments SET end_date=NULL WHERE user_id=? AND course_id=?", (uid("s003"), k["course"]))


def test_an_unpublished_assignment_reminds_nobody(k, at):
    d0 = day(8)
    a = assignment(k["lead"], k["course"], title="Qaralama", due_at=due_of(d0))
    run("UPDATE assignments SET published_at=NULL, publish_at=? WHERE id=?", (store.iso(d0), a["id"]))
    for hours in (48, 24, 2, 0):
        at(d0 - timedelta(hours=hours))
        job()
    assert told(a["id"]) == {} and not q("SELECT 1 FROM classwork_reminders WHERE assignment_id=?", (a["id"],))


@pytest.mark.parametrize("change", ["handed_in", "archived", "moved"])
def test_a_change_during_a_long_run_is_seen_by_its_later_batches(k, at, monkeypatch, change):
    d0 = day(10)
    a = assignment(k["lead"], k["course"], title=f"Uzun göndəriş {change}", due_at=due_of(d0))
    at(d0 - timedelta(hours=48))
    monkeypatch.setattr(classwork, "REMIND_BATCH", 1)
    real, heard = classwork.notify, []

    def notify(c, users, *args, **kw):
        if args[3] == f"/student/work/{a['id']}" and not heard:            # in the first batch's transaction
            heard.extend(users)
            if change == "handed_in":
                c.execute("INSERT INTO submissions(assignment_id, student_id, submitted_at) SELECT ?, user_id, ? FROM enrollments "
                          "WHERE course_id=? AND user_id<>?", (a["id"], store.iso(store.now()), k["course"], users[0]))
            elif change == "archived":
                c.execute("UPDATE assignments SET active=0 WHERE id=?", (a["id"],))
            else:
                c.execute("UPDATE assignments SET due_at=? WHERE id=?", (due_of(d0 + timedelta(days=5)), a["id"]))
        real(c, users, *args, **kw)
    monkeypatch.setattr(classwork, "notify", notify)
    job()
    assert len(heard) == 1 and [uid(u) for u in told(a["id"])] == heard, "only the first batch's student"
    run("UPDATE assignments SET active=0 WHERE id=?", (a["id"],))


def test_a_job_that_stood_still_for_30_hours_sends_one_reminder_each(k, at):
    d0 = day(13, 9)                              # due at 09:00: its 2-hour tier (07:00) is inside the quiet hours
    a = assignment(k["lead"], k["course"], title="Gecikmiş iş", due_at=due_of(d0))
    at(d0 - timedelta(hours=2, minutes=30))      # the job stood still since before the 48-hour tier
    job()
    got = told(a["id"])
    assert {u: len(v) for u, v in got.items()} == {"aysel": 1, "s002": 1, "s003": 1}, "no flood"
    assert tiers(a["id"], "s002") == {"48h": None, "24h": None, "2h": store.iso(d0 - timedelta(hours=2, minutes=30))}
    assert got["s002"][0]["title"] == f"Son tarix {d0:%d.%m.%Y %H:%M}: Gecikmiş iş", "the real due time, never the tier"
    assert got["s002"][0]["en"] == f"Due {d0:%d/%m/%Y %H:%M}: Gecikmiş iş"
    at(d0 - timedelta(hours=2))
    assert job() == "reminders 0 · passed 0"


def test_a_tier_moved_out_of_the_quiet_hours_goes_before_they_begin(k, at):
    """Each student's own quiet hours: the default 22:00-08:00 moves the 07:00 tier to the evening before; s003 turned
    theirs off and hears it at 07:00."""
    assert k["s3"].put("/api/me/notifications", {"quiet": None}).status == 200
    d0 = day(18, 9)
    a = assignment(k["lead"], k["course"], title="Səhər son tarixi", due_at=due_of(d0))
    evening = (d0 - timedelta(days=1)).replace(hour=21, minute=55)
    for t in (d0 - timedelta(hours=48), d0 - timedelta(hours=24)):
        at(t)
        job()
    at(evening - timedelta(minutes=10))
    assert job() == "reminders 0 · passed 0", "not before LEAD"
    at(evening)
    job()
    assert [len(told(a["id"]).get(u, [])) for u in ("aysel", "s002", "s003")] == [3, 3, 2]
    assert tiers(a["id"], "aysel")["2h"] == store.iso(evening), "the 07:00 tier went at 21:55 the evening before"
    at(d0 - timedelta(hours=2))
    assert job() == "reminders 1 · passed 0", "not again at 07:00 but to the one without quiet hours"
    assert tiers(a["id"], "s003")["2h"] == store.iso(d0 - timedelta(hours=2))
    run("UPDATE users SET prefs='{}' WHERE id=?", (uid("s003"),))


def test_an_extension_plans_the_tiers_again_for_its_student_only(k, at):
    d0, d1 = day(23), day(24)
    a = assignment(k["lead"], k["course"], title="Uzadılan iş", due_at=due_of(d0))
    at(d0 - timedelta(hours=24))
    job()
    assert {u: len(v) for u, v in told(a["id"]).items()} == {"aysel": 1, "s002": 1, "s003": 1}
    at(d0 - timedelta(hours=23))
    c = store.connect()
    try:
        status, _ = classwork.extend(c, {"id": uid("rauf"), "role": "teacher"}, a["id"], {"student_id": uid("s002"), "due_at": due_of(d1)})
        c.commit()
    finally:
        c.close()
    assert status == "ok"
    at(d0 - timedelta(hours=22, minutes=55))
    assert job() == "reminders 0 · passed 1", "the new 48-hour tier fell before the extension: not sent, the student was just told"
    at(d0 - timedelta(hours=2))
    job()
    got = told(a["id"])
    assert [len(got[u]) for u in ("aysel", "s002", "s003")] == [2, 1, 2], "the extension moved one student's tiers only"
    at(d1 - timedelta(hours=24))
    job()
    got = told(a["id"])
    assert len(got["s002"]) == 2 and got["s002"][1]["title"] == f"Son tarix {d1:%d.%m.%Y %H:%M}: Uzadılan iş"
    assert tiers(a["id"], "s002") == {"48h": None, "24h": store.iso(d1 - timedelta(hours=24))}, "the rows follow the new due time"
    at(d1)
    job()
    assert len(told(a["id"])["s002"]) == 3 and told(a["id"])["s002"][2]["title"] == "Son tarix keçdi: Uzadılan iş"


def test_the_channels_e_mail_on_the_24_hour_tier_and_the_quiet_deadline_in_the_portal_only(k, at, monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")
    me = uid("s002")
    run("UPDATE users SET email='s002@aztu.test', prefs='{}' WHERE id=?", (me,))
    assert k["s2"].post("/api/push/subscribe", Browser().json()).status == 200
    d0 = day(28, 23)                             # due at 23:00: inside the default quiet hours (22:00-08:00)
    a = assignment(k["lead"], k["course"], title="Gecə son tarixi", due_at=due_of(d0))
    link = f"/student/work/{a['id']}"
    seen = []
    evening = d0.replace(hour=21, minute=55)          # the 48- and 24-hour tiers (23:00) move to 22:00 and go at 21:55
    for t in (evening - timedelta(days=2), evening - timedelta(days=1), d0 - timedelta(hours=2), d0):
        at(t)
        run("DELETE FROM outbox")
        run("DELETE FROM push_outbox")
        job()
        mail = q("SELECT params FROM outbox WHERE user_id=? AND kind='deadline'", (me,))
        push = q("SELECT payload, expires_at FROM push_outbox WHERE user_id=? AND kind='deadline'", (me,))
        seen.append((len(mail), len(push)))
        if mail:
            assert json.loads(mail[0]["params"])["link"] == link
        if push:
            assert json.loads(push[0]["payload"])["l"] == link
            assert push[0]["expires_at"] <= (d0.replace(tzinfo=clock.zone()).astimezone(timezone.utc)
                                             + timedelta(hours=6)).isoformat(timespec="seconds"), "worth nothing after the due time"
    assert seen == [(0, 1), (1, 1), (0, 1), (0, 0)], "48h push; 24h push and e-mail; 2h push; the deadline at 23:00 in the portal only"
    assert len(told(a["id"])["s002"]) == 4


def test_the_old_one_day_reminder_is_gone(k, at):
    d0 = day(33)
    a = assignment(k["lead"], k["course"], title="Bir dəfə", due_at=due_of(d0))
    at(d0 - timedelta(hours=20))
    c = store.connect()
    try:
        periodic.reminders_sla(c)
        c.commit()
    finally:
        c.close()
    assert not q("SELECT 1 FROM notifications WHERE link=? AND kind IN ('assignment','deadline') AND title LIKE '%sabahdır%'",
                 (f"/student/work/{a['id']}",))
    assert not q("SELECT 1 FROM reminders_sent WHERE kind='assignment'")
    job()
    assert {u: len(v) for u, v in told(a["id"]).items()} == {"aysel": 1, "s002": 1, "s003": 1}, "classwork.remind alone, once"


class Timed:
    """A connection that measures each write transaction as ZEKA_TX_GUARD measures a request's: the thread's CPU time and
    the wall time from its first write to its commit."""

    def __init__(self, c):
        self.c, self.spans, self.start = c, [], None

    def _note(self, was):
        if not was and self.c.in_transaction and self.start is None:
            self.start = (time.thread_time(), time.monotonic())

    def execute(self, *a):
        was = self.c.in_transaction
        r = self.c.execute(*a)
        self._note(was)
        return r

    def executemany(self, *a):
        was = self.c.in_transaction
        r = self.c.executemany(*a)
        self._note(was)
        return r

    def commit(self):
        if self.start:
            self.spans.append((time.thread_time() - self.start[0], time.monotonic() - self.start[1]))
            self.start = None
        self.c.commit()

    def __getattr__(self, name):
        return getattr(self.c, name)


def test_one_run_for_300_students_keeps_each_transaction_short(app_db, at):
    stamp = store.iso(store.now())
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'CW-630', 'Böyük axın', ?, 5, department_id, term_id, 1, ?, ? FROM courses WHERE id=1", (uid("rauf"), stamp, stamp))
    g = q("SELECT group_id FROM users WHERE username='aysel'")[0]["group_id"]
    c = store.connect()
    try:
        c.executemany("INSERT INTO users(username,full_name,role,title,group_id,status,student_no) VALUES(?,?,'student','',?,'active',?)",
                      [(f"cw630_{i}", f"Axın tələbəsi {i}", g, f"CX{i:05d}") for i in range(300)])
        c.execute("INSERT INTO enrollments(user_id,course_id) SELECT id, ? FROM users WHERE username LIKE 'cw630_%'", (cid,))
        c.commit()
    finally:
        c.close()
    d0 = day(38)
    a = assignment(app_db.client("teacher"), cid, title="Axın işi", due_at=due_of(d0))
    at(d0 - timedelta(hours=24))
    c = Timed(store.connect())
    try:
        assert job(c).startswith("reminders 300")
        assert job(c) == "reminders 0 · passed 0"
    finally:
        c.c.close()
    assert c.spans and max(cpu for cpu, _ in c.spans) < 0.2 and max(wall for _, wall in c.spans) < 1.0, c.spans
    got = q("SELECT user_id, COUNT(*) n FROM notifications WHERE link=? AND kind='deadline' GROUP BY user_id", (f"/student/work/{a['id']}",))
    assert len(got) == 300 and {r["n"] for r in got} == {1}


def test_a_tier_before_the_publication_is_not_sent(k, at):
    """An assignment set 30 hours before its due time: the 48-hour tier fell before it was published (its students were
    just told of it), the 24-hour one goes in its turn."""
    now = store.now().replace(second=0, microsecond=0)
    d0 = now + timedelta(hours=30)
    a = assignment(k["lead"], k["course"], title="Tələsik iş", due_at=due_of(d0))
    at(now + timedelta(minutes=1))
    job()
    assert told(a["id"]) == {} and tiers(a["id"], "aysel") == {"48h": None}
    at(d0 - timedelta(hours=24))
    job()
    assert {u: len(v) for u, v in told(a["id"]).items()} == {"aysel": 1, "s002": 1, "s003": 1}
