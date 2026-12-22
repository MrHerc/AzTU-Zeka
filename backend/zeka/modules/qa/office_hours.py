"""Office hours (tasks/todo.md, Task 34; Task 52, B3: OH-01 to OH-05). A teacher's weekly ranges or one-off dates, cut
into slots of up to ten seats; the free seats a student sees two weeks ahead of the teachers who teach them today (S1:
``classwork.service.teachers_of``); a booking of one seat under the write lock; cancelling up to the start (a teacher
names the reason, a student's cancel within two hours is «son anda» to the teacher); a closed day cancels its
bookings; both calendars (the iCal feed); reminders 24 hours and 1 hour before, moved out of each side's quiet hours;
and the dean's office's and the department head's statistics, which name no student, topic or reason.

What leaves the portal names nobody's topic and no reason (MSA-42): a notice's text is the date and time; the in-app
title names the other side; the e-mail copy's title does not; a push says only its kind (``comms``)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ...core.i18n import Lit, S, T3, date3
from ...core.security import LIMITS
from ...legacy.store import audit, iso, notify, now
from ..classwork import service as classwork
from ..comms import service as comms
from . import domain, repo

TEACHERS = ("teacher", "dept_head")
LINK = "/office-hours"
STATS_DAYS = 30


def _today() -> date:
    return now().date()


def _hhmm() -> str:
    return now().strftime("%H:%M")


def _meeting(b: dict) -> datetime:
    return datetime.fromisoformat(f"{b['day']}T{b['start']}")


def _tell(c, uid: int, named: dict, plain: dict, b: dict):
    """One notice to one side (MSA-42): in the portal the title names the other side; the e-mail's title does not; the
    text is the meeting's date and time only; a push carries the kind's name (``schedule`` is not a lock-screen kind)."""
    when = date3(_meeting(b), time=True)
    notify(c, uid, "schedule", named, when, LINK, email=False, push_until=_meeting(b))
    comms.notify_email(c, [uid], "schedule", plain, when, LINK)


# ---------------------------------------------------------------- the teacher's ranges and closed days
def my_hours(c, user) -> list[dict]:
    return repo.hours_of(c, user["id"], _today().isoformat())


def add_hours(c, user, body) -> tuple[str, object]:
    v, problem = domain.hours_input(body, _today())
    if problem:
        return "invalid", problem
    repo.lock(c)
    ranges = repo.hours_of(c, user["id"], _today().isoformat())
    if domain.overlaps(v, ranges):
        return "invalid", T3("Bu aralıq mövcud qəbul saatınızla üst-üstə düşür")
    if domain.busiest_day(v, ranges) > domain.MAX_SEATS_DAY:
        return "invalid", T3("Bir gündə ən çox {n} görüş yeri təklif etmək olar", n=domain.MAX_SEATS_DAY)
    hid = repo.add_hours(c, user["id"], v, iso(now()))
    audit(c, user["id"], "office_hours_add", "office_hours", f"#{hid} {v['day'] or v['weekday']} {v['start']}-{v['end']} x{v['capacity']}")
    return "ok", my_hours(c, user)


def drop_hours(c, user, hid: int, body) -> tuple[str, object]:
    """The range ends; its bookings not started yet are cancelled with the teacher's reason and each student is told."""
    h = repo.hours(c, hid)
    if not h or h["teacher_id"] != user["id"] or not h["active"]:
        return "missing", None
    repo.lock(c)
    future = repo.future_bookings_of_hours(c, hid, _today().isoformat(), _hhmm())   # a meeting under way or past stays as it was
    reason, problem = domain.cancel_reason(body, required=bool(future))
    if problem:
        return "invalid", problem
    for b in future:
        _cancel(c, user, b, reason)
    repo.drop_hours(c, hid, iso(now()))
    audit(c, user["id"], "office_hours_drop", "office_hours", f"#{hid}")
    return "ok", my_hours(c, user)


def hours_of(c, teacher_id: int) -> list[dict]:
    """A teacher's active ranges as anyone who may see them reads them (the campus assistant): the online address is
    not among them (MSA-41)."""
    return [{k: h[k] for k in ("id", "weekday", "day", "start", "end", "slot_min", "place", "capacity")} | {"online": bool(h["online_url"])}
            for h in repo.hours_of(c, teacher_id, _today().isoformat())]


def with_hours(c, teacher_ids) -> set[int]:
    """Of these teachers, those with an active range today or later (Task 54: the planner's «Qəbul saatına yazıl»)."""
    return repo.with_hours(c, sorted(set(teacher_ids)), _today().isoformat()) if teacher_ids else set()


def closed(c, user) -> list[dict]:
    t = _today()
    return repo.closures(c, user["id"], t.isoformat(), (t + timedelta(days=domain.ONE_OFF_AHEAD_DAYS)).isoformat())


def close_day(c, user, body) -> tuple[str, object]:
    """OH-03: the day gives no free seat; its bookings not started yet are cancelled with the reason, which each student
    reads on the office-hours page (never in a notice). At most MAX_SEATS_DAY bookings (``busiest_day``)."""
    v, problem = domain.close_input(body, _today())
    if problem:
        return "invalid", problem
    repo.lock(c)
    if repo.closure(c, user["id"], v["day"]):
        return "taken", T3("Bu gün artıq bağlanıb")
    repo.close_day(c, user["id"], v["day"], v["reason"], iso(now()))
    gone = repo.bookings_on(c, user["id"], v["day"], _hhmm() if v["day"] == _today().isoformat() else None)
    for b in gone:
        _cancel(c, user, b, v["reason"])
    audit(c, user["id"], "office_day_close", "office_hours", f"{v['day']} · {len(gone)}")    # the reason stays out of the audit
    return "ok", {"closed": closed(c, user), "cancelled": len(gone)}


def reopen_day(c, user, body) -> tuple[str, object]:
    """A closed day gives free seats again; the bookings it cancelled stay cancelled."""
    day = body.text("day", 10)
    if not repo.reopen_day(c, user["id"], day):
        return "missing", None
    audit(c, user["id"], "office_day_reopen", "office_hours", day)
    return "ok", {"closed": closed(c, user)}


# ---------------------------------------------------------------- the student's side
def teachers(c, user) -> list[dict]:
    """The people who teach the student today (S1, OH-02), each once with their courses: [{id, full_name, courses}]."""
    out: dict[int, dict] = {}
    for t in classwork.teachers_of(c, user):
        out.setdefault(t["id"], {"id": t["id"], "full_name": t["full_name"], "courses": []})["courses"].append(t["course"])
    return sorted(out.values(), key=lambda x: (x["full_name"], x["id"]))


def _may_book_with(c, user, teacher_id: int) -> bool:
    return user["role"] == "student" and any(t["id"] == teacher_id for t in classwork.teachers_of(c, user))


def _free(c, user, teacher_id: int) -> list[dict]:
    t = _today()
    last = (t + timedelta(days=domain.BOOK_AHEAD_DAYS)).isoformat()
    taken, mine = repo.booked_slots(c, teacher_id, t.isoformat(), last, user["id"])
    shut = {r["day"] for r in repo.closures(c, teacher_id, t.isoformat(), last)}
    return domain.free_slots(repo.hours_of(c, teacher_id, t.isoformat()), taken, mine, shut, t, _hhmm())


def free(c, user, teacher_id: int) -> list[dict] | None:
    """The free seats of a teacher who teaches the student; None (404) for anyone else (MSA-40)."""
    return _free(c, user, teacher_id) if _may_book_with(c, user, teacher_id) else None


def book(c, user, body) -> tuple[str, object]:
    """('ok', booking) | ('missing') | ('taken', why) | ('invalid', why) | ('limit', why): a seat of a free slot now, for a
    teacher who teaches the student today. The order of the checks: the teacher and range (404), the slot (409), the
    student's caps (400), the limit (429)."""
    hid = body.integer("hours_id", lo=1) or 0
    day, start = body.text("day", 10), body.text("start", 5)
    topic = " ".join(body.text("topic", 400).split())[:300] or None
    h = repo.hours(c, hid)
    if not h or not h["active"] or not _may_book_with(c, user, h["teacher_id"]):
        return "missing", None
    repo.lock(c)                                         # the free seats and the caps are read under the write lock (TM-E9)
    slot = next((s for s in _free(c, user, h["teacher_id"]) if s["hours_id"] == h["id"] and s["day"] == day and s["start"] == start), None)
    if not slot:
        return "taken", T3("Bu vaxt artıq tutulub və ya keçib")
    if repo.open_bookings_with(c, user["id"], h["teacher_id"], _today().isoformat(), _hhmm()) >= domain.MAX_OPEN_PER_TEACHER:
        return "invalid", T3("Bu müəllimlə ən çox iki gələcək görüşünüz ola bilər")
    if repo.open_bookings(c, user["id"], _today().isoformat(), _hhmm()) >= domain.MAX_OPEN:
        return "invalid", T3("Ən çox {n} gələcək görüşünüz ola bilər", n=domain.MAX_OPEN)
    if not LIMITS["oh_book"].hit(f"u{user['id']}", conn=c):
        return "limit", T3("Çox sayda yazılış və ləğv. Bir az sonra yenidən cəhd edin.")
    try:
        bid = repo.add_booking(c, h, user["id"], day, start, slot["end"], topic, iso(now()))
    except sqlite3.IntegrityError:                       # the same student's second request for this slot
        return "taken", T3("Bu vaxt artıq tutulub və ya keçib")
    b = repo.booking(c, bid)
    _tell(c, h["teacher_id"], T3("{name} qəbul saatına yazıldı", name=Lit(user["full_name"])), T3("Qəbul saatına yazılış"), b)
    audit(c, user["id"], "office_book", "office_booking", f"#{bid} {day} {start}")
    return "ok", _view(b, user["id"])


def _cancel(c, user, b: dict, reason: str | None):
    repo.cancel_booking(c, b["id"], user["id"], iso(now()), reason)
    other = b["teacher_id"] if user["id"] == b["student_id"] else b["student_id"]
    _tell(c, other, T3("Qəbul saatı görüşü ləğv olundu: {name}", name=Lit(user["full_name"])), T3("Qəbul saatı görüşü ləğv olundu"), b)
    audit(c, user["id"], "office_cancel", "office_booking", f"#{b['id']} {b['day']} {b['start']}")


def cancel(c, user, bid: int, body) -> tuple[str, object]:
    """Either side cancels up to the start (OH-03); the teacher names the reason; a student's cancel counts toward their
    limit of bookings and cancels (MSA-44). The booking is read under the write lock (MSG-R7: a cancel of the other side
    or a closed day that commits first leaves nothing to cancel)."""
    repo.lock(c)
    b = repo.booking(c, bid)
    if not b or user["id"] not in (b["student_id"], b["teacher_id"]):
        return "missing", None
    if b["status"] != "booked" or _meeting(b) <= now().replace(second=0, microsecond=0):
        return "invalid", T3("Bu görüş artıq ləğv olunub və ya başlayıb")
    teacher = user["id"] == b["teacher_id"]
    reason, problem = domain.cancel_reason(body, required=teacher)
    if problem:
        return "invalid", problem
    if not teacher and not LIMITS["oh_book"].hit(f"u{user['id']}", conn=c):
        return "limit", T3("Çox sayda yazılış və ləğv. Bir az sonra yenidən cəhd edin.")
    _cancel(c, user, b, reason)
    return "ok", _view(repo.booking(c, bid), user["id"])


def _view(b: dict, uid: int) -> dict:
    """A booking as one of its two sides reads it (MSA-41, MSA-43): the online address only while it is booked; the topic
    and the reason to both sides; whether a student's cancel came late."""
    started = _meeting(b) <= now().replace(second=0, microsecond=0)
    student = b["student_id"] == uid
    out = {k: b.get(k) for k in ("id", "day", "start", "end", "status", "place", "topic", "cancel_reason")}
    out |= {"online_url": b.get("online_url") if b["status"] == "booked" else None,
            "cancelled_by": None if b["status"] != "cancelled" else ("student" if b.get("cancelled_by") == b["student_id"] else "teacher"),
            "late": domain.late_cancel(b), "can_cancel": b["status"] == "booked" and not started}
    if student:
        out |= {"teacher_id": b["teacher_id"], "teacher": b.get("teacher")}
    else:
        out |= {"student_id": b["student_id"], "student": b.get("student")}
    return out


def mine(c, user) -> list[dict]:
    t = _today()
    return [_view(b, user["id"]) for b in repo.bookings_for(c, user["id"], (t - timedelta(days=7)).isoformat(),
                                                            (t + timedelta(days=domain.BOOK_AHEAD_DAYS)).isoformat())]


def booked_of(c, user, first: str, last: str) -> list[dict]:
    """A person's booked meetings from ``first`` to ``last`` as their side reads them (Task 54: «Mənim həftəm»)."""
    return [_view(b, user["id"]) for b in repo.bookings_for(c, user["id"], first, last) if b["status"] == "booked"]


def calendar_events(c, uid: int, first: str, last: str) -> list[dict]:
    """The person's bookings in the shape of the iCal feed's lessons (a distinct UID per booking)."""
    out = []
    for b in repo.bookings_for(c, uid, first, last):
        own = b["student_id"] == uid
        # an external calendar service reads the feed: the teacher's events name no student and carry no topic (TM-E10);
        # neither side's carries a cancel's reason (MSA-42), nor a cancelled booking's online address (MSA-41)
        out.append({"id": b["id"], "uid": f"office-{b['id']}", "day": b["day"], "start": b["start"], "end": b["end"],
                    "status": "cancelled" if b["status"] == "cancelled" else "scheduled",
                    "course": S("Qəbul saatı: {name}", "az", name=b["teacher"]) if own else S("Qəbul saatı", "az"), "kind": "",
                    "room": b["place"] or (b["online_url"] if b["status"] == "booked" else "") or "",
                    "note": (b["topic"] or "") if own else ""})
    return out


# ---------------------------------------------------------------- the demo (Task 52, SC-03)
def seed_demo(c, spec: list[dict], at: datetime) -> None:
    """The demo teachers' weekly office hours (content/messaging.json), from ``store.seed_messaging`` only: no booking,
    no notice; a student books one in the demo."""
    for h in spec:
        tid = repo.user_id(c, h["teacher"])
        v = {"weekday": h["weekday"], "start": h["start"], "end": h["end"], "slot_min": h["slot_min"], "place": h.get("place"),
             "online_url": h.get("online_url"), "capacity": h["capacity"], "day": None}
        repo.add_hours(c, tid, v, iso(at))


# ---------------------------------------------------------------- reminders (OH-04)
def remind(c, once) -> int:
    """The periodic reminder (reminders.sla, every 15 minutes): each side of a booking hears 24 hours and 1 hour before the
    meeting, each tier once per side, moved earlier out of that side's quiet hours (``domain.remind_plan``); a cancelled
    booking hears nothing more. ``once(c, kind, id, threshold)`` records a tier."""
    t = now().replace(second=0, microsecond=0)
    horizon = t + domain.REMIND_TIERS[0][1] + timedelta(hours=24) + domain.REMIND_LEAD     # a tier moves at most a day earlier
    found = [b for b in repo.bookings_between(c, t.date().isoformat(), horizon.date().isoformat()) if t < _meeting(b) <= horizon]
    if not found:
        return 0
    quiet = comms.quiet_hours(c, sorted({u for b in found for u in (b["student_id"], b["teacher_id"])}))
    done = repo.reminders_of(c, [b["id"] for b in found])
    sent = 0
    for b in found:
        meeting, booked_at = _meeting(b), datetime.fromisoformat(b["created_at"][:19])
        for side, uid, other in (("s", b["student_id"], b["teacher"]), ("t", b["teacher_id"], b["student"])):
            settled = {k.split(":")[0] for k in done.get(b["id"], set()) if k.endswith(":" + side)}
            send, passed = domain.remind_plan(meeting, booked_at, quiet.get(uid), settled, t)
            for tier in passed:
                once(c, "office", b["id"], f"{tier}:{side}")
            if send and once(c, "office", b["id"], f"{send}:{side}"):
                _tell(c, uid, T3("Qəbul saatı görüşü yaxınlaşır: {name}", name=Lit(other)), T3("Qəbul saatı görüşü yaxınlaşır"), b)
                sent += 1
    return sent


# ---------------------------------------------------------------- statistics (OH-05)
def _staff(c, user) -> list[dict]:
    """The teachers whose office hours the caller oversees: a dean's office those of its faculties' departments (its
    grants); a department head those of the departments and courses its grants name (its own department without one)."""
    if user["role"] == "office":
        faculties = [g["scope_id"] for g in repo.grants(c, user["id"], "office") if g["scope_type"] == "faculty"]
        return repo.staff_in(c, repo.departments_of_faculties(c, faculties), [])
    gs = repo.grants(c, user["id"], "dept_head")
    deps = [g["scope_id"] for g in gs if g["scope_type"] == "department"]
    deps += repo.departments_of_faculties(c, [g["scope_id"] for g in gs if g["scope_type"] == "faculty"])
    courses = [g["scope_id"] for g in gs if g["scope_type"] == "course"]
    if not gs and user.get("department_id"):
        deps = [user["department_id"]]
    return repo.staff_in(c, deps, courses)


def stats(c, user) -> dict:
    """OH-05, MSA-43: per teacher in the caller's scope, the weekly hours offered now, the slots of the last 30 days, the
    share of their seats booked («few» below five bookings) and the days closed; no student, topic, booking, reason or
    day. A fixed number of queries, whatever the number of teachers."""
    people = _staff(c, user)
    ids = [p["id"] for p in people]
    t = _today()
    days = [t - timedelta(days=i) for i in range(STATS_DAYS, 0, -1)]
    first, last = days[0].isoformat(), days[-1].isoformat()
    ranges: dict[int, list[dict]] = {}
    for r in repo.ranges_of(c, ids):
        ranges.setdefault(r["teacher_id"], []).append(r)
    booked, shut = repo.booked_counts(c, ids, first, last), repo.closed_days(c, ids, first, last)
    out = []
    for p in people:
        mine = ranges.get(p["id"], [])
        slots, seats = domain.period_slots(mine, shut.get(p["id"], set()), days)
        out.append({"id": p["id"], "full_name": p["full_name"], "weekly_hours": domain.weekly_hours(mine), "slots": slots,
                    "fill": domain.fill(booked.get(p["id"], 0), seats), "closed_days": len(shut.get(p["id"], set()))})
    return {"first": first, "last": last, "teachers": out}
