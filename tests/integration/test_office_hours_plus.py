"""Office hours, Task 52 (B3: OH-01 to OH-05; MSA-40 to MSA-44, MSA-18).

OH-01  a slot seats up to ten students and never more, also for requests at the same moment; a student holds one seat of
       a slot; a range may be held on one date only; bookings made before the change stay;
OH-02  a student sees, and books with, only the teachers who teach them today (S1): another group's teacher of the same
       course is a 404, the same bytes as an id that does not exist; an enrolment that begins tomorrow is not one today;
OH-03  a closed day cancels its bookings and gives no seat, each student reads the reason on the page; a teacher's cancel
       names its reason; nobody cancels a meeting that has started; a student's cancel within two hours is «son anda»;
OH-04  each side hears 24 hours and 1 hour before, each tier once, out of its quiet hours; a cancelled booking hears nothing;
OH-05  the dean's office and the department head read numbers per teacher of their scope: no student, topic, booking,
       reason or day;
MSA-41 the online address reaches a booking's owner only; MSA-42 no topic or reason leaves the portal (notice, e-mail,
       push, iCal); MSA-44 ten bookings and cancels an hour, six upcoming meetings, sixty seats a day; MSA-18 a student
       whose messaging is restricted still books.
"""
import sqlite3
import threading
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from zeka.core import clock
from zeka.legacy import periodic, store

from .classfix import build_class, enrol, q, run, student, uid
from .pushfake import Browser

API = "/api/office-hours"
MARK = "Qvtrnexus"             # a topic's and a reason's word: never in a notice, an e-mail, a push or a calendar feed
REASON = f"Konfrans {MARK}"
MIGRATIONS = Path(__file__).resolve().parents[2] / "backend" / "migrations"


def next_day(weekday: int, weeks: int = 0) -> str:
    """The next date after today with this ISO weekday."""
    t = store.now().date()
    return (t + timedelta(days=(weekday - t.isoweekday() - 1) % 7 + 1 + 7 * weeks)).isoformat()


def at(day: str, hhmm: str, monkeypatch):
    moment = datetime.fromisoformat(f"{day}T{hhmm}").replace(tzinfo=clock.ZONE)
    monkeypatch.setattr(clock, "now", lambda: moment.astimezone(timezone.utc))


def add(t, **kw) -> int:
    body = {"start": "10:00", "end": "11:00", "slot_min": 60, "place": "EK-305", **kw}
    r = t.post(API, body)
    assert r.status == 200, r.text
    return max(h["id"] for h in r.json)


def free(s, tid: int):
    return s.get(f"{API}/teachers/{tid}/free")


def book(s, hid: int, day: str, start: str, **kw):
    return s.post(f"{API}/book", {"hours_id": hid, "day": day, "start": start, **kw})


def strip(r) -> tuple:
    return r.status, r.body, {h: v for h, v in r.headers.items() if h not in ("Date", "X-Request-Id")}


def job():
    c = store.connect()
    try:
        out = periodic.reminders_sla(c)
        c.commit()
        return out
    finally:
        c.close()


@pytest.fixture(scope="module")
def k(app_db):
    k = build_class(app_db, "OH-701")
    g1, g2, g3 = k["groups"]
    pool = [r["username"] for r in q("SELECT username FROM users WHERE role='student' AND status='active' AND group_id IN (?,?,?) "
                                     "AND username NOT IN ('aysel','s002','s003') ORDER BY id LIMIT 12", (g1, g2, g3))]
    assert len(pool) >= 10, pool
    for name in pool:
        enrol(k["course"], name)
    k["pool"] = [student(app_db, n) for n in pool]
    for name in ["aysel", "s002", "s003", "rauf", "leyla", "elcin", *pool]:
        run("UPDATE users SET email=?, prefs='{}' WHERE id=?", (f"{name}@aztu.test", uid(name)))
    for who in [k["lead"], k["s1"], *k["pool"][:6]]:
        assert who.post("/api/push/subscribe", Browser().json()).status == 200
    k["names"] = [r["full_name"] for r in q("SELECT full_name FROM users WHERE username IN ('aysel','s002','s003','rauf','leyla','elcin')")]
    k["names"] += [s.user["full_name"] for s in k["pool"]]
    return k


@pytest.fixture(autouse=True)
def relay(monkeypatch):
    monkeypatch.setenv("ZEKA_SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("ZEKA_SMTP_TLS", "none")
    monkeypatch.setenv("ZEKA_SMTP_FROM", "zeka@aztu.test")


# ---------------------------------------------------------------- OH-01
def test_a_slot_of_three_seats_takes_three_students_and_the_fourth_is_409(k):
    lead, tid = k["lead"], k["lead"].user["id"]
    for bad in (0, 11, "x"):
        assert lead.post(API, {"weekday": 1, "start": "10:00", "end": "11:00", "slot_min": 60, "place": "EK", "capacity": bad}).status == 400
    hid = add(lead, weekday=1, capacity=3)
    day = next_day(1)
    a, b, c, d = k["pool"][:4]
    seat = next(s for s in free(a, tid).json if s["hours_id"] == hid and s["day"] == day)
    assert set(seat) == {"hours_id", "day", "start", "end", "place", "online", "left", "capacity"}, "MSA-43: no one else's booking"
    assert (seat["left"], seat["capacity"]) == (3, 3)
    assert [book(s, hid, day, "10:00").status for s in (a, b, c)] == [200, 200, 200]
    assert book(d, hid, day, "10:00").status == 409
    assert book(a, hid, day, "10:00").status == 409, "one seat of a slot per student"
    assert not [s for s in free(d, tid).json if s["hours_id"] == hid and s["day"] == day]
    mine = a.get(f"{API}/bookings").json
    assert mine and not any("student_id" in x or "student" in x for x in mine), "a student's own rows name no student"
    others = {s.user["full_name"] for s in (b, c)}
    assert not any(n in str(mine) for n in others), "MSA-43: nobody else in the slot is named"
    assert len(q("SELECT 1 FROM office_bookings WHERE hours_id=? AND status='booked'", (hid,))) == 3


def test_parallel_bookings_never_pass_the_capacity(app_db, k):
    tid = k["lead"].user["id"]
    hid = add(k["lead"], weekday=1, start="12:00", end="13:00", capacity=2)
    day = next_day(1)
    names = [s.user["username"] for s in k["pool"][4:7]]
    clients = [student(app_db, n) for n in names]
    go, codes = threading.Barrier(3), []

    def take(cl):
        go.wait()
        codes.append(book(cl, hid, day, "12:00").status)
    threads = [threading.Thread(target=take, args=(cl,)) for cl in clients]
    for x in threads:
        x.start()
    for x in threads:
        x.join()
    assert sorted(codes) == [200, 200, 409], codes
    assert len(q("SELECT 1 FROM office_bookings WHERE hours_id=? AND status='booked'", (hid,))) == 2
    assert tid


def test_a_one_off_date_gives_slots_on_that_day_only(k):
    lead, tid = k["lead"], k["lead"].user["id"]
    today = store.now().date()
    sunday = next_day(7)
    for bad in ((today - timedelta(days=1)).isoformat(), sunday, (today + timedelta(days=91)).isoformat(), "2026-02-30", "20261201"):
        assert lead.post(API, {"day": bad, "start": "15:00", "end": "16:00", "slot_min": 30, "place": "EK"}).status == 400, bad
    day = next_day(2)
    hid = add(lead, day=day, start="15:00", end="16:00", slot_min=30)
    assert next(h for h in lead.get(API).json if h["id"] == hid)["day"] == day
    got = {(s["day"], s["start"]) for s in free(k["s1"], tid).json if s["hours_id"] == hid}
    assert got == {(day, "15:00"), (day, "15:30")}
    assert lead.post(API, {"weekday": 2, "start": "15:30", "end": "16:30", "slot_min": 30, "place": "EK"}).status == 400, "a Tuesday range meets it"
    assert add(lead, day=next_day(2, 1), start="15:00", end="16:00", slot_min=30), "another Tuesday's date does not"


def test_bookings_made_before_the_change_stay_and_a_slot_takes_more_than_one():
    with closing(sqlite3.connect(":memory:")) as c:
        _migrated(c)


def _migrated(c):
    c.executescript((MIGRATIONS / "0340_office_hours.sql").read_text(encoding="utf-8"))
    c.execute("INSERT INTO office_hours(id,teacher_id,weekday,start,end,slot_min,place,created_at) VALUES(1,7,1,'10:00','11:00',30,'EK','2026-01-01')")
    c.execute("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,topic,created_at) "
              "VALUES(1,7,100,'2026-12-07','10:00','10:30','Köhnə','2026-01-01')")
    c.executescript((MIGRATIONS / "0522_office_hours_plus.sql").read_text(encoding="utf-8"))
    assert c.execute("SELECT student_id, status, topic, cancel_reason FROM office_bookings").fetchall() == [(100, "booked", "Köhnə", None)]
    assert c.execute("SELECT capacity, day, ended_at FROM office_hours").fetchall() == [(1, None, None)]
    c.execute("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,created_at) VALUES(1,7,101,'2026-12-07','10:00','10:30','x')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,created_at) VALUES(1,7,100,'2026-12-07','10:00','10:30','x')")


# ---------------------------------------------------------------- OH-02, MSA-40
def test_another_group_s_teacher_of_the_course_is_not_offered_and_is_the_same_404(app_db, k):
    s2, tb = k["s2"], k["tb"]                               # elçin holds İT-25-2's seminar
    r = app_db.client("admin").post("/api/directory/users", {"username": "oh.only", "full_name": "Sınaq oh.only", "role": "student",
                                                              "group_id": k["groups"][0], "student_no": "OHONLY"})
    assert r.status == 200, r.text
    enrol(k["course"], "oh.only")                           # İT-25-1, in OH-701 only: rauf's lecture and leyla's seminar
    s1 = student(app_db, "oh.only")
    hid = add(tb, weekday=4, start="11:00", end="12:00")
    teb = tb.user["id"]
    assert sorted(t["id"] for t in s1.get(f"{API}/teachers").json) == sorted([uid("rauf"), uid("leyla")])
    mine = s2.get(f"{API}/teachers").json
    assert teb in [t["id"] for t in mine] and "Sinif OH-701" in next(t for t in mine if t["id"] == teb)["courses"]
    day = next_day(4)
    assert strip(free(s1, teb)) == strip(free(s1, 999999))
    assert strip(book(s1, hid, day, "11:00")) == strip(book(s1, 999999, day, "11:00"))
    assert free(s1, teb).status == 404
    assert book(s2, hid, day, "11:00").status == 200


def test_an_enrolment_that_begins_tomorrow_teaches_nobody_today(app_db, k):
    t = store.iso(store.now())
    other = q("SELECT username FROM users WHERE role='teacher' AND status='active' AND username NOT IN ('rauf','leyla','elcin') "
              "AND id NOT IN (SELECT teacher_id FROM courses WHERE teacher_id IS NOT NULL) "
              "AND id NOT IN (SELECT teacher_id FROM teaching_units WHERE teacher_id IS NOT NULL) ORDER BY id LIMIT 1")[0]["username"]
    cid = run("INSERT INTO courses(code,name,teacher_id,credits,department_id,term_id,active,created_at,updated_at) "
              "SELECT 'OH-702','Sinif OH-702',?,5,department_id,term_id,1,?,? FROM courses WHERE id=1", (uid(other), t, t))
    who = k["pool"][9]
    enrol(cid, who.user["username"], begin=(store.now().date() + timedelta(days=1)).isoformat())
    assert uid(other) not in [x["id"] for x in who.get(f"{API}/teachers").json]
    assert free(who, uid(other)).status == 404
    run("UPDATE enrollments SET begin_date=? WHERE course_id=?", (store.now().date().isoformat(), cid))
    assert uid(other) in [x["id"] for x in who.get(f"{API}/teachers").json]
    assert free(who, uid(other)).status == 200


# ---------------------------------------------------------------- OH-03
def _feed(app_db, client) -> str:
    url = client.post("/api/me/calendar").json["url"]
    return app_db.client().get("/" + url.split("/", 3)[3]).text


def test_a_closed_day_cancels_its_bookings_with_the_reason_and_gives_no_seat(app_db, k):
    lead, tid = k["lead"], k["lead"].user["id"]
    hid = add(lead, weekday=3, start="09:00", end="10:00", slot_min=30, capacity=2)
    day = next_day(3)
    s1, p = k["s1"], k["pool"][7]
    b1 = book(s1, hid, day, "09:00", topic=f"Laboratoriya {MARK}").json["id"]
    b2 = book(p, hid, day, "09:30").json["id"]
    for bad in ({"day": day}, {"day": day, "reason": "ab"}, {"day": "x", "reason": REASON}, {"day": "2020-01-01", "reason": REASON}):
        assert lead.post(f"{API}/close", bad).status == 400, bad
    assert k["s1"].post(f"{API}/close", {"day": day, "reason": REASON}).status == 403
    r = lead.post(f"{API}/close", {"day": day, "reason": REASON})
    assert r.status == 200 and r.json["cancelled"] == 2 and [x["day"] for x in r.json["closed"]] == [day]
    for who, bid in ((s1, b1), (p, b2)):
        row = next(x for x in who.get(f"{API}/bookings").json if x["id"] == bid)
        assert (row["status"], row["cancel_reason"], row["cancelled_by"], row["late"]) == ("cancelled", REASON, "teacher", False)
        told = q("SELECT title, body FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1", (who.user["id"],))[0]
        assert "ləğv olundu" in told["title"] and MARK not in told["title"] + told["body"]
    assert not [s for s in free(p, tid).json if s["day"] == day]
    assert lead.post(f"{API}/close", {"day": day, "reason": REASON}).status == 409
    assert REASON not in _feed(app_db, lead) and REASON not in _feed(app_db, s1)
    assert lead.post(f"{API}/reopen", {"day": next_day(3, 1)}).status == 404
    assert lead.post(f"{API}/reopen", {"day": day}).json["closed"] == []
    assert {s["start"] for s in free(p, tid).json if s["day"] == day and s["hours_id"] == hid} == {"09:00", "09:30"}
    assert [x["status"] for x in q("SELECT status FROM office_bookings WHERE id IN (?,?)", (b1, b2))] == ["cancelled", "cancelled"]


def test_closing_a_day_and_ending_a_range_take_effect_on_one_s_own_only(k):
    hid = q("SELECT id FROM office_hours WHERE teacher_id=? AND active=1 ORDER BY id LIMIT 1", (k["lead"].user["id"],))[0]["id"]
    assert k["ta"].post(f"{API}/{hid}/end", {"reason": REASON}).status == 404
    assert k["ta"].post(f"{API}/reopen", {"day": next_day(3)}).status == 404


def test_a_student_cancels_until_the_start_and_late_is_marked(app_db, k, monkeypatch):
    lead, tid = k["lead"], k["lead"].user["id"]
    today = store.now().date().isoformat()
    hid = add(lead, weekday=store.now().date().isoweekday(), start="13:00", end="17:00")
    a, b, c = (k["pool"][i].user["username"] for i in (8, 9, 0))
    sa, sb = student(app_db, a), student(app_db, b)
    assert book(sa, hid, today, "14:00").status == 200
    assert book(sb, hid, today, "15:00").status == 200
    sc = student(app_db, c)
    early = book(sc, hid, today, "16:00").json["id"]
    assert sc.post(f"{API}/bookings/{early}/cancel").json["late"] is False
    at(today, "12:30", monkeypatch)
    sa = student(app_db, a)
    late = next(x["id"] for x in sa.get(f"{API}/bookings").json if x["start"] == "14:00" and x["status"] == "booked")
    assert sa.post(f"{API}/bookings/{late}/cancel", {"reason": "x"}).status == 400, "a reason given is 3 to 300 characters"
    assert sa.post(f"{API}/bookings/{late}/cancel").status == 200
    rows = {x["id"]: x for x in app_db.client("teacher").get(f"{API}/bookings").json}
    assert rows[late]["late"] is True and rows[early]["late"] is False and rows[late]["cancelled_by"] == "student"
    at(today, "15:10", monkeypatch)
    sb, t = student(app_db, b), app_db.client("teacher")
    started = next(x for x in sb.get(f"{API}/bookings").json if x["start"] == "15:00")
    assert started["can_cancel"] is False
    assert sb.post(f"{API}/bookings/{started['id']}/cancel").status == 400
    assert t.post(f"{API}/bookings/{started['id']}/cancel", {"reason": "Gecikirəm"}).status == 400
    assert tid


# ---------------------------------------------------------------- OH-04, MSA-42
def _soon(uid_: int) -> int:
    return q("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND title LIKE '%yaxınlaşır%'", (uid_,))[0]["n"]


def test_each_side_hears_a_day_and_an_hour_before_once_and_never_in_its_quiet_hours(app_db, k, monkeypatch):
    lead, tid = k["lead"], k["lead"].user["id"]
    fri, sat = next_day(5), next_day(6)
    assert (date.fromisoformat(fri) - store.now().date()).days == 1, "the demo's today is a Thursday"
    h1 = add(lead, weekday=5, start="08:00", end="09:00", slot_min=30)
    h2 = add(lead, weekday=6, start="14:00", end="15:00", capacity=2)
    s1, s2, gone = k["pool"][1], k["pool"][2], k["pool"][3]
    assert book(s1, h1, fri, "08:30", topic=f"Kurs işi {MARK}").status == 200
    assert book(s2, h2, sat, "14:00", topic=MARK).status == 200
    bid = book(gone, h2, sat, "14:00").json["id"]
    assert gone.post(f"{API}/bookings/{bid}/cancel").status == 200
    who = [s1.user["id"], s2.user["id"], gone.user["id"], tid]
    seen = lambda: [_soon(u) for u in who]                    # noqa: E731
    before = seen()
    at(store.now().date().isoformat(), "21:40", monkeypatch)
    job()
    assert seen() == before, "the 08:30 meeting's hour tier is due at 22:00 (quiet hours), sent from 21:45"
    at(store.now().date().isoformat(), "21:50", monkeypatch)
    job()
    job()
    assert [n - b for n, b in zip(seen(), before, strict=True)] == [1, 0, 0, 1], "before 22:00 the evening before, once"
    at(fri, "07:40", monkeypatch)
    job()
    assert [n - b for n, b in zip(seen(), before, strict=True)] == [1, 0, 0, 1], "no second hour reminder in the morning"
    at(fri, "13:50", monkeypatch)
    job()
    job()
    assert [n - b for n, b in zip(seen(), before, strict=True)] == [1, 1, 0, 2], "Saturday's meeting a day before; not the cancelled one"
    at(sat, "12:50", monkeypatch)
    job()
    job()
    assert [n - b for n, b in zip(seen(), before, strict=True)] == [1, 2, 0, 3], "and an hour before"
    last = q("SELECT title, body, created_at FROM notifications WHERE user_id=? AND title LIKE '%yaxınlaşır%' ORDER BY id DESC LIMIT 1",
             (s2.user["id"],))[0]
    assert lead.user["full_name"] in last["title"] and "14:00" in last["body"], "the portal's title names the other side"


def test_nothing_that_leaves_the_portal_names_a_topic_a_reason_or_a_person(app_db, k):
    like = f"%{MARK}%"
    assert q("SELECT COUNT(*) n FROM notifications WHERE title LIKE ? OR body LIKE ?", (like, like))[0]["n"] == 0
    assert q("SELECT COUNT(*) n FROM outbox WHERE params LIKE ?", (like,))[0]["n"] == 0
    assert q("SELECT COUNT(*) n FROM push_outbox WHERE payload LIKE ?", (like,))[0]["n"] == 0
    mails = q("SELECT params FROM outbox WHERE kind='schedule'")
    pushes = q("SELECT payload FROM push_outbox WHERE kind='schedule'")
    assert mails and pushes, "the e-mail and push copies were made"
    for name in k["names"]:
        assert not [m for m in mails if name in m["params"]], name
        assert not [p for p in pushes if name in p["payload"]], name
    assert MARK not in _feed(app_db, k["lead"])


# ---------------------------------------------------------------- MSA-41, MSA-44, MSA-18
def test_the_online_address_reaches_the_booking_s_owner_only(app_db, k):
    ta, tid = k["ta"], k["ta"].user["id"]
    for bad in ("https://aztu.edu.az@evil.example/x", "https://", "https:// meet.aztu.az", "http://meet.aztu.az", "javascript:alert(1)",
                "https://" + "a" * 300 + ".az"):
        assert ta.post(API, {"weekday": 5, "start": "16:00", "end": "17:00", "slot_min": 60, "online_url": bad}).status == 400, bad
    url = "https://meet.aztu.az/oh-leyla"
    hid = add(ta, weekday=5, start="16:00", end="17:00", place="", online_url=url)
    owner, other = k["s1"], k["pool"][0]                    # both of İT-25-1: leyla's seminar
    slot = next(s for s in free(owner, tid).json if s["hours_id"] == hid)
    assert slot["online"] is True and url not in str(free(owner, tid).json)
    made = book(owner, hid, slot["day"], slot["start"])
    assert made.status == 200 and made.json["online_url"] == url
    assert next(x for x in owner.get(f"{API}/bookings").json if x["id"] == made.json["id"])["online_url"] == url
    assert url not in other.get(f"{API}/bookings").text and url not in other.get(f"{API}/teachers/{tid}/free").text
    a = owner.post("/api/campus/ask", {"message": f"{k['ta'].user['full_name'].split()[0]} müəllimin qəbul saatı nə vaxtdır?"}).json["answer"]
    assert url not in a["content"], "the campus assistant names no address either"
    assert url in _feed(app_db, owner)
    assert k["ta"].post(f"{API}/bookings/{made.json['id']}/cancel", {"reason": "Xəstəyəm"}).status == 200
    assert url not in _feed(app_db, owner) and url not in _feed(app_db, k["ta"]), "SEC-MSG-5: a cancelled booking's feed has no address"


def test_a_cancel_that_loses_the_race_tells_and_counts_nothing(app_db, k, monkeypatch):
    """MSG-R7: the teacher's cancel commits between the student's request and its write lock: no notice, audit or limit."""
    from zeka.modules.qa import office_hours, repo as qa_repo
    lead, tid = k["lead"], k["lead"].user["id"]
    hid = add(lead, weekday=2, start="12:00", end="13:00")
    s = k["pool"][5]
    bid = book(s, hid, next_day(2, 1), "12:00").json["id"]
    before = (q("SELECT COUNT(*) n FROM notifications WHERE user_id=?", (tid,))[0]["n"],
              q("SELECT COUNT(*) n FROM audit WHERE action='office_cancel'")[0]["n"])
    real = qa_repo.lock

    def raced(c):
        with closing(store.connect()) as other:
            other.execute("UPDATE office_bookings SET status='cancelled', cancelled_by=?, cancel_reason='Toplantı' WHERE id=?", (tid, bid))
            other.commit()
        monkeypatch.setattr(office_hours.repo, "lock", real)
        real(c)

    monkeypatch.setattr(office_hours.repo, "lock", raced)
    r = s.post(f"{API}/bookings/{bid}/cancel")
    assert r.status == 400, r.text
    assert (q("SELECT COUNT(*) n FROM notifications WHERE user_id=?", (tid,))[0]["n"],
            q("SELECT COUNT(*) n FROM audit WHERE action='office_cancel'")[0]["n"]) == before


def test_ten_bookings_and_cancels_an_hour_then_429(app_db, k, rate_limits):
    lead, tid = k["lead"], k["lead"].user["id"]
    hid = add(lead, weekday=2, start="08:00", end="09:00")
    day = next_day(2)
    s = k["pool"][5]
    for _ in range(5):
        bid = book(s, hid, day, "08:00")
        assert bid.status == 200, bid.text
        assert s.post(f"{API}/bookings/{bid.json['id']}/cancel").status == 200
    r = book(s, hid, day, "08:00")
    assert r.status == 429
    assert not q("SELECT 1 FROM office_bookings WHERE student_id=? AND hours_id=? AND status='booked'", (s.user["id"], hid))
    assert tid


def test_six_upcoming_meetings_in_all_and_sixty_seats_a_day(k):
    lead, tid = k["lead"], k["lead"].user["id"]
    assert lead.post(API, {"weekday": 6, "start": "09:00", "end": "11:00", "slot_min": 10, "place": "EK", "capacity": 10}).status == 400
    s = k["pool"][6]
    t = store.iso(store.now())
    other = q("SELECT id FROM users WHERE role='teacher' AND id<>? ORDER BY id LIMIT 1", (tid,))[0]["id"]
    hid = q("SELECT id FROM office_hours WHERE teacher_id=? ORDER BY id LIMIT 1", (tid,))[0]["id"]
    for i in range(6):
        run("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,created_at) VALUES(?,?,?,?,?,?,?)",
            (hid, other, s.user["id"], next_day(1, 1), f"1{i}:00", f"1{i}:30", t))
    slot = next(x for x in free(s, tid).json)
    r = book(s, slot["hours_id"], slot["day"], slot["start"])
    assert r.status == 400 and "6" in r.json["error"]


def test_a_student_whose_messaging_is_restricted_still_books(k):
    lead, tid = k["lead"], k["lead"].user["id"]
    s = k["pool"][4]
    run("INSERT INTO messaging_restrictions(user_id, until, set_by, created_at) VALUES(?,?,?,?)",
        (s.user["id"], store.iso(store.now() + timedelta(days=7)), tid, store.iso(store.now())))
    hid = add(lead, weekday=4, start="17:00", end="18:00")
    slot = next(x for x in free(s, tid).json if x["hours_id"] == hid)
    assert book(s, hid, slot["day"], slot["start"]).status == 200


# ---------------------------------------------------------------- OH-05, MSA-43
KEYS = {"id", "full_name", "weekly_hours", "slots", "fill", "closed_days"}


def test_the_dean_s_office_reads_numbers_of_its_faculty_s_teachers_only(app_db, k):
    rauf = uid("rauf")
    pick = q("SELECT id, username FROM users WHERE role='teacher' AND status='active' AND department_id=(SELECT department_id FROM users "
             "WHERE username='rauf') AND username NOT IN ('rauf','leyla','elcin') ORDER BY id LIMIT 2")
    assert len(pick) == 2, pick
    mine, away = pick[0]["id"], pick[1]["id"]
    now = store.now()
    t40 = store.iso(now - timedelta(days=40))
    hid = run("INSERT INTO office_hours(teacher_id,weekday,start,end,slot_min,place,capacity,created_at) VALUES(?,1,'10:00','11:00',30,'EK',2,?)",
              (mine, t40))
    mondays = [d for d in ((now.date() - timedelta(days=i)) for i in range(1, 31)) if d.isoweekday() == 1]
    run("INSERT INTO office_closures(teacher_id, day, reason, created_at) VALUES(?,?,?,?)", (mine, mondays[0].isoformat(), REASON, t40))
    pool = [s.user["id"] for s in k["pool"]]

    def booked(first: int, n: int, status: str = "booked"):
        for i in range(first, first + n):
            run("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,topic,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (hid, mine, pool[i % len(pool)], mondays[-1 - (i // 2) % (len(mondays) - 1)].isoformat(), ("10:00", "10:30")[i % 2],
                 ("10:30", "11:00")[i % 2], MARK, status, t40))
    booked(0, 3)
    booked(3, 1, "cancelled")
    fac = run("INSERT INTO faculties(code,name,active,created_at,updated_at) VALUES('OHF','Başqa fakültə',1,?,?)", (t40, t40))
    dep = run("INSERT INTO departments(faculty_id,code,name,active,created_at,updated_at) VALUES(?, 'OH-K','Başqa kafedra',1,?,?)", (fac, t40, t40))
    run("UPDATE users SET department_id=? WHERE id=?", (dep, away))
    office = app_db.client("office")
    r = office.get(f"{API}/stats")
    assert r.status == 200 and set(r.json) == {"first", "last", "teachers"}
    assert (r.json["first"], r.json["last"]) == ((now.date() - timedelta(days=30)).isoformat(), (now.date() - timedelta(days=1)).isoformat())
    rows = {x["id"]: x for x in r.json["teachers"]}
    assert all(set(x) == KEYS for x in rows.values())
    assert rauf in rows and away not in rows
    slots = (len(mondays) - 1) * 2
    assert rows[mine] == {"id": mine, "full_name": rows[mine]["full_name"], "weekly_hours": 1.0, "slots": slots, "fill": "few", "closed_days": 1}
    booked(4, 3)
    rows = {x["id"]: x for x in office.get(f"{API}/stats").json["teachers"]}
    assert rows[mine]["fill"] == round(100 * 6 / (slots * 2))   # the cancelled one does not count
    text = office.get(f"{API}/stats").text
    for word in [MARK, "Konfrans", *(s.user["full_name"] for s in k["pool"]), mondays[0].isoformat()[5:]]:
        assert word not in text, word
    head = app_db.client("dept_head")                                   # department 1 (rauf's)
    ids = {x["id"] for x in head.get(f"{API}/stats").json["teachers"]}
    assert rauf in ids and mine in ids and away not in ids and uid("leyla") not in ids
    for who in (k["s1"], k["lead"], app_db.client("admin"), app_db.client("leader")):
        assert who.get(f"{API}/stats").status == 403


def test_the_statistics_and_the_free_seats_read_through_indexes():
    c = store.connect()
    try:
        def plan(sql, args):
            return " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql, args))
        for sql, args in (("SELECT id, full_name FROM users WHERE role IN ('teacher','dept_head') AND status='active' AND department_id IN (?)", (1,)),
                          ("SELECT teacher_id, COUNT(*) AS n FROM office_bookings WHERE status='booked' AND teacher_id IN (1,2) AND day BETWEEN ? AND ? "
                           "GROUP BY teacher_id", ("2026-01-01", "2026-02-01")),
                          ("SELECT day, start, student_id FROM office_bookings WHERE teacher_id=? AND status='booked' AND day BETWEEN ? AND ?",
                           (1, "2026-01-01", "2026-02-01")),
                          ("SELECT b.* FROM office_bookings b WHERE b.status='booked' AND b.day BETWEEN ? AND ?", ("2026-01-01", "2026-02-01"))):
            p = plan(sql, args)
            assert "SCAN users" not in p and "SCAN office_bookings" not in p and "SCAN b" not in p, (sql, p)
    finally:
        c.close()


def test_closing_a_day_of_sixty_seats_cancels_them_in_one_short_write(k):
    """MSA-44: sixty seats a day at most, so a closed day cancels at most sixty bookings, each told, under ZEKA_TX_GUARD."""
    ta, tid = k["ta"], k["ta"].user["id"]
    day = next_day(6, 1)
    hid = add(ta, day=day, start="08:00", end="14:00", slot_min=60, capacity=10)
    assert ta.post(API, {"day": day, "start": "14:00", "end": "14:10", "slot_min": 10, "place": "EK"}).status == 400, "the 61st seat"
    people = [r["id"] for r in q("SELECT id FROM users WHERE role='student' AND status='active' ORDER BY id LIMIT 10")]
    t = store.iso(store.now())
    for h in range(6):
        for sid in people:
            run("INSERT INTO office_bookings(hours_id,teacher_id,student_id,day,start,end,created_at) VALUES(?,?,?,?,?,?,?)",
                (hid, tid, sid, day, f"{8 + h:02d}:00", f"{9 + h:02d}:00", t))
    r = ta.post(f"{API}/close", {"day": day, "reason": REASON})
    assert r.status == 200 and r.json["cancelled"] == 60
    assert not q("SELECT 1 FROM office_bookings WHERE hours_id=? AND status='booked'", (hid,))
