"""The student's planner, «Mənim həftəm» (Task 54): one place that plans a student's week from real rows and lists
every deadline. It makes no academic record: classes come from ``timetable.service.my_lessons``, work from
``classwork.service.planner_work``, exams from ``exam.service.dates_for_student``, meetings from ``qa.office_hours``,
support plans from ``radar.open_plans`` (none writes). A page is a fixed number of queries, whatever the size of the
university (PL-04). The student is the session's; an item of someone else answers the same 404 as one that does not
exist (STA-01), a score, feedback or a Radar score never leave (final-plan §1.10, STA-08). Writes take the write lock
after their reads (STA-03) and write no audit row (STA-04)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ...core import clock
from ...core.i18n import E, date3
from ...core.security import LIMITS
from ...core.web import HTTPError
from ...legacy.store import iso, now
from ..classwork import service as classwork
from ..exam import service as exam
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


def _when(s: str) -> dict:
    return date3(datetime.fromisoformat(s[:16]), time=True)


# ---------------------------------------------------------------- what the student has
def prefs(c, sid: int) -> dict:
    p = repo.prefs(c, sid)
    return domain.prefs_of(p["data"] if p else None, p["digest"] if p else 0)


def _sources(c, user, first: date, last: date) -> dict:
    """Every row a page reads, in a fixed number of queries (11 with ``with_week``): the student's work, courses and
    tests (3), exams (1), open plans (1), classes (2), meetings (1), blocks (1), skips (1), preferences (1)."""
    from ...legacy import radar           # here: the legacy layer imports the modules
    cw = classwork.planner_work(c, user)
    courses = {co["id"]: co for co in cw["courses"]}
    sid = user["id"]
    return {"work": cw["items"], "courses": courses, "tests": cw["tests"],
            "exams": exam.dates_for_student(c, sid, sorted(courses)), "plans": radar.open_plans(c, sid),
            "lessons": timetable.my_lessons(c, user, first, last),
            "meetings": office_hours.booked_of(c, user, first.isoformat(), last.isoformat()),
            "blocks": repo.blocks(c, sid, first.isoformat(), last.isoformat()), "skips": repo.skips(c, sid), "prefs": prefs(c, sid)}


def _items(src: dict, now_s: str) -> dict[tuple[str, str], dict]:
    """The student's current items by (kind, ref): their work, exams and plan steps, each with whether it takes a study
    block now (``open``) and why not (``closed``: handed in, past, done; ``fixed``: never takes one)."""
    out: dict[tuple[str, str], dict] = {}
    late_from = (datetime.fromisoformat(now_s) - timedelta(days=domain.LATE_DAYS)).strftime("%Y-%m-%dT%H:%M")
    for w in src["work"]:
        co = src["courses"].get(w["course_id"]) or {}
        late = w["state"] == "missing" and w["late_rule"] == "mark" and w["due_at"][:16] >= late_from
        out[("work", str(w["id"]))] = {
            "kind": "work", "ref": str(w["id"]), "course_id": w["course_id"], "course": w["course"], "title": w["title"],
            "due": w["due_at"][:16], "state": w["state"], "late": late, "handed_late": bool(w["late"]), "late_rule": w["late_rule"],
            "max_score": _num(w["max_score"]), "credits": co.get("credits"), "link": f"/student/work/{w['id']}",
            "hours": domain.effort({"kind": "work", "max_score": w["max_score"]}), "open": w["state"] in TODO or late, "why": "closed"}
    for e in src["exams"]:
        co = src["courses"].get(e["course_id"]) or {}
        opens, closes = _local(e["opens_at"]), _local(e["closes_at"])
        out[("exam", str(e["id"]))] = {
            "kind": "exam", "ref": str(e["id"]), "course_id": e["course_id"], "course": e["course"], "title": e["title"],
            "due": opens, "opens_at": opens, "closes_at": closes, "status": e["status"], "excluded": e["excluded"],
            "late": False, "credits": co.get("credits"), "link": f"/student/course/{e['course_id']}",
            "hours": domain.effort({"kind": "exam", "credits": co.get("credits")}),
            "open": not e["excluded"] and (opens or "") > now_s, "why": "fixed" if e["excluded"] else "closed"}
    for p in src["plans"]:
        co = src["courses"].get(p["course_id"]) or {}
        for s in p["steps"]:
            ref = f"plan:{p['id']}:{s['index']}"
            takes = s["kind"] in domain.STEP_BLOCKS
            out[("step", ref)] = {
                "kind": "step", "ref": ref, "plan_id": p["id"], "step": s["kind"], "course_id": p["course_id"], "course": co.get("name"),
                "title": s["title"], "text": s["text"], "plan_title": p["title"], "due": (p["due_at"] or "")[:16] or None,
                "done": s["done"], "late": False, "credits": co.get("credits"), "link": s["link"] or f"/student/plan/{p['id']}",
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
        return E("Son vaxt {due}; {points} ballıq iş ≈ {hours} saat; blok {n}/{hours}",
                 due=_when(it["due"]), points=it["max_score"], hours=it["hours"], n=n)
    if it["kind"] == "exam":
        return E("İmtahan {due}; {credits} kreditlik fənn ≈ {hours} saat; blok {n}/{hours}",
                 due=_when(it["due"]), credits=it["credits"] or 0, hours=it["hours"], n=n)
    return E("Dəstək planının addımı, müddət {due}; ≈ 1 saat", due=_when(it["due"])) if it["due"] else E("Dəstək planının addımı; ≈ 1 saat")


RULE = E("Təklif qaydası: tapşırıq maksimum balın hər 5 balı üçün 1 saat (1–6), imtahan fənnin krediti qədər saat (3–8), "
         "dəstək planının oxu, məşq və test addımı 1 saat. Qəbul etdiyiniz bloklar çıxılır. Əvvəl vaxtı keçmiş, sonra son vaxtı "
         "yaxın olan, sonra çox kreditli fənn gəlir. Hər saat seçdiyiniz gün və saatlarda ən erkən boş yerə düşür: dərs və "
         "görüşdən 15 dəqiqə aralı, son vaxtdan əvvəl, gündə ayarlardakı qədər blok, bir işə gündə bir blok (son iki gündə iki).")


def _plan(src: dict, now_s: str) -> tuple[dict, list[dict], list[dict]]:
    """(the items, the suggestions, the hours that did not fit) for today and the next 14 days."""
    items = _items(src, now_s)
    today = date.fromisoformat(now_s[:10])
    end = (today + timedelta(days=domain.HORIZON_DAYS)).isoformat()
    wanted = [it for key, it in items.items() if it["open"] and key not in src["skips"] and (it["late"] or (it["due"] and it["due"][:10] <= end))]
    busy = [(x["day"], x["start"], x["end"]) for x in src["lessons"] if today.isoformat() <= x["day"] <= end] + \
           [(m["day"], m["start"], m["end"]) for m in src["meetings"] if today.isoformat() <= m["day"] <= end]
    blocks = [b for b in src["blocks"] if today.isoformat() <= b["day"] <= end]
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
        out.update({"at": it["due"], "state": it["state"], "late": it["handed_late"],
                    "accepts_late": it["late_rule"] == "mark" if it["state"] == "missing" else None,
                    "urgency": domain.urgency(it["due"], now_s, tiers) if it["state"] in TODO else None, "open": it["state"] in TODO or it["late"]})
    elif it["kind"] == "exam":
        out.update({"at": it["opens_at"], "closes_at": it["closes_at"], "state": "excluded" if it["excluded"] else it["status"],
                    "urgency": domain.urgency(it["opens_at"], now_s, tiers) if not it["excluded"] else None,
                    "open": not it["excluded"] and (it["closes_at"] or "") > now_s})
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
def week(c, user, offset: int) -> dict:
    """GET /api/planner/week: the seven days from the Monday of the week ``offset`` weeks from this one, each a list in
    time order of classes, deadlines, exam windows, meetings, plan due times, accepted blocks and suggestions; the
    hours that did not fit, the graded tests without a due time, the preferences and the rule in words."""
    now_s = _now_s()
    today = date.fromisoformat(now_s[:10])
    monday = today - timedelta(days=today.isoweekday() - 1) + timedelta(weeks=offset)
    sunday = monday + timedelta(days=6)
    src = _sources(c, user, min(monday, today), max(sunday, today + timedelta(days=domain.HORIZON_DAYS)))
    items, sug, unfit = _plan(src, now_s)
    tiers = classwork.reminder_tiers()
    first, last = monday.isoformat(), sunday.isoformat()
    days: dict[str, list[dict]] = {(monday + timedelta(days=i)).isoformat(): [] for i in range(7)}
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
                    days[at[:10]].append({"type": "exam", "edge": edge, "start": at[11:16], "excluded": it["excluded"],
                                          **{k: it[k] for k in ("ref", "course_id", "course", "title", "opens_at", "closes_at", "link")}})
    for p in _plan_dues(src, items):
        if first <= p["due"][:10] <= last:
            days[p["due"][:10]].append({"type": "plan", "start": p["due"][11:16], "at": p["due"],
                                        **{k: p[k] for k in ("ref", "course_id", "course", "title", "link")}})
    for b in src["blocks"]:
        if first <= b["day"] <= last:
            it = items.get((b["kind"], b["ref"])) or {}
            span = (domain.mins(b["start"]), domain.mins(b["start"]) + domain.BLOCK_MIN)
            days[b["day"]].append({"type": "block", **b, "course_id": it.get("course_id"), "course": it.get("course"),
                                   "title": it.get("title"), "link": it.get("link"), "done": bool(it) and not it["open"],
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
            "steps": steps, "skipped": [{"kind": k, "ref": r} for k, r in sorted(src["skips"])], "prefs": src["prefs"], "rule": RULE}


def today(c, user) -> dict:
    """GET /api/planner/today: the home page's card, ``week``'s projection on today: today's classes and meetings, the
    deadlines of the next 48 hours, the next accepted block (or the first suggestion)."""
    w = week(c, user, 0)
    now_s, day = w["now"], w["today"]
    soon = (datetime.fromisoformat(now_s) + timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M")
    every = [x for d in w["days"] for x in d["items"]]
    nxt = [d for d in w["days"] if d["date"] >= day]
    block = next((x for d in nxt for x in d["items"] if x["type"] == "block" and f"{d['date']}T{x['end']}" > now_s), None)
    sug = next((x for d in nxt for x in d["items"] if x["type"] == "suggestion"), None)
    today_items: list[dict] = next((d["items"] for d in w["days"] if d["date"] == day), [])
    return {"today": day, "now": now_s,
            "lessons": [x for x in today_items if x["type"] == "lesson"], "meetings": [x for x in today_items if x["type"] == "meeting"],
            "deadlines": [x for x in every if x["type"] in ("deadline", "exam") and now_s < (x.get("at") or x.get("opens_at") or "") <= soon
                          and (x["type"] == "deadline" or x["edge"] == "opens")],
            "block": block, "suggestion": None if block else sug, "unplaced": sum(u["hours"] for u in w["unplaced"])}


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
    values, p = domain.prefs_input(dict(body), prefs(c, sid))
    if p:
        raise HTTPError(400, p)
    assert values
    repo.lock(c)
    _limit(c, sid)
    repo.put_prefs(c, sid, int(values.pop("digest")), values, iso(now()))
    return prefs(c, sid)
