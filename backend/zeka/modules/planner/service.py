"""The student's planner, «Mənim həftəm» (Task 54): one place that plans a student's week from real rows and lists
every deadline. It makes no academic record: classes come from ``timetable.service.my_lessons``, work from
``classwork.service.planner_work``, exams from ``exam.service.dates_for_student``, meetings from ``qa.office_hours``,
support plans from ``radar.open_plans`` (none writes). A page is a fixed number of queries, whatever the size of the
university (PL-04). The student is the session's; an item of someone else answers the same 404 as one that does not
exist (STA-01), a score, feedback or a Radar score never leave (final-plan §1.10, STA-08). Writes take the write lock
after their reads (STA-03) and write no audit row (STA-04)."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta

from ...core import clock, tenant
from ...core.i18n import E, Lit, S, date3, num3
from ...core.security import LIMITS
from ...core.web import HTTPError
from ...legacy.store import audit, iso, notify, now
from ..classwork import service as classwork
from ..exam import service as exam
from ..identity import privacy
from ..qa import office_hours
from ..timetable import service as timetable
from . import domain, repo

TODO = ("assigned", "revision")


def _now_s() -> str:
    return now().strftime("%Y-%m-%dT%H:%M")


def _local(ts: str | None) -> str | None:
    """An exam's aware UTC time as the university's wall clock (``YYYY-MM-DDTHH:MM``)."""
    if not ts:
        return None
    t = datetime.fromisoformat(ts)
    if t.tzinfo:
        t = t.astimezone(clock.zone()).replace(tzinfo=None)
    return t.strftime("%Y-%m-%dT%H:%M")


def _num(x) -> int | float:
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _shown(x) -> dict:
    """A number inside a text, as the pages print it: «2,25» in az and ru, «2.25» in en."""
    return num3(x, 2)


def _when(s: str) -> dict:
    return date3(datetime.fromisoformat(s[:16]), time=True)


# ---------------------------------------------------------------- what the student has
def prefs(c, sid: int) -> dict:
    p = repo.prefs(c, sid)
    return domain.prefs_of(p["data"] if p else None, p["digest"] if p else 0)


def _sources(c, user, first: date, last: date) -> dict:
    """Every row a page reads, in a fixed number of queries (11): the student's work, courses and
    tests (3), exams (1), open plans (1), classes (2), meetings (1), blocks (1), skips (1), preferences (1)."""
    from ...legacy import radar           # here: the legacy layer imports the modules
    cw = classwork.planner_work(c, user)
    courses = {co["id"]: co for co in cw["courses"]}
    sid = user["id"]
    return {"work": cw["items"], "courses": courses, "tests": cw["tests"],
            "exams": exam.dates_for_student(c, sid, sorted(courses)), "plans": radar.open_plans(c, sid),
            "lessons": timetable.my_lessons(c, user, first, last),
            "meetings": office_hours.booked_of(c, user, first.isoformat(), last.isoformat()),
            "blocks": repo.blocks(c, sid, "", last.isoformat()), "skips": repo.skips(c, sid), "prefs": prefs(c, sid)}


def _items(src: dict, now_s: str) -> dict[tuple[str, str], dict]:
    """The student's current items by (kind, ref): their work, exams and plan steps, each with whether it takes a study
    block now (``open``) and why not (``closed``: handed in, past, done; ``fixed``: never takes one), and whether the
    student finished it (``done``: a work handed in, a step ticked). Work that is still accepted after its due time (a
    revision's too) and an unfinished step of an open plan past its own are ``late``: a block may come after it."""
    out: dict[tuple[str, str], dict] = {}
    late_from = (datetime.fromisoformat(now_s) - timedelta(days=domain.LATE_DAYS)).strftime("%Y-%m-%dT%H:%M")
    for w in src["work"]:
        co = src["courses"].get(w["course_id"]) or {}
        overdue = w["state"] == "missing" or (w["state"] == "revision" and w["due_at"][:16] < now_s)
        late = overdue and w["late_rule"] == "mark" and w["due_at"][:16] >= late_from
        out[("work", str(w["id"]))] = {
            "kind": "work", "ref": str(w["id"]), "course_id": w["course_id"], "course": w["course"], "title": w["title"],
            "due": w["due_at"][:16], "state": w["state"], "late": late, "overdue": overdue,
            "done": w["state"] in ("submitted", "returned"), "handed_late": bool(w["late"]), "late_rule": w["late_rule"],
            "max_score": _num(w["max_score"]), "credits": co.get("credits"), "link": f"/student/work/{w['id']}",
            "hours": domain.effort({"kind": "work", "max_score": w["max_score"]}),
            "open": late or (w["state"] in TODO and not overdue), "why": "closed"}
    for e in src["exams"]:
        co = src["courses"].get(e["course_id"]) or {}
        opens, closes = _local(e["opens_at"]), _local(e["closes_at"])
        out[("exam", str(e["id"]))] = {
            "kind": "exam", "ref": str(e["id"]), "course_id": e["course_id"], "course": e["course"], "title": e["title"],
            "due": opens, "opens_at": opens, "closes_at": closes, "status": e["status"], "excluded": e["excluded"],
            "late": False, "done": False, "over": e["status"] != "open" or (closes or "") <= now_s,
            "at": closes if closes and (opens or "") <= now_s and not e["excluded"] else opens,      # an open window's deadline is its closing
            "credits": co.get("credits"), "link": f"/student/course/{e['course_id']}",
            "hours": domain.effort({"kind": "exam", "credits": co.get("credits")}),
            "open": not e["excluded"] and (opens or "") > now_s, "why": "fixed" if e["excluded"] else "closed"}
    for p in src["plans"]:
        co = src["courses"].get(p["course_id"]) or {}
        for s in p["steps"]:
            ref = f"plan:{p['id']}:{s['index']}"
            takes, due = s["kind"] in domain.STEP_BLOCKS, (p["due_at"] or "")[:16] or None
            out[("step", ref)] = {
                "kind": "step", "ref": ref, "plan_id": p["id"], "step": s["kind"], "course_id": p["course_id"], "course": co.get("name"),
                "title": s["title"], "text": s["text"], "plan_title": p["title"], "due": due,
                "done": s["done"], "late": takes and not s["done"] and bool(due and due < now_s), "credits": co.get("credits"),
                "link": s["link"] or f"/student/plan/{p['id']}",
                "hours": 1, "open": takes and not s["done"], "why": "closed" if takes else "fixed"}
    return out


def _item(src: dict, now_s: str, kind: str, ref: str) -> dict:
    """The student's own item, open for a block; STA-01: one that is not theirs or does not exist is one 404."""
    it = _items(src, now_s).get((kind, ref))
    if not it:
        raise HTTPError(404, "Element tapılmadı")
    if not it["open"]:
        raise HTTPError(409, E("Bu elementə hazırlıq bloku qoyulmur") if it["why"] == "fixed" else E("Bu element artıq bağlanıb"))
    return it


def _reason(it: dict, n: int) -> dict:
    """Why a suggestion is there (D8–D11), in the student's words."""
    if it["kind"] == "work":
        if it["late"]:
            return E("Vaxtı keçib, iş hələ qəbul olunur; {points} ballıq iş ≈ {hours} saat; blok {n}/{hours}",
                     points=it["max_score"], hours=it["hours"], n=n)
        return E("Son tarix {due}; {points} ballıq iş ≈ {hours} saat; blok {n}/{hours}",
                 due=_when(it["due"]), points=it["max_score"], hours=it["hours"], n=n)
    if it["kind"] == "exam":
        return E("İmtahan {due}; {credits} kreditlik fənn ≈ {hours} saat; blok {n}/{hours}",
                 due=_when(it["due"]), credits=it["credits"] or 0, hours=it["hours"], n=n)
    if it["late"]:
        return E("Dəstək planının müddəti {due} bitib, addım hələ açıqdır; ≈ 1 saat", due=_when(it["due"]))
    return E("Dəstək planının addımı, müddət {due}; ≈ 1 saat", due=_when(it["due"])) if it["due"] else E("Dəstək planının addımı; ≈ 1 saat")


RULE = E("Təklif qaydası: tapşırıq maksimum balın hər 5 balı üçün 1 saat (1–6), imtahan fənnin krediti qədər saat (3–8), dəstək planının "
         "oxu, məşq və test addımı 1 saat. Qəbul etdiyiniz bloklar çıxılır. Əvvəl vaxtı keçmiş, sonra son tarixi yaxın olan, "
         "sonra çox kreditli fənn gəlir. Hər saat seçdiyiniz gün və saatlarda ən erkən boş vaxta qoyulur: dərs və görüşdən "
         "15 dəqiqə aralı, son tarixdən əvvəl, gündə ayarlardakı qədər blok, bir işə gündə bir blok (son iki gündə iki).")


def _plan(src: dict, now_s: str) -> tuple[dict, list[dict], list[dict]]:
    """(the items, the suggestions, the hours that did not fit) for today and the next 14 days. An accepted block is taken
    off its item's hours whatever its day: an hour already studied is not suggested again."""
    items = _items(src, now_s)
    today = date.fromisoformat(now_s[:10])
    end = (today + timedelta(days=domain.HORIZON_DAYS)).isoformat()
    wanted = [it for key, it in items.items() if it["open"] and key not in src["skips"] and (it["late"] or (it["due"] and it["due"][:10] <= end))]
    busy = [(x["day"], x["start"], x["end"]) for x in src["lessons"] if today.isoformat() <= x["day"] <= end] + \
           [(m["day"], m["start"], m["end"]) for m in src["meetings"] if today.isoformat() <= m["day"] <= end]
    blocks = [b for b in src["blocks"] if b["day"] <= end]
    sug, unfit = domain.suggest(wanted, busy, blocks, src["prefs"], now_s)
    for s in sug:
        it = items[(s["kind"], s["ref"])]
        s.update({"course_id": it["course_id"], "course": it["course"], "title": it["title"], "reason": _reason(it, s["n"])})
    for u in unfit:
        it = items[(u["kind"], u["ref"])]
        u.update({"course": it["course"], "title": it["title"], "due": it["due"]})
    return items, sug, unfit


def _deadline(it: dict, now_s: str, tiers) -> dict:
    """A deadline row: when, what, the status in classwork's words (final-plan §1.10), the urgency tier; never a score."""
    out = {k: it.get(k) for k in ("kind", "ref", "course_id", "course", "title", "link")}
    if it["kind"] == "work":
        out.update({"at": it["due"], "state": it["state"], "late": it["handed_late"], "overdue": it["overdue"],
                    "accepts_late": it["late_rule"] == "mark" if it["overdue"] else None,
                    "urgency": domain.urgency(it["due"], now_s, tiers) if it["state"] in TODO else None, "open": it["open"]})
    elif it["kind"] == "exam":
        out.update({"at": it["at"], "opens_at": it["opens_at"], "closes_at": it["closes_at"],
                    "state": "excluded" if it["excluded"] else it["status"],
                    "urgency": domain.urgency(it["at"] or "", now_s, tiers) if not it["excluded"] and not it["over"] else None,
                    "open": not it["excluded"] and not it["over"]})
    else:
        out.update({"at": it["due"], "state": "plan", "urgency": domain.urgency(it["due"] or "", now_s, tiers), "open": True})
    return out


def _plan_dues(src: dict, items: dict) -> list[dict]:
    """A support plan's due time once (not once per step): the step items of a plan share it."""
    seen, out = set(), []
    for it in items.values():
        if it["kind"] == "step" and it["plan_id"] not in seen and it["due"]:
            seen.add(it["plan_id"])
            out.append({**it, "ref": str(it["plan_id"]), "title": it["plan_title"], "link": f"/student/plan/{it['plan_id']}"})
    return out


# ---------------------------------------------------------------- reads (PL-04)
AHEAD = 9                                        # this week and the 48 hours after its Sunday


def week(c, user, offset: int, length: int = 7) -> dict:
    """GET /api/planner/week: the seven days (``length`` for the readers of the next hours, which a Sunday does not end)
    from the Monday of the week ``offset`` weeks from this one, each a list in time order of classes, deadlines, exam
    windows, meetings, plan due times, accepted blocks and suggestions; the hours that did not fit, the graded tests
    without a due time, the preferences and the rule in words."""
    now_s = _now_s()
    today = date.fromisoformat(now_s[:10])
    monday = today - timedelta(days=today.isoweekday() - 1) + timedelta(weeks=offset)
    sunday = monday + timedelta(days=length - 1)
    src = _sources(c, user, min(monday, today), max(sunday, today + timedelta(days=domain.HORIZON_DAYS)))
    items, sug, unfit = _plan(src, now_s)
    tiers = classwork.reminder_tiers()
    first, last = monday.isoformat(), sunday.isoformat()
    days: dict[str, list[dict]] = {(monday + timedelta(days=i)).isoformat(): [] for i in range(length)}
    taken: dict[str, list[tuple[int, int]]] = {}
    for x in src["lessons"]:
        taken.setdefault(x["day"], []).append((domain.mins(x["start"]), domain.mins(x["end"])))
        if first <= x["day"] <= last:
            days[x["day"]].append({"type": "lesson", **{k: x[k] for k in ("course_id", "course", "start", "end", "kind", "room")},
                                   "lesson_id": x["lesson_id"]})
    for m in src["meetings"]:
        taken.setdefault(m["day"], []).append((domain.mins(m["start"]), domain.mins(m["end"])))
        if first <= m["day"] <= last:
            days[m["day"]].append({"type": "meeting", **{k: m.get(k) for k in ("id", "start", "end", "teacher_id", "teacher", "place")},
                                   "link": "/office-hours"})
    for it in items.values():
        if it["kind"] == "work" and first <= it["due"][:10] <= last:
            days[it["due"][:10]].append({"type": "deadline", **_deadline(it, now_s, tiers), "start": it["due"][11:16]})
        if it["kind"] == "exam":
            for edge, at in (("opens", it["opens_at"]), ("closes", it["closes_at"])):
                if at and first <= at[:10] <= last and (edge == "opens" or at[:10] != (it["opens_at"] or "")[:10]):
                    days[at[:10]].append({"type": "exam", "edge": edge, "at": at, "start": at[11:16], **{k: it[k] for k in (
                        "ref", "course_id", "course", "title", "opens_at", "closes_at", "link", "excluded", "over")}})
    for p in _plan_dues(src, items):
        if first <= p["due"][:10] <= last:
            days[p["due"][:10]].append({"type": "plan", "start": p["due"][11:16], "at": p["due"],
                                        **{k: p[k] for k in ("ref", "course_id", "course", "title", "link")}})
    for b in src["blocks"]:
        if first <= b["day"] <= last:
            it = items.get((b["kind"], b["ref"])) or {}
            span = (domain.mins(b["start"]), domain.mins(b["start"]) + domain.BLOCK_MIN)
            days[b["day"]].append({"type": "block", **b, "course_id": it.get("course_id"), "course": it.get("course"),
                                   "title": it.get("title"), "link": it.get("link"), "done": bool(it.get("done")),
                                   "closed": not it.get("open") and not it.get("done"),
                                   "clash": any(domain.overlaps(span, t) for t in taken.get(b["day"], ()))})
    for s in sug:
        if first <= s["day"] <= last:
            days[s["day"]].append({"type": "suggestion", **s})
    order = {"lesson": 0, "meeting": 1, "block": 2, "suggestion": 3, "exam": 4, "deadline": 5, "plan": 6}
    steps = [{k: it[k] for k in ("ref", "plan_id", "step", "course_id", "course", "title", "text", "done", "due", "link", "open")}
             for it in items.values() if it["kind"] == "step" and not it["done"]]
    return {"week_start": first, "offset": offset, "today": today.isoformat(), "now": now_s,
            "days": [{"date": d, "weekday": date.fromisoformat(d).isoweekday(), "today": d == today.isoformat(),
                      "items": sorted(v, key=lambda x: (x.get("start") or "", order[x["type"]]))} for d, v in days.items()],
            "unplaced": unfit, "undated": [{k: q[k] for k in ("id", "course_id", "course", "title")} for q in src["tests"] if not q["done"]],
            "steps": steps, "skipped": [{"kind": k, "ref": r, **{f: (items.get((k, r)) or {}).get(f) for f in ("course", "title")}}
                                        for k, r in sorted(src["skips"])],
            "prefs": src["prefs"], "rule": RULE}


def exam_ahead(x: dict, now_s: str) -> dict | None:
    """What an exam's event of the week still asks of the student: its opening while it is ahead, its closing once it has
    opened (both events of a long window then say the closing: a reader keeps one); None for the closing of an exam not
    opened yet (its opening tells it), of one that is over and of one the student is not admitted to."""
    if (x["opens_at"] or "") > now_s:
        return x if x["edge"] == "opens" else None
    if x["excluded"] or x["over"]:
        return None
    return {**x, "edge": "closes", "at": x["closes_at"], "start": x["closes_at"][11:16]}


def next_hours(w: dict, hours: int = 48) -> list[dict]:
    """The deadlines, exam openings and closings of the next ``hours`` in ``week``'s days (of ``AHEAD`` days), in time order."""
    now_s = w["now"]
    until = (datetime.fromisoformat(now_s) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
    out: dict[tuple, dict] = {}
    for d in w["days"]:
        for x in d["items"]:
            y = x if x["type"] == "deadline" else exam_ahead(x, now_s) if x["type"] == "exam" else None
            if y and now_s < y["at"] <= until:
                out[(y["type"], y["ref"])] = y
    return sorted(out.values(), key=lambda y: y["at"])


def today(c, user) -> dict:
    """GET /api/planner/today: the home page's card, ``week``'s projection on today: today's classes and meetings, the
    deadlines of the next 48 hours (an open exam's closing too), the next accepted block whose item still takes one (or
    the first suggestion)."""
    w = week(c, user, 0, AHEAD)
    now_s, day = w["now"], w["today"]
    nxt = [d for d in w["days"] if d["date"] >= day]
    block = next((x for d in nxt for x in d["items"] if x["type"] == "block" and not x["done"] and not x["closed"]
                  and f"{d['date']}T{x['end']}" > now_s), None)
    sug = next((x for d in nxt for x in d["items"] if x["type"] == "suggestion"), None)
    today_items: list[dict] = next((d["items"] for d in w["days"] if d["date"] == day), [])
    return {"today": day, "now": now_s,
            "lessons": [x for x in today_items if x["type"] == "lesson"], "meetings": [x for x in today_items if x["type"] == "meeting"],
            "deadlines": next_hours(w), "block": block, "suggestion": None if block else sug,
            "unplaced": sum(u["hours"] for u in w["unplaced"])}


def deadlines(c, user, course_id: int | None, only_open: bool) -> dict:
    """GET /api/planner/deadlines: one list in time order across the courses: open work, work closed in the last 14
    days, exam windows, support plans' due times; the status in words and the urgency tier; never a score."""
    now_s = _now_s()
    today = date.fromisoformat(now_s[:10])
    src = _sources_light(c, user)
    items = _items(src, now_s)
    tiers = classwork.reminder_tiers()
    since = (today - timedelta(days=14)).isoformat()
    out = [_deadline(it, now_s, tiers) for it in items.values() if it["kind"] == "work" and (it["state"] in TODO or it["due"][:10] >= since)]
    out += [_deadline(it, now_s, tiers) for it in items.values() if it["kind"] == "exam" and (it["closes_at"] or "")[:10] >= since]
    out += [{**_deadline(p, now_s, tiers), "ref": p["ref"]} for p in _plan_dues(src, items)]
    if course_id:
        out = [x for x in out if x["course_id"] == course_id]
    if only_open:
        out = [x for x in out if x["open"]]
    out.sort(key=lambda x: (x["at"] or "9999", x["kind"], x["ref"]))
    return {"items": out, "now": now_s, "courses": [{k: co[k] for k in ("id", "name", "code")} for co in src["courses"].values()]}


def _sources_light(c, user) -> dict:
    """The deadline list's rows: work, courses, tests, exams and plans (5 queries)."""
    from ...legacy import radar
    cw = classwork.planner_work(c, user)
    courses = {co["id"]: co for co in cw["courses"]}
    return {"work": cw["items"], "courses": courses, "tests": cw["tests"],
            "exams": exam.dates_for_student(c, user["id"], sorted(courses)), "plans": radar.open_plans(c, user["id"])}


# ---------------------------------------------------------------- writes (PL-05, PL-06, PL-07)
def _limit(c, uid: int):
    """STA-03: planner writes per student per minute, counted in the request's write transaction across the workers."""
    if not LIMITS["planner_write"].hit(f"u{uid}", conn=c):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


def _busy_of(c, user, day: str) -> list[tuple[int, int]]:
    """The student's classes and booked meetings on a day (read before the write lock: STA-03)."""
    d = date.fromisoformat(day)
    return [(domain.mins(x["start"]), domain.mins(x["end"])) for x in timetable.my_lessons(c, user, d, d)] + \
           [(domain.mins(m["start"]), domain.mins(m["end"])) for m in office_hours.booked_of(c, user, day, day)]


def _check_slot(c, user, it: dict, day: str, start: str, end: str, now_s: str) -> list[tuple[int, int]]:
    p = domain.place_problem(day, start, end, now_s, it["due"], it["late"])
    if p:
        raise HTTPError(400, p)
    span = (domain.mins(start), domain.mins(start) + domain.BLOCK_MIN)
    if any(domain.overlaps(span, t) for t in _busy_of(c, user, day)):
        raise HTTPError(409, E("Bu vaxt dərs və ya görüşlə kəsişir"))
    return [span]


def _write_slot(c, sid: int, day: str, start: str, skip_id: int | None = None):
    """Inside the lock: another block at that time, the day's cap."""
    span = (domain.mins(start), domain.mins(start) + domain.BLOCK_MIN)
    others = [b for b in repo.day_blocks(c, sid, day) if b["id"] != skip_id]
    if any(domain.overlaps(span, (domain.mins(b["start"]), domain.mins(b["start"]) + domain.BLOCK_MIN)) for b in others):
        raise HTTPError(409, E("Bu vaxtda başqa blok var"))
    if len(others) >= domain.DAY_CAP:
        raise HTTPError(409, E("Gündə ən çox {n} blok ola bilər", n=domain.DAY_CAP))


def _block_out(b: dict) -> dict:
    return {k: b[k] for k in ("id", "kind", "ref", "day", "start", "end")}


def add_block(c, user, body) -> tuple[dict, bool]:
    """POST /api/planner/blocks: accept a suggestion or place a block (kind, ref, day, start, [end]). The same block
    again is the block there is (200, no new row); (block, created)."""
    for k in body:
        if k not in ("kind", "ref", "day", "start", "end"):
            raise HTTPError(400, E("Yanlış dəyər: {field}", field=str(k)[:40]))
    key, p = domain.item_key(body)
    if p:
        raise HTTPError(400, p)
    slot, p = domain.slot_input(body)
    if p:
        raise HTTPError(400, p)
    assert key and slot
    (kind, ref), (day, start, end) = key, slot
    sid, now_s = user["id"], _now_s()
    it = _item(_sources_light_items(c, user), now_s, kind, ref)
    _check_slot(c, user, it, day, start, end, now_s)
    repo.lock(c)
    _limit(c, sid)
    same = next((b for b in repo.day_blocks(c, sid, day) if b["start"] == start), None)
    if same and (same["kind"], same["ref"]) == (kind, ref):
        return _block_out(same), False
    _write_slot(c, sid, day, start)
    try:
        bid = repo.add_block(c, sid, kind, ref, day, start, end, iso(now()))
    except sqlite3.IntegrityError:
        raise HTTPError(409, E("Bu vaxtda başqa blok var")) from None
    return {"id": bid, "kind": kind, "ref": ref, "day": day, "start": start, "end": end}, True


def move_block(c, user, bid: int, body) -> dict:
    """PUT /api/planner/blocks/{id}: the block to another day and time (day, start, [end]); the same place is no change."""
    for k in body:
        if k not in ("day", "start", "end"):
            raise HTTPError(400, E("Yanlış dəyər: {field}", field=str(k)[:40]))
    slot, p = domain.slot_input(body)
    if p:
        raise HTTPError(400, p)
    assert slot
    day, start, end = slot
    sid, now_s = user["id"], _now_s()
    b = repo.block(c, sid, bid)
    if not b:
        raise HTTPError(404, "Blok tapılmadı")
    if (b["day"], b["start"]) == (day, start):
        return _block_out(b)
    it = _items(_sources_light_items(c, user), now_s).get((b["kind"], b["ref"]))
    if not it or not it["open"]:
        raise HTTPError(409, E("Bu element artıq bağlanıb"))
    _check_slot(c, user, it, day, start, end, now_s)
    repo.lock(c)
    _limit(c, sid)
    if not repo.block(c, sid, bid):
        raise HTTPError(404, "Blok tapılmadı")
    _write_slot(c, sid, day, start, skip_id=bid)
    try:
        repo.move_block(c, bid, day, start, end, iso(now()))
    except sqlite3.IntegrityError:
        raise HTTPError(409, E("Bu vaxtda başqa blok var")) from None
    return {**_block_out(b), "day": day, "start": start, "end": end}


def delete_block(c, user, bid: int) -> dict:
    """Deleting a block (…/blocks/{id}): the student's own block goes; its item may be suggested again."""
    repo.lock(c)
    _limit(c, user["id"])
    if not repo.delete_block(c, user["id"], bid):
        raise HTTPError(404, "Blok tapılmadı")
    return {"ok": True}


def _sources_light_items(c, user) -> dict:
    return {**_sources_light(c, user), "skips": set()}


def skip(c, user, body) -> dict:
    """PUT /api/planner/skips: «Lazım deyil» turns off the item's remaining suggestions (its accepted blocks stay); the
    same request again changes nothing (PL-06)."""
    key = _skip_key(body)
    sid = user["id"]
    _item(_sources_light_items(c, user), _now_s(), *key)
    repo.lock(c)
    _limit(c, sid)
    if (key[0], key[1]) not in repo.skips(c, sid) and repo.skip_count(c, sid) >= domain.SKIP_CAP:
        raise HTTPError(409, E("Ən çox {n} element üçün təklifləri söndürmək olar", n=domain.SKIP_CAP))
    repo.add_skip(c, sid, key[0], key[1], iso(now()))
    return {"kind": key[0], "ref": key[1], "skipped": True}


def unskip(c, user, body) -> dict:
    """Taking a skip back (…/skips): «Təklifləri qaytar»; only the student's own row is touched, so no item is looked up."""
    key = _skip_key(body)
    repo.lock(c)
    _limit(c, user["id"])
    repo.delete_skip(c, user["id"], key[0], key[1])
    return {"kind": key[0], "ref": key[1], "skipped": False}


def _skip_key(body) -> tuple[str, str]:
    for k in body:
        if k not in ("kind", "ref"):
            raise HTTPError(400, E("Yanlış dəyər: {field}", field=str(k)[:40]))
    key, p = domain.item_key(body)
    if p:
        raise HTTPError(400, p)
    assert key
    return key


def put_prefs(c, user, body) -> dict:
    """PUT /api/planner/prefs (PL-07): one handler for every preference, the muted kinds too (STA-04)."""
    sid = user["id"]
    repo.lock(c)                                      # before the read the new row is made from: two tabs keep both changes
    current = prefs(c, sid)
    values, p = domain.prefs_input(dict(body), current)
    if p:
        raise HTTPError(400, p)
    assert values
    was = current["feed_extra"]
    _limit(c, sid)
    repo.put_prefs(c, sid, int(values.pop("digest")), values, iso(now()))
    if values["feed_extra"] != was:                   # STA-20: the feed carries more from now on (or no longer)
        audit(c, sid, "calendar_feed", "user", "extra_on" if values["feed_extra"] else "extra_off")
        if values["feed_extra"]:
            notify(c, sid, "security", E("Təqvim lentinə son tarixlər və hazırlıq blokları əlavə olundu"),
                   E("Bunu siz etməmisinizsə, «Mənim həftəm» səhifəsində lentin ünvanını yeniləyin və ya söndürün."), "/student/week")
    return prefs(c, sid)


# ---------------------------------------------------------------- warnings (B2, W-04; final-plan §1.14, STA-11, STA-13)
def _late_from(now_s: str) -> str:
    return (datetime.fromisoformat(now_s) - timedelta(days=domain.LATE_DAYS)).strftime("%Y-%m-%dT%H:%M")


def _missing(work: list[dict], now_s: str) -> list[dict]:
    """The live ``work`` warnings: work not handed in, or sent back for revision and not handed in again, whose due time
    passed in the last 14 days (final-plan §1.2)."""
    since = _late_from(now_s)
    return [w for w in work if w["state"] in ("missing", "revision") and since <= w["due_at"][:16] < now_s]


def _att_lines(f: dict, level: str, exception: bool) -> list[dict]:
    out = [E("{planned} saatdan {missed} saat buraxılıb; hədd {limit}%, yəni {allowed} saat.", planned=_shown(f["planned_hours"]),
             missed=_shown(f["missed_hours"]), limit=_shown(f["limit_percent"]), allowed=_shown(f["allowed_hours"]))]
    if level == "out":
        out.append(E("Davamiyyət həddi keçilib; dekanlıq istisna verib.") if exception
                   else E("Davamiyyət həddi keçilib: imtahana buraxılmırsınız. Üzrlü səbəbiniz varsa, sənədi təqdim edin."))
    elif level == "critical":
        out.append(E("Növbəti üzrsüz qayıbda imtahana buraxılmayacaqsınız."))
    else:
        out.append(E("Daha {n} üzrsüz qayıb olsa, imtahana buraxılmayacaqsınız.", n=f["left"] + 1))
    return out


def _score_lines(f: dict, work_titles: dict[int, str]) -> list[dict]:
    out = [E("{name}: {score} / {max} bal; keçid həddi {pass_mark}%.", name=x["name"], score=_shown(x["score"]), max=_shown(x["max"]),
             pass_mark=_shown(f["pass_mark"])) for x in f.get("low", [])]
    if f.get("drop"):
        d = f["drop"]
        title = work_titles.get(d["work_id"])
        out.append(E("Son qaytarılmış iş («{title}»): {last}%; əvvəlki işlərin orta nəticəsi: {mean}%.", title=Lit(title), last=_shown(d["last"]),
                     mean=_shown(d["mean"])) if title else E("Son qaytarılmış iş: {last}%; əvvəlki işlərin orta nəticəsi: {mean}%.",
                                                          last=_shown(d["last"]), mean=_shown(d["mean"])))
    if f.get("exam"):
        x = f["exam"]
        out.append(E("Keçmək üçün imtahandan ən azı {need} bal lazımdır ({max} baldan).", need=_shown(x["need"]), max=_shown(x["max"]))
                   if x["reachable"] else
                   E("Qalan komponentlərdən tam bal alsanız belə, keçmək üçün imtahandan {need} bal lazımdır; imtahanın maksimumu {max} baldır.",
                     need=_shown(x["need"]), max=_shown(x["max"])))
    return out


RULES = {"attendance": E("Hədd fənnin planlaşdırılmış saatlarının sillabusda və ya universitet qaydalarında göstərilən faizidir. «Diqqət»: "
                         "həddə çatmağa iki dərs və ya daha az qalıb; «Kritik»: növbəti üzrsüz qayıb həddi keçir; «Buraxılmır»: hədd keçilib. "
                         "Rəqəmlər jurnaldandır, imtahana buraxılışı yalnız jurnal həll edir."),
         "score": E("Xəbərdarlıq bu hallarda göstərilir: dərc olunmuş komponent balı keçid həddindən aşağı olduqda; son qaytarılmış iş əvvəlki ən "
                    "azı iki işin orta nəticəsindən 20 faiz bəndi aşağı olduqda; qalan komponentlərdən tam bal alsanız belə, keçid üçün imtahandan maksimumun "
                    "dörddə üçündən çox bal lazım olduqda. Yalnız dərc olunmuş ballar sayılır."),
         "work": E("Son 14 gündə vaxtı keçmiş və təqdim olunmamış iş.")}


def _caps(c, user, cards: list[dict], src: dict) -> dict[int, dict]:
    """What is open to the student per course for the next step (a fixed number of queries, only when there is a card)."""
    cids = {x["course_id"] for x in cards}
    teacher: dict[int, int] = {}
    for t in classwork.teachers_of(c, user):
        teacher.setdefault(t["course_id"], t["id"])
    hours = office_hours.with_hours(c, [teacher[cid] for cid in cids if cid in teacher])
    plans: dict[int, int] = {}
    for p in src["plans"]:
        plans.setdefault(p["course_id"], p["id"])
    may_write = tenant.student_may_write(c)
    ai = privacy.allowed(c, user["id"], "ai") if any(x["kind"] == "score" for x in cards) else False
    excuse = any(x["kind"] == "attendance" and x["level"] == "out" for x in cards) and _offered(c, "absence_excuse")
    return {cid: {"course_id": cid, "teacher_id": teacher.get(cid), "dm": may_write, "hours": cid in teacher and teacher[cid] in hours,
                  "plan_id": plans.get(cid), "excuse": excuse,
                  "tutor": ai and not exam.open_for_course(c, cid) if any(x["kind"] == "score" and x["course_id"] == cid for x in cards) else False}
            for cid in cids}


def _offered(c, code: str) -> bool:
    from ...legacy import r_services     # here: the legacy layer imports the modules
    return r_services.offered(c, code)


def warnings(c, user) -> dict:
    """GET /api/planner/warnings (W-04): the stored attendance and score warnings of the courses the student is in today
    (STA-07) and the live ``work`` warnings, each explained from its rule and the student's own numbers, with one next
    step; never a risk score, a probability or Radar's drivers. A muted kind shows no card, only its name in ``muted``."""
    sid, now_s = user["id"], _now_s()
    src = _sources_light(c, user)
    mute = set(prefs(c, sid)["mute"])
    courses = src["courses"]
    titles = {w["id"]: w["title"] for w in src["work"]}
    cards, checked = [], None
    for w in repo.student_warnings(c, sid):
        co = courses.get(w["course_id"])
        if not co or w["kind"] in mute:
            continue
        f = json.loads(w["facts"] or "{}")
        checked = max(checked or "", w["updated_at"])
        exception = w["level"] == "out" and any(e["course_id"] == w["course_id"] and e["status"] == "open" and e.get("admitted")
                                               for e in src["exams"])
        cards.append({"kind": w["kind"], "course_id": w["course_id"], "course": co["name"], "level": w["level"],
                      "lines": _att_lines(f, w["level"], exception) if w["kind"] == "attendance" else _score_lines(f, titles),
                      "facts": f, "checked_at": w["updated_at"], "exception": exception,
                      "source": "/student/attendance" if w["kind"] == "attendance" else "/student/grades"})
    if "work" not in mute:
        for w in _missing(src["work"], now_s):
            cards.append({"kind": "work", "course_id": w["course_id"], "course": w["course"], "level": "watch", "work_id": w["id"],
                          "title": w["title"], "late_rule": w["late_rule"],
                          "lines": [E("«{title}» işinin vaxtı {when} bitib.", title=Lit(w["title"]), when=_when(w["due_at"])),
                                    E("İş hələ qəbul olunur; gec təqdim kimi qeyd olunacaq.") if w["late_rule"] == "mark"
                                    else E("Gec təqdim qəbul olunmur; müəllimlə danışın.")],
                          "facts": {"due": w["due_at"][:16], "late_rule": w["late_rule"]}, "checked_at": now_s,
                          "source": f"/student/work/{w['id']}"})
    caps = _caps(c, user, cards, src) if cards else {}
    for x in cards:
        x["step"] = domain.next_step(x["kind"], x["level"], {**caps[x["course_id"]], "work_id": x.get("work_id"),
                                                               "late_rule": x.get("late_rule")})
    order = {k: i for i, k in enumerate(domain.WARN_KINDS)}
    cards.sort(key=lambda x: (-domain.RANK[x["level"]], order[x["kind"]], x["course"] or "", x.get("work_id") or 0))
    return {"items": cards, "muted": [k for k in domain.WARN_KINDS if k in mute], "checked_at": checked, "now": now_s,
            "rules": RULES}


def badge(c, sid: int) -> int:
    """The menu's count of «Mənim həftəm» (B-01): unmuted stored warnings, one indexed query."""
    return repo.badge(c, sid, now().date().isoformat())


def day_counts(c, user, day: date) -> dict:
    """A day's numbers for the morning digest (N-03): classes, deadlines (work due that day still to do, exams opening or
    closing), accepted blocks, and the unmuted warnings (stored ones and live ``work``)."""
    sid, ds, now_s = user["id"], day.isoformat(), _now_s()
    cw = classwork.planner_work(c, user)
    p = prefs(c, sid)
    exams = exam.dates_for_student(c, sid, sorted(co["id"] for co in cw["courses"]))
    deadlines = sum(1 for w in cw["items"] if w["due_at"][:10] == ds and w["state"] in TODO) + \
        sum(1 for e in exams if not e["excluded"] and ds in [(_local(e[k]) or "")[:10] for k in ("opens_at", "closes_at")])
    work = 0 if "work" in p["mute"] else len(_missing(cw["items"], now_s))
    return {"lessons": len(timetable.my_lessons(c, user, day, day)), "deadlines": deadlines,
            "blocks": len(repo.day_blocks(c, sid, ds)), "warnings": repo.badge(c, sid, ds) + work}


# ---------------------------------------------------------------- the calendar feed (F-01, D13, STA-22)
FEED_HALF = 30


def _span(at: str, minutes: int, before: bool) -> tuple[str, str, str]:
    """(day, start, end) of a short event ending (``before``) or starting at ``at``, kept inside its day."""
    m = domain.mins(at[11:16])
    a, b = (max(0, m - minutes), m) if before else (m, min(24 * 60 - 1, m + minutes))
    if a == b:
        a, b = (a, a + 1) if b < 24 * 60 - 1 else (a - 1, b)
    return at[:10], domain.hhmm(a), domain.hhmm(b)


def calendar_events(c, user, first: str, last: str) -> list[dict]:
    """What the student's calendar feed carries besides their classes and meetings, only after they turned it on
    (``feed_extra``, off by default, D13): each published work's due time (30 minutes, «course · title», whatever its
    state: the feed says nothing of handed in, late or returned), the exams they may sit (opening and closing; one they
    are excluded from is not there, STA-06) and their accepted study blocks («Hazırlıq · course»). Never a score, a
    warning, a plan or a suggestion; a UID is built from the server's own ids only (STA-22)."""
    p = repo.prefs(c, user["id"])
    if not p or not domain.prefs_of(p["data"], p["digest"])["feed_extra"]:
        return []
    cw = classwork.planner_work(c, user)
    names = {co["id"]: co["name"] for co in cw["courses"]}
    out = []

    def add(uid: str, span: tuple[str, str, str], summary: str):
        if first <= span[0] <= last:
            out.append({"id": 0, "uid": uid, "day": span[0], "start": span[1], "end": span[2], "status": "scheduled",
                        "course": summary, "kind": "", "room": "", "note": ""})
    for w in cw["items"]:
        add(f"work-{int(w['id'])}", _span(w["due_at"][:16], FEED_HALF, True), f"{w['course']} · {w['title']}")
    exams = exam.dates_for_student(c, user["id"], sorted(names))
    for e in exams:
        opens, closes = _local(e["opens_at"]), _local(e["closes_at"])
        if e["excluded"] or not opens:
            continue
        summary = f"{e['course']} · {e['title']}"
        if closes and closes[:10] == opens[:10] and closes > opens:
            add(f"exam-{int(e['id'])}-open", (opens[:10], opens[11:16], closes[11:16]), summary)
        else:
            add(f"exam-{int(e['id'])}-open", _span(opens, FEED_HALF, False), summary)
            if closes:
                add(f"exam-{int(e['id'])}-close", _span(closes, FEED_HALF, True), summary)
    from ...legacy import radar       # here: the legacy layer imports the modules
    course_of = {("work", str(w["id"])): w["course_id"] for w in cw["items"]}
    course_of |= {("exam", str(e["id"])): e["course_id"] for e in exams}
    course_of |= {("step", f"plan:{pl['id']}:{s['index']}"): pl["course_id"] for pl in radar.open_plans(c, user["id"]) for s in pl["steps"]}
    for b in repo.blocks(c, user["id"], first, last):
        cname = names.get(course_of.get((b["kind"], b["ref"])) or 0)
        add(f"block-{int(b['id'])}", (b["day"], b["start"], b["end"] if b["end"] != "24:00" else "23:59"),
            S("Hazırlıq · {course}", "az", course=Lit(cname)) if cname else S("Hazırlıq bloku", "az"))
    return out


# ---------------------------------------------------------------- retention (P-01, STA-42)
def purge(c) -> str:
    """For ``retention.purge``: the blocks 180 days after their day, the skips a year after they were made, the 'ok'
    warnings 30 days after their last change."""
    t = now()
    blocks, skipped, ok = repo.purge(c, (t - timedelta(days=domain.BLOCK_DAYS)).date().isoformat(),
                                     iso(t - timedelta(days=domain.SKIP_DAYS)), iso(t - timedelta(days=domain.OK_DAYS)))
    return f"blocks {blocks}, skips {skipped}, settled warnings {ok}"


# ---------------------------------------------------------------- the demo (D-01)
DEMO_BLOCKS = 2


def seed_demo(c, student: int) -> None:
    """The demo's planner, from ``store.seed_planner`` only (prod never seeds, STA-43): the demo student has accepted the
    first two suggestions, and the warnings of the term in progress are computed once from the seeded journal. Nobody is
    told: a level found here counts as told, and the job's pointer starts at the ledger's head."""
    now_s = _now_s()
    day = date.fromisoformat(now_s[:10])
    _, sug, _ = _plan(_sources(c, {"id": student, "role": "student"}, day, day + timedelta(days=domain.HORIZON_DAYS)), now_s)
    for s in sug[:DEMO_BLOCKS]:
        repo.add_block(c, student, s["kind"], s["ref"], s["day"], s["start"], s["end"], iso(now()))
    from . import warnings as jobs               # here: that module's digest imports this one
    jobs.seed(c)
