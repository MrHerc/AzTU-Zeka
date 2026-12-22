"""Timetable rows, their conflicts, lessons made from them, cancelled and moved lessons, calendar feeds (Task 19)."""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, timedelta

from ...core import tenant
from ...core.web import HTTPError, an_id
from ...core.i18n import E, Lit, S_, T3
from ...legacy.store import audit, begin, iso, notify, now
from ..directory import domain as directory_rules
from ..directory import service as directory
from ..facilities import service as facilities
from . import domain, repo

FEED_PAST, FEED_AHEAD = 60, 200              # days of lessons a calendar feed carries


def _today() -> str:
    return now().date().isoformat()


def term(c, term_id: int | None) -> dict | None:
    return directory.get(c, "terms", term_id) if term_id else directory.current_term(c)


def _slot(r: dict, groups: dict[int, list[int]], idx: dict) -> dict:
    return {"id": r.get("id"), "weekday": r["weekday"], "start": r["start"], "end": r["end"], "weeks": r.get("weeks") or "all",
            "room": facilities.slot_room(idx, r.get("room")), "teacher_id": r.get("teacher_id"),
            "groups": [(g, r.get("subgroup")) for g in groups.get(r["unit_id"], [])] if r.get("unit_id") else []}


def _explain(c, found: list[dict], others: dict[int, dict]) -> list[dict]:
    names = repo.group_names(c, {g for x in found for g in x["groups"]})
    return [{"what": x["what"], "groups": [names.get(g, str(g)) for g in x["groups"]],
             **{k: others[x["id"]].get(k) for k in ("id", "course", "kind", "day", "start", "end", "room", "teacher")}} for x in found]


def row_clashes(c, cand: dict, term_id: int | None) -> list[dict]:
    """What a candidate row (weekday, start, end, weeks, room, unit_id, teacher_id, subgroup, id) clashes with in its term."""
    others = repo.term_rows(c, term_id, cand["weekday"])
    groups = repo.groups_of_units(c, sorted({r["unit_id"] for r in others if r["unit_id"]} | ({cand["unit_id"]} if cand["unit_id"] else set())))
    idx = facilities.room_index(c)
    found = domain.conflicts(_slot(cand, groups, idx), [_slot(o, groups, idx) for o in others])
    return _explain(c, found, {o["id"]: o for o in others})


def _week(day: str) -> tuple[int, int]:
    return date.fromisoformat(day).isocalendar()[:2]


def _unit_id(body) -> int | None:
    return an_id(body.get("unit_id"))


def create_row(c, user, body):
    """('ok', id) | ('invalid', reason) | ('conflict', clashes) | ('busy', None): the term's timetable is being published."""
    values, problem = domain.row_input(body)
    if not problem:
        problem = domain.times_problem(values["start"], values["end"])
    if problem:
        return "invalid", problem
    begin(c)
    u = repo.unit(c, _unit_id(body) or 0)
    if not u or not u["active"]:
        return "invalid", E("Tədris vahidi tapılmadı")
    if repo.publishing(c, u["term_id"]):
        return "busy", None
    cand = {**values, "id": None, "unit_id": u["id"], "teacher_id": u["teacher"], "subgroup": u["subgroup"]}
    clashes = row_clashes(c, cand, u["term_id"])
    if clashes:
        return "conflict", clashes
    room_id = facilities.room_of(facilities.room_index(c), values["room"])
    rid = repo.insert_row(c, {**values, "course_id": u["course_id"], "kind": domain.KIND_LABEL[u["kind"]], "room_id": room_id,
                              "unit_id": u["id"]}, iso(now()))
    audit(c, user["id"], "timetable_create", "timetable", f"{rid} · {u['course']} · {values['weekday']} {values['start']}")
    return "ok", rid


def update_row(c, user, rid: int, body):
    """('ok', None) | ('missing', None) | ('invalid', reason) | ('conflict', clashes). Future lessons nobody recorded
    follow the row, except a moved one, which keeps its own day and time; a substitute stays on the lesson of its week.
    The students are told once, unless only the academic hours changed."""
    begin(c)
    cur = repo.row_by_id(c, rid)
    if not cur or not cur["active"]:
        return "missing", None
    if repo.publishing(c, cur["term_id"]):
        return "busy", None
    values, problem = domain.row_input(body, partial=True)
    merged = {**cur, **values}
    problem = problem or domain.times_problem(merged["start"], merged["end"])
    if problem:
        return "invalid", problem
    clashes = row_clashes(c, merged, cur["term_id"])
    if clashes:
        return "conflict", clashes
    merged["room_id"] = facilities.room_of(facilities.room_index(c), merged["room"])
    changed = [k for k in ("weekday", "start", "end", "room", "weeks", "academic_hours") if merged[k] != cur[k]]
    if not changed:
        return "ok", None
    stamp = iso(now())
    repo.update_row(c, rid, merged, stamp)
    new = repo.row_by_id(c, rid)
    future = repo.future_lessons(c, rid, _today())
    moved = {x["id"] for x in future if (x["day"], x["start"]) != (x["slot_day"], x["slot_start"])}
    if {"weekday", "start", "weeks"} & set(changed):
        subs = {_week(x["slot_day"]): x["teacher_id"] for x in future if x["id"] not in moved and x["teacher_id"] != cur["teacher_id"]}
        repo.drop_lessons(c, [x["id"] for x in future if x["id"] not in moved])
        t = term(c, cur["term_id"])
        if t and cur["unit_id"]:
            make_lessons(c, [new], t, date.fromisoformat(_today()) + timedelta(days=1))
            for x in repo.future_lessons(c, rid, _today()):
                if x["id"] not in moved and _week(x["slot_day"]) in subs:
                    repo.set_lesson(c, x["id"], {"teacher_id": subs[_week(x["slot_day"])]}, stamp)
    else:
        for x in future:
            fields = {"academic_hours": new["academic_hours"]}
            if x["id"] not in moved:
                fields.update(end=new["end"], room=new["room"], room_id=new["room_id"])
            repo.set_lesson(c, x["id"], fields, stamp)
    if future and set(changed) - {"academic_hours"}:
        _tell(c, cur, _today(), T3("Dərs cədvəli dəyişdi: {course}", course=cur["course"]), "")
    audit(c, user["id"], "timetable_update", "timetable", f"{rid} · " + ", ".join(f"{k}: {cur[k]} → {merged[k]}" for k in changed))
    return "ok", None


def deactivate_row(c, user, rid: int) -> str:
    begin(c)
    cur = repo.row_by_id(c, rid)
    if not cur or not cur["active"]:
        return "missing"
    if repo.publishing(c, cur["term_id"]):
        return "busy"
    repo.deactivate_row(c, rid, iso(now()))
    if repo.drop_future_lessons(c, rid, _today()):
        _tell(c, cur, _today(), T3("Dərs cədvəldən çıxarıldı: {course}", course=cur["course"]), "")
    audit(c, user["id"], "timetable_deactivate", "timetable", f"{rid} · {cur['course']}")
    return "ok"


def add_imported_lesson(c, unit_id: int, day: str, start: str, end: str | None, hours: int | None, kind: str | None) -> int:
    """A lesson the old system held and Zəka's timetable has not: made with the record's day and start (Task 38). Without
    an end or hours it is one pair: 2 academic hours of 45 minutes."""
    hours = hours or 2
    if not end:
        m = min(int(start[:2]) * 60 + int(start[3:]) + 45 * hours, 23 * 60 + 59)
        end = f"{m // 60:02d}:{m % 60:02d}"
    return repo.add_imported_lesson(c, unit_id, day, start, end, hours, kind, iso(now()))


def lessons_of(c, user, first: str, last: str) -> list[dict]:
    """A person's lessons between two days: a student's groups' and units', anyone else's own teaching (Checkpoint E,
    SF-E10: a teacher acting in another role still has their lessons)."""
    if user["role"] == "student":
        return repo.student_lessons(c, user["id"], first, last)
    return repo.teacher_lessons(c, user["id"], first, last)


def term_rows(c, term_id: int | None) -> list[dict]:
    """A term's active rows; a row a builder version published carries ``from``, the version's effective date (Task 48):
    its lessons are never made before it."""
    rs = repo.term_rows(c, term_id)
    eff = repo.effective_of(c, sorted({r["version_id"] for r in rs if r.get("version_id")}))
    return [{**r, "from": eff[r["version_id"]]} if r.get("version_id") in eff else r for r in rs]


EXPORT_COLUMNS = ("group", "subgroup", "course_code", "course", "kind", "teacher", "room", "day", "pair", "start", "end", "weeks",
                  "effective_from")


def export_rows(c, term_id: int | None, version_id: int | None) -> list[dict]:
    """The timetable export (Task 48): a version's placements (draft or published) when ``version_id`` is given, else
    the rows in force of the term (the current one when None): published and hand-written. One line per group of the
    row (a row without a group: one line); day 1 = Monday; weeks in the canonical text (``domain.week_text``); the
    effective date of the version that published the row (none for a hand-written one). ValueError when there is no
    such version or term."""
    if version_id is not None:
        v = repo.version(c, version_id)
        if not v:
            raise ValueError(E("Cədvəl versiyası tapılmadı"))
        term_id = v["term_id"]
    t = term(c, term_id)
    if not t:
        raise ValueError(E("Semestr tapılmadı"))
    n, times = domain.term_weeks(t), tenant.load(c)["calendar"]["lesson_times"] or domain.DEFAULT_TIMES
    rooms = {r["id"]: r["code"] for r in repo.rooms(c)}
    if version_id is not None:
        pls = repo.placements(c, version_id)
        units = {u["id"]: u for u in repo.units_by_id(c, sorted({p["unit_id"] for p in pls}))}
        names = repo.user_names(c, sorted({u["teacher_id"] for u in units.values() if u["teacher_id"]}))
        items = []
        for p in pls:
            u = units.get(p["unit_id"]) or {}
            span = domain.pair_span(times, p["period"], p["duration"]) or ("", "")
            items.append({"unit_id": p["unit_id"], "subgroup": u.get("subgroup"), "course_code": u.get("course_code"), "course": u.get("course"),
                          "kind": u.get("kind"), "teacher": names.get(u.get("teacher_id") or 0), "room": rooms.get(p["room_id"]),
                          "day": p["weekday"], "pair": p["period"], "start": span[0], "end": span[1], "weeks": p["weeks"],
                          "effective_from": v["effective_from"]})
    else:
        items = [{"unit_id": r["unit_id"], "subgroup": r["subgroup"], "course_code": r["course_code"], "course": r["course"],
                  "kind": r["unit_kind"] or r["kind"], "teacher": r["teacher"], "room": rooms.get(r["room_id"]) or r["room"],
                  "day": r["weekday"], "pair": r["period"] or (domain.pairs_of(times, r["start"], r["end"]) or (None,))[0],
                  "start": r["start"], "end": r["end"], "weeks": r["weeks"] or "all", "effective_from": r.get("from")} for r in term_rows(c, t["id"])]
    groups = repo.groups_of_units(c, sorted({x["unit_id"] for x in items if x["unit_id"]}))
    gnames = {g: x["name"] for g, x in repo.groups_info(c, sorted({g for gs in groups.values() for g in gs})).items()}
    out = []
    for x in items:
        x["weeks"] = domain.week_text(domain.week_mask(x["weeks"], n), n)
        out += [{**x, "group": gnames.get(g, "")} for g in groups.get(x["unit_id"], [])] or [{**x, "group": ""}]
    return sorted(out, key=lambda x: (x["group"], x["day"], x["pair"] or 0, x["start"], x["course"] or "", x["unit_id"] or 0))


def my_lessons(c, user, first: date, last: date) -> list[dict]:
    """A student's own classes between two days (Task 54, TT-01), in ``week_of``'s form: the lessons of the units they
    attend (their group and subgroup, an enrolment in force on the day; a cancelled lesson is not a class), and for a row
    with no lesson that day the active row itself, when the day is in its weeks, its term's teaching days and on or after
    its version's effective date (a row without a unit: every week, as ``week_of``). Two queries for any span: the 2nd
    subgroup's lab is not the 1st subgroup's busy time, as it is in ``week_of`` (a course's every row). The lessons are
    read for whole weeks, the ones moved out of them too: a moved lesson leaves its old hour free, whatever the span."""
    if user.get("role") != "student":
        return []
    a, b = first.isoformat(), last.isoformat()
    les = repo.student_lessons(c, user["id"], (first - timedelta(days=first.weekday())).isoformat(),
                               (last + timedelta(days=6 - last.weekday())).isoformat(), slots=True)
    held = {(x["timetable_id"], _week(x["slot_day"] or x["day"])) for x in les if x["timetable_id"]}     # a moved lesson holds its slot's week
    out = [{**{k: x[k] for k in ("course_id", "course", "day", "start", "end", "kind", "room", "room_id")},
            "id": x["timetable_id"] or -x["id"], "lesson_id": x["id"], "weekday": date.fromisoformat(x["day"]).isoweekday()}
           for x in les if x["status"] != "cancelled" and a <= x["day"] <= b]
    rs = repo.student_rows(c, user["id"])
    d = first
    while d <= last:
        day = d.isoformat()
        for r in rs:
            if r["weekday"] != d.isoweekday() or (r["id"], _week(day)) in held or (r["effective_from"] and day < r["effective_from"]) \
                    or (r["begin_date"] and r["begin_date"] > day) or (r["end_date"] and r["end_date"] <= day):
                continue
            if r["unit_id"] and not (r["teaching_start"] and r["teaching_start"] <= day <= r["teaching_end"]
                                     and domain.in_weeks(r["weeks"] or "all", domain.week_no(d, date.fromisoformat(r["teaching_start"])))):
                continue
            out.append({**{k: r[k] for k in ("id", "course_id", "course", "start", "end", "kind", "room", "room_id", "weekday")},
                        "lesson_id": None, "day": day})
        d += timedelta(days=1)
    return sorted(out, key=lambda x: (x["day"], x["start"], x["id"]))


def my_week(c, user, monday: date) -> list[dict]:
    """A student's own classes in the week from ``monday`` (Task 54, TT-01): ``my_lessons`` of those seven days."""
    return my_lessons(c, user, monday, monday + timedelta(days=6))


def week_of(c, course_ids: list[int], monday: date) -> list[dict]:
    """The classes of these courses in the week from ``monday`` as they are held (Task 48 review, UX9): a row's lessons
    of that week where it has them (a publication moves a row only from its effective date, so a row's time and its
    lessons before that date differ), else the active row when the week is one of its weeks and on or after its
    effective date. Rows without a unit have no lessons and show as before. A cancelled lesson is not a class, and one
    moved to another week leaves its old hour free, as in ``my_lessons``."""
    a, b = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    t = term(c, None)
    out = []
    for cid in course_ids:
        les = repo.course_lessons(c, cid, a, b, slots=True)
        held = {x["timetable_id"] for x in les if x["timetable_id"] and a <= (x["slot_day"] or x["day"]) <= b}
        rs = repo.course_rows(c, cid)
        by_id = {r["id"]: r for r in rs}
        eff = repo.effective_of(c, sorted({r["version_id"] for r in rs if r.get("version_id")}))
        for x in les:
            if x["status"] != "cancelled" and a <= x["day"] <= b:
                d = date.fromisoformat(x["day"])
                out.append({**by_id.get(x["timetable_id"], {}), **{k: x[k] for k in ("course_id", "start", "end", "kind", "room")},
                            "id": x["timetable_id"] or -x["id"], "lesson_id": x["id"], "weekday": d.isoweekday(), "day": x["day"]})
        for r in rs:
            d = monday + timedelta(days=r["weekday"] - 1)
            if r["id"] in held or (r.get("version_id") in eff and d.isoformat() < eff[r["version_id"]]):
                continue
            if t and r["unit_id"] and not (t["teaching_start"] <= d.isoformat() <= t["teaching_end"]
                                           and domain.in_weeks(r["weeks"] or "all", domain.week_no(d, date.fromisoformat(t["teaching_start"])))):
                continue
            out.append({**r, "day": d.isoformat()})
    return sorted(out, key=lambda x: (x["weekday"], x["start"], x["id"]))


def make_lessons(c, rows_: list[dict], t: dict, start_from: date | None = None) -> int:
    """The lessons of weekly rows in the term's teaching period; a slot that already has its lesson is left alone."""
    holidays = tenant.load(c)["calendar"]["holidays"]
    stamp = iso(now())
    values = []
    for r in rows_:
        if not r or not r["unit_id"]:
            continue
        first = start_from
        if r.get("from"):
            first = max(first, date.fromisoformat(r["from"])) if first else date.fromisoformat(r["from"])
        for d in domain.lesson_dates(r, t, holidays, first):
            day = d.isoformat()
            values.append((r["course_id"], day, r["start"], r["end"], r["kind"], r["room"], r["room_id"], r["unit_id"], r["teacher_id"],
                           r["academic_hours"], r["id"], day, r["start"], stamp))
    return repo.add_lessons(c, values)


def generate(c, user, term_id: int | None) -> tuple[str, dict | None]:
    t = term(c, term_id)
    if not t:
        return "missing", None
    rs = term_rows(c, t["id"])
    created = make_lessons(c, rs, t)
    audit(c, user["id"] if user else None, "lessons_made", "term", f"{t['code']} · {created}")
    return "ok", {"created": created, "rows": sum(1 for r in rs if r["unit_id"]), "without_unit": sum(1 for r in rs if not r["unit_id"]),
                  "term": {k: t[k] for k in ("id", "code", "name", "teaching_start", "teaching_end")}}


# ---------------------------------------------------------------- one lesson
def audience(c, unit_ids: list[int]) -> dict[int, tuple[list[int], int | None]]:
    """For other modules (the journal, Task 20): {unit id: (its group ids, its subgroup)}."""
    groups, subs = repo.groups_of_units(c, unit_ids), repo.unit_subgroups(c, unit_ids)
    return {u: (groups.get(u, []), subs.get(u)) for u in unit_ids}


def _students(c, les: dict, day: str) -> list[int]:
    aud = audience(c, [les["unit_id"]]) if les.get("unit_id") else {}
    return [s["id"] for s in repo.enrolled(c, les["course_id"], day) if domain.on_list(s, {**les, "day": day}, aud)]


def _tell(c, les: dict, day: str, title, body: str):
    ids = _students(c, les, day)
    if ids:
        notify(c, ids, "schedule", title, body, "/student/schedule")


def _open_term(les: dict):
    """Task 49 (I-15): a lesson of a term the academic office has closed does not change (its hours are in the closed
    statements' attendance)."""
    if les.get("term_closed"):
        raise HTTPError(403, E("Semestr bağlanıb: onun balları, davamiyyəti və dərsləri dəyişmir"), code="term_closed")


def cancel_lesson(c, user, lid: int, reason: str) -> str:
    """'ok' | 'missing' | 'recorded' (attendance is already written) | 'cancelled' (already) | 'invalid'."""
    begin(c)
    les = repo.lesson(c, lid)
    if not les:
        return "missing"
    _open_term(les)
    if les["status"] == "cancelled":
        return "cancelled"
    if repo.has_attendance(c, lid):
        return "recorded"
    if not 3 <= len(reason) <= 300:
        return "invalid"
    repo.set_lesson(c, lid, {"status": "cancelled", "note": reason}, iso(now()))
    _tell(c, les, les["day"], T3("Dərs ləğv edildi: {course}", course=les["course"]), f"{les['day']} {les['start']} · {reason}")
    audit(c, user["id"], "lesson_cancel", "lesson", f"{lid} · {les['course']} · {les['day']} {les['start']} · {reason}")
    return "ok"


def move_lesson(c, user, lid: int, body):
    """('ok', None) | ('missing', None) | ('invalid', reason) | ('conflict', clashes) | ('recorded', None)."""
    begin(c)
    les = repo.lesson(c, lid)
    if not les or les["status"] == "cancelled":
        return "missing", None
    _open_term(les)
    if repo.has_attendance(c, lid):
        return "recorded", None
    day = body.get("day")
    if not isinstance(day, str) or directory_rules.date_problem("day", day):
        return "invalid", E("«{field}» sahəsində tarix İİİİ-AA-GG formatında olmalıdır", field="day")
    if day < _today():
        return "invalid", E("Dərs keçmiş tarixə köçürülə bilməz")
    values, problem = domain.row_input({"weekday": date.fromisoformat(day).isoweekday(), "weeks": "all", "academic_hours": 1,
                                        "start": body.get("start"), "end": body.get("end"),
                                        "room": body.get("room", les["room"])})
    if not problem:
        problem = domain.times_problem(values["start"], values["end"])
    if problem:
        return "invalid", problem
    others = [o for o in repo.lessons_on(c, day) if o["status"] != "cancelled" and o["id"] != lid]
    groups = repo.groups_of_units(c, sorted({o["unit_id"] for o in others if o["unit_id"]} | ({les["unit_id"]} if les["unit_id"] else set())))
    idx = facilities.room_index(c)
    u = repo.unit(c, les["unit_id"]) if les["unit_id"] else None
    cand = {"id": lid, "weekday": values["weekday"], "start": values["start"], "end": values["end"], "weeks": "all", "room": values["room"],
            "unit_id": les["unit_id"], "teacher_id": les["teacher_id"], "subgroup": u["subgroup"] if u else None}
    found = domain.conflicts(_slot(cand, groups, idx), [_slot({**o, "weekday": values["weekday"]}, groups, idx) for o in others])
    if found:
        return "conflict", _explain(c, found, {o["id"]: {**o, "day": day} for o in others})
    was = f"{les['day']} {les['start']}"
    repo.set_lesson(c, lid, {"day": day, "start": values["start"], "end": values["end"], "room": values["room"],
                             "room_id": facilities.room_of(idx, values["room"]), "note": f"{was} → {day} {values['start']}"}, iso(now()))
    _tell(c, les, day, T3("Dərsin vaxtı dəyişdi: {course}", course=les["course"]), f"{was} → {day} {values['start']}–{values['end']}")
    audit(c, user["id"], "lesson_move", "lesson", f"{lid} · {les['course']} · {was} → {day} {values['start']}")
    return "ok", None


# ---------------------------------------------------------------- calendar feeds
def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_feed(c, user) -> str:
    """A new secret feed token for the user; the one before stops working. The token is shown once."""
    token = secrets.token_urlsafe(24)
    repo.set_feed(c, user["id"], _hash(token), iso(now()))
    audit(c, user["id"], "calendar_feed", "user", "new")
    # Task 54 (STA-20): a feed made in a stolen session would read on after it; its owner hears of every new one
    notify(c, user["id"], "security", T3("Yeni təqvim lenti yaradıldı"),
           T3("Bunu siz etməmisinizsə, lenti söndürün: əvvəlki ünvan artıq işləmir."), "/student/week" if user.get("role") == "student" else "/profile")
    return token


def drop_feed(c, user) -> bool:
    gone = repo.drop_feed(c, user["id"])
    if gone:
        audit(c, user["id"], "calendar_feed", "user", "revoked")
    return gone


def has_feed(c, user) -> bool:
    return repo.has_feed(c, user["id"])


def feed_events(c, token: str) -> tuple[dict, list[dict]] | None:
    """(owner, lessons) of a feed token; None for an unknown or revoked token or a disabled account."""
    if not token or len(token) > 64:
        return None
    u = repo.feed_owner(c, _hash(token))
    if not u:
        return None
    today = now().date()
    first, last = (today - timedelta(days=FEED_PAST)).isoformat(), (today + timedelta(days=FEED_AHEAD)).isoformat()
    from ..qa import office_hours                              # bookings of office hours on both calendars (Task 34)
    if u["role"] == "student":
        from ..planner import service as planner              # Task 54 (F-01): deadlines, exams, blocks once the student asked
        return u, (repo.student_lessons(c, u["id"], first, last) + office_hours.calendar_events(c, u["id"], first, last)
                   + planner.calendar_events(c, u, first, last))
    if u["role"] in ("teacher", "dept_head"):
        return u, repo.teacher_lessons(c, u["id"], first, last) + office_hours.calendar_events(c, u["id"], first, last)
    return u, []


# ---------------------------------------------------------------- a group's lessons, for its monitor (the owner, 2026-12-04)
DAY_NAMES = ("", S_("Bazar ertəsi"), S_("Çərşənbə axşamı"), S_("Çərşənbə"), S_("Cümə axşamı"), S_("Cümə"), S_("Şənbə"), S_("Bazar"))


def group_rows(c, group_id: int | None) -> list[dict]:
    """The rows in force of a group in the current term: the lessons its monitor may ask to move."""
    t = term(c, None)
    if not group_id or not t:
        return []
    return [{k: r[k] for k in ("id", "course_id", "course", "weekday", "start", "end", "room", "teacher", "unit_id", "weeks")}
            | {"kind": r["unit_kind"] or r["kind"], "term_id": t["id"]} for r in repo.listed(c, t["id"], group_id, None)]


def row_label(c, rid) -> dict | None:
    """A row as the request shows it in every language: course, kind, day and time; with its term and unit, and how the
    dean's office changes it (`repair`): "builder" (a builder's row of a published version: a repair draft), "manual" (a
    hand-written row, which runs leave out: the row itself is edited) or None (no path: no published version)."""
    r = repo.row_of(c, rid) if type(rid) is int else None
    if not r:
        return None
    kind = domain.KIND_LABEL.get(r["unit_kind"] or r["kind"] or "", r["kind"] or "")
    repair = "manual" if not r["meeting_key"] else "builder" if r["term_id"] and repo.published_version(c, r["term_id"]) else None
    return {"id": r["id"], "term_id": r["term_id"], "unit_id": r["unit_id"], "course_id": r["course_id"], "repair": repair,
            "label": T3("{course} · {kind} · {day}, {start}–{end}", course=r["course"] or "", kind=kind or "—",
                        day=DAY_NAMES[r["weekday"]] if 0 < r["weekday"] < 8 else "", start=Lit(r["start"]), end=Lit(r["end"]))}


# ---------------------------------------------------------------- for other modules (the syllabus's steps and overview)
def heads_of(c, department_id: int | None, faculty_id: int | None, course_id: int | None = None) -> list[int]:
    return repo.heads_of(c, department_id, faculty_id, course_id)


def timetable_office(c) -> list[int]:
    return repo.timetable_office(c)


def academic_offices_of(c, faculty_id: int | None, department_id: int | None = None, course_id: int | None = None) -> list[int]:
    return repo.academic_offices_of(c, faculty_id, department_id, course_id)


def availability_approved(c, term_id: int) -> set[int]:
    """The teachers whose availability grid of the term the dean's office approved, with no change waiting since (C14)."""
    return {tid for tid, st in repo.availability_status(c, term_id).items() if st["approved_at"] and not st["pending"]}
