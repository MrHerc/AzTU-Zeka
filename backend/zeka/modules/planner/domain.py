"""The student's planner (Task 54): its rules, without I/O (``tests/unit/test_layers.py``).

The rule of a suggested study block is written down where the student reads it (decisions D8–D11, final-plan §1.8):

- an item's work in hours (``effort``): an assignment ``ceil(max score / 5)`` hours, 1 to 6; an exam the course's
  credits, 3 to 8; a support plan's ``read``, ``practice`` or ``quiz`` step 1 hour;
- what is still to place: those hours minus the blocks the student accepted for the item; an item the student said
  «Lazım deyil» for gets no more suggestions;
- the order: a late work first, then the earlier due time, then the course with more credits, then kind and reference;
- every hour goes to the earliest free hour: after now (rounded up to the half hour), on a chosen day, between the
  chosen hours, ending by the due time (a late work: the nearest free hour), 15 minutes clear of a class or a meeting,
  never over an accepted block; at most ``daily_max`` blocks a day, one block of an item a day (two on the last two
  days before its due time);
- an hour that finds no place is counted as «did not fit».

Times are the university's wall clock as text: a day ``YYYY-MM-DD``, a time ``HH:MM``, a moment ``YYYY-MM-DDTHH:MM``.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from typing import Any

from ...core.i18n import E, S_

KINDS = ("work", "exam", "step")                 # what a block is for
STEP_BLOCKS = ("read", "practice", "quiz")       # the plan steps that take a study block (final-plan §1.9)
MUTE_KINDS = ("attendance", "work", "score")     # the warnings a student can mute (D7)
BLOCK_MIN = 60                                   # D10: a block is an hour
STEP_MIN = 30                                    # blocks start on the half hour
PAD_MIN = 15                                     # D11: a suggestion keeps this clear of a class or a meeting
HORIZON_DAYS = 14                                # suggestions and accepted blocks: today and the next 14 days
LATE_DAYS = 14                                   # a late work still accepted gets blocks this long after its due time
DAY_CAP = 12                                     # accepted blocks a day, whatever the preference (D-5.3)
SKIP_CAP = 200                                   # «Lazım deyil» rows a student keeps (STA-03)
BLOCK_DAYS = 180                                 # an accepted block is kept this long after its day (final-plan §1.17)
DEFAULTS: dict[str, Any] = {"from": "09:00", "to": "21:00", "days": [1, 2, 3, 4, 5, 6], "daily_max": 3, "mute": [], "feed_extra": False}
PREF_KEYS = frozenset({"from", "to", "days", "daily_max", "mute", "digest", "feed_extra"})   # what PUT /api/planner/prefs takes
DAILY_MAX = 6
MIN_WINDOW = 120                                 # the free hours a day are at least two hours wide
REF = {"work": re.compile(r"[1-9]\d{0,9}"), "exam": re.compile(r"[1-9]\d{0,9}"), "step": re.compile(r"plan:[1-9]\d{0,9}:\d{1,3}")}
_TIME = re.compile(r"([01]\d|2[0-3]):(00|30)")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def mins(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def effort(item: dict) -> int:
    """D8, D9: an item's work in hours."""
    if item["kind"] == "work":
        return min(6, max(1, math.ceil((item.get("max_score") or 0) / 5)))
    if item["kind"] == "exam":
        return min(8, max(3, int(item.get("credits") or 0)))
    return 1


# ---------------------------------------------------------------- input
def _bad(field: str) -> dict:
    return E("Yanlış dəyər: {field}", field=field)


def prefs_of(data: dict | None, digest: int = 0) -> dict:
    """The stored preferences over the defaults (D11): a stored value of the wrong shape counts as not stored."""
    out = {**DEFAULTS, "days": list(DEFAULTS["days"]), "mute": [], "digest": bool(digest)}
    if isinstance(data, dict):
        for k in DEFAULTS:
            if k in data and _pref_problem(k, data[k]) is None:
                out[k] = data[k]
    return out


def _pref_problem(k: str, v) -> dict | None:
    if k in ("from", "to"):
        return None if isinstance(v, str) and _TIME.fullmatch(v) else _bad(k)
    if k == "days":
        if not isinstance(v, list) or any(isinstance(x, bool) or not isinstance(x, int) or not 1 <= x <= 7 for x in v) or len(set(v)) != len(v):
            return _bad(k)
        return None if v else E("Ən azı bir gün seçin")
    if k == "daily_max":
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= DAILY_MAX:
            return E("Gündə blok sayı {lo}–{hi} olmalıdır", lo=0, hi=DAILY_MAX)
        return None
    if k == "mute":
        ok = isinstance(v, list) and all(isinstance(x, str) and x in MUTE_KINDS for x in v) and len(set(v)) == len(v)
        return None if ok else _bad(k)
    if k in ("digest", "feed_extra"):
        return None if isinstance(v, bool) else _bad(k)
    return _bad(k)


def prefs_input(body: dict, current: dict) -> tuple[dict | None, dict | None]:
    """PUT /api/planner/prefs (PL-07): the given keys over ``current`` (``prefs_of``); any other key, a value of the wrong
    shape, a start not before the end or free hours narrower than two hours is refused."""
    for k in body:
        if k not in PREF_KEYS:
            return None, _bad(str(k)[:40])
    for k, v in body.items():
        p = _pref_problem(k, v)
        if p:
            return None, p
    out = {**current, **body}
    if mins(out["from"]) >= mins(out["to"]):
        return None, E("Başlanğıc saatı bitmə saatından əvvəl olmalıdır")
    if mins(out["to"]) - mins(out["from"]) < MIN_WINDOW:
        return None, E("Boş vaxt aralığı ən azı {n} saat olmalıdır", n=MIN_WINDOW // 60)
    out["days"] = sorted(out["days"])
    out["mute"] = [k for k in MUTE_KINDS if k in out["mute"]]
    return out, None


def item_key(body: dict) -> tuple[tuple[str, str] | None, dict | None]:
    """A block's or a skip's item: ``kind`` and ``ref`` of the form its kind has (STA-01)."""
    kind, ref = body.get("kind"), body.get("ref")
    if not isinstance(kind, str) or kind not in KINDS:
        return None, _bad("kind")
    if not isinstance(ref, str) or not REF[kind].fullmatch(ref):
        return None, _bad("ref")
    return (kind, ref), None


def slot_input(body: dict) -> tuple[tuple[str, str, str] | None, dict | None]:
    """A block's day, start and end: a real day, a start on the half hour, an end an hour later (or none: an hour)."""
    day, start, end = body.get("day"), body.get("start"), body.get("end")
    if not isinstance(day, str) or not _DAY.fullmatch(day):
        return None, _bad("day")
    try:
        date.fromisoformat(day)
    except ValueError:
        return None, _bad("day")
    if not isinstance(start, str) or not _TIME.fullmatch(start):
        return None, _bad("start")
    e = mins(start) + BLOCK_MIN
    if end is not None and (not isinstance(end, str) or not re.fullmatch(r"\d{2}:\d{2}", end) or mins(end) != e):
        return None, E("Blok {n} dəqiqə olmalıdır", n=BLOCK_MIN)
    if e > 24 * 60:
        return None, E("Blok {n} dəqiqə olmalıdır", n=BLOCK_MIN)
    return (day, start, hhmm(e) if e < 24 * 60 else "24:00"), None


def overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def place_problem(day: str, start: str, end: str, now: str, due: str | None, late: bool) -> dict | None:
    """What makes a block's time wrong on its own (400): in the past, beyond the horizon, after the item's due time
    (a late work: any time). ``now``: ``YYYY-MM-DDTHH:MM``."""
    if f"{day}T{start}" < now[:16]:
        return E("Keçmiş vaxta blok qoymaq mümkün deyil")
    if day > (date.fromisoformat(now[:10]) + timedelta(days=HORIZON_DAYS)).isoformat():
        return E("Blok ən çox {n} gün irəliyə qoyula bilər", n=HORIZON_DAYS)
    if not late and due and f"{day}T{end}" > due[:16]:
        return E("Blok son vaxtdan sonra ola bilməz")
    return None


# ---------------------------------------------------------------- the suggestion rule (D-5.2, final-plan §1.8)
def _order(it: dict) -> tuple:
    return (0 if it.get("late") else 1, (it.get("due") or "")[:16], -(it.get("credits") or 0), KINDS.index(it["kind"]),
            len(it["ref"]), it["ref"])


def _ceil_half(m: int) -> int:
    return -(-m // STEP_MIN) * STEP_MIN


def suggest(items: list[dict], busy: list[tuple[str, str, str]], blocks: list[dict], prefs: dict, now: str,
            horizon: int = HORIZON_DAYS) -> tuple[list[dict], list[dict]]:
    """The study blocks suggested for ``items`` (each: kind, ref, hours, due or None, late, credits), around ``busy``
    (day, start, end: classes and meetings) and the accepted ``blocks`` (kind, ref, day, start, end), in ``prefs``'
    free time, from ``now``. Answers (suggestions [{kind, ref, day, start, end, n, of}], did not fit [{kind, ref,
    hours}]); the same input gives the same answer."""
    today = date.fromisoformat(now[:10])
    first_m = _ceil_half(mins(now[11:16]))
    lo, hi = mins(prefs["from"]), mins(prefs["to"])
    days_ok, daily_max = set(prefs["days"]), prefs["daily_max"]
    taken: dict[str, list[tuple[int, int]]] = {}
    for bday, bs, be in busy:
        taken.setdefault(bday, []).append((mins(bs) - PAD_MIN, mins(be) + PAD_MIN))
    per_day: dict[str, int] = {}
    per_item_day: dict[tuple[str, str, str], int] = {}
    accepted: dict[tuple[str, str], int] = {}
    for b in blocks:
        taken.setdefault(b["day"], []).append((mins(b["start"]), mins(b["start"]) + BLOCK_MIN))
        per_day[b["day"]] = per_day.get(b["day"], 0) + 1
        per_item_day[(b["kind"], b["ref"], b["day"])] = per_item_day.get((b["kind"], b["ref"], b["day"]), 0) + 1
        accepted[(b["kind"], b["ref"])] = accepted.get((b["kind"], b["ref"]), 0) + 1
    out, unfit = [], []
    for it in sorted(items, key=_order):
        key = (it["kind"], it["ref"])
        done = accepted.get(key, 0)
        need = max(0, it["hours"] - done)
        due = (it.get("due") or "")[:16] if not it.get("late") else ""
        due_day = date.fromisoformat(due[:10]) if due else None
        placed = 0
        for n in range(need):
            spot = None
            for i in range(horizon + 1):
                d = today + timedelta(days=i)
                if due_day and d > due_day:
                    break
                ds = d.isoformat()
                if d.isoweekday() not in days_ok or per_day.get(ds, 0) >= daily_max:
                    continue
                cap = 2 if not due_day or (due_day - d).days < 2 else 1
                if per_item_day.get((*key, ds), 0) >= cap:
                    continue
                m = max(lo, first_m) if i == 0 else lo
                while m + BLOCK_MIN <= hi:
                    if due and f"{ds}T{hhmm(m + BLOCK_MIN)}" > due:
                        break
                    if not any(overlaps((m, m + BLOCK_MIN), t) for t in taken.get(ds, ())):
                        spot = (ds, m)
                        break
                    m += STEP_MIN
                if spot:
                    break
            if not spot:
                break
            ds, m = spot
            taken.setdefault(ds, []).append((m, m + BLOCK_MIN))
            per_day[ds] = per_day.get(ds, 0) + 1
            per_item_day[(*key, ds)] = per_item_day.get((*key, ds), 0) + 1
            out.append({"kind": it["kind"], "ref": it["ref"], "day": ds, "start": hhmm(m), "end": hhmm(m + BLOCK_MIN),
                        "n": done + n + 1, "of": it["hours"]})
            placed += 1
        if placed < need:
            unfit.append({"kind": it["kind"], "ref": it["ref"], "hours": need - placed})
    out.sort(key=lambda x: (x["day"], x["start"]))
    return out, unfit


# ---------------------------------------------------------------- deadlines
def urgency(due: str, now: str, tiers: list[tuple[str, timedelta]]) -> str | None:
    """The tightest classwork reminder tier (48h, 24h, 2h) a due time still ahead is within (final-plan §1.11)."""
    if not due or due[:16] <= now[:16]:
        return None
    left = datetime.fromisoformat(due[:16]) - datetime.fromisoformat(now[:16])
    hit = [name for name, gap in tiers if left <= gap]
    return hit[-1] if hit else None


# ---------------------------------------------------------------- warnings (B2, W-01, W-05: final-plan §1.12, §1.13)
LEVELS = ("ok", "watch", "critical", "out")
RANK = {lv: i for i, lv in enumerate(LEVELS)}
WARN_KINDS = MUTE_KINDS
STORED = ("attendance", "score")                 # kept by the job; ``work`` is read live (final-plan §1.2)
NOTICE_WAIT_MIN = 30                             # STA-12: a level is told once it held this long
OK_DAYS = 30                                     # an 'ok' row is dropped this long after its last change
WATCH_LEFT = 2                                   # D3: two absences or fewer to spare is «Diqqət»
S2_DROP = 20                                     # D4: the last returned work this many points below the earlier ones' mean
S2_MIN_EARLIER = 2
S3_SHOW = 0.75                                   # the exam points needed are named once above 3/4 of the exam's maximum
SCORE_LOW_MAX = 3                                # a score card names at most three components
ATT_FACTS = ("planned_hours", "missed_hours", "unexcused_hours", "excused_hours", "allowed_hours", "limit_percent", "per_lesson", "left")
SCORE_FACTS = ("low", "drop", "exam", "pass_mark")   # STA-10: a stored fact is one of these, the student's own numbers only


def attendance_level(st: dict | None) -> tuple[str, dict]:
    """The attendance warning of one course from the journal's standing (§1.12): ``h = ceil(planned hours / planned
    lessons)``, ``left = (allowed − missed) // h`` lessons that can still be missed; 'out' (not admitted), 'critical'
    (the next unexcused absence passes the limit), 'watch' (two or fewer to spare, or the journal's own warning), else
    'ok'. An 'incomplete' standing (lessons before the cut-over with nothing imported) warns of nothing. The facts are the
    student's own numbers, empty for 'ok' (STA-10)."""
    if not st or st.get("status") == "incomplete" or not st.get("planned_hours") or not st.get("planned_lessons"):
        return "ok", {}
    per = math.ceil(st["planned_hours"] / st["planned_lessons"])
    left = (st["allowed_hours"] - st["missed_hours"]) // per
    if st["status"] == "not_admitted":
        level = "out"
    elif left <= 0:
        level = "critical"
    elif left <= WATCH_LEFT or st["status"] == "warning":
        level = "watch"
    else:
        return "ok", {}
    return level, {"planned_hours": st["planned_hours"], "missed_hours": st["missed_hours"], "unexcused_hours": st["unexcused_hours"],
                   "excused_hours": st["excused_hours"], "allowed_hours": st["allowed_hours"], "limit_percent": st["limit_percent"],
                   "per_lesson": per, "left": max(0, left)}


def _pct(score: float, maximum: float) -> float:
    return round(100 * score / maximum, 1)


def score_facts(cols: list[dict], published: dict, attendance: float | None, pass_mark: float, exam_min: float,
                returned: list[tuple[int, float]]) -> tuple[str, dict]:
    """The score warning of one course (§1.13), from published scores only (STA-09) and the returned work's percents in
    the order they were returned. S1: a published component (not attendance, not the exam) below the pass mark's share
    (at most three, the lowest first). S2: the last returned work at least 20 points below the mean of at least two
    earlier ones. S3 (W-05): with the exam not published, the exam points needed to reach the pass mark if every
    unpublished component got its maximum (at least the exam's minimum): 'critical' above the exam's maximum, named
    above 3/4 of it. Never a notice (D6)."""
    low = []
    for x in cols:
        if x["kind"] == "component" and published.get(x["key"]) is not None and x["max"]:
            p = _pct(published[x["key"]], x["max"])
            if p < pass_mark:
                low.append({"name": x["name"], "score": published[x["key"]], "max": x["max"], "pct": p})
    low = sorted(low, key=lambda y: (y["pct"], y["name"]))[:SCORE_LOW_MAX]
    drop = None
    if len(returned) > S2_MIN_EARLIER:
        earlier = [p for _, p in returned[:-1]]
        mean = round(sum(earlier) / len(earlier), 1)
        if mean - returned[-1][1] >= S2_DROP:
            drop = {"work_id": returned[-1][0], "last": returned[-1][1], "mean": mean}
    exam = None
    ex = next((x for x in cols if x["kind"] == "exam"), None)
    if ex and published.get(ex["key"]) is None:
        have = sum(published.get(x["key"]) or 0 for x in cols if x["kind"] == "component") + (attendance or 0)
        rest = sum(x["max"] for x in cols if x["kind"] == "component" and published.get(x["key"]) is None)
        need = max(round(pass_mark - have - rest, 2), exam_min or 0)
        if need > ex["max"] or need > S3_SHOW * ex["max"]:
            exam = {"need": _num(need), "max": ex["max"], "have": _num(round(have, 2)), "pass_mark": pass_mark,
                    "reachable": need <= ex["max"]}
    facts = {k: v for k, v in (("low", low), ("drop", drop), ("exam", exam)) if v}
    if not facts:
        return "ok", {}
    facts["pass_mark"] = _num(pass_mark)
    return ("critical" if exam and not exam["reachable"] else "watch"), facts


def _num(x):
    return int(x) if isinstance(x, float) and x.is_integer() else x


# ---------------------------------------------------------------- one next step (W-04, final-plan §1.14, STA-11)
ACTIONS = {"message": S_("Müəllimə yaz"), "office_hours": S_("Qəbul saatına yazıl"), "attendance": S_("Davamiyyətə bax"),
           "excuse": S_("Qayıbı üzrlü et"), "open_work": S_("İşi aç"), "plan": S_("Dəstək planını aç"),
           "tutor": S_("Tutordan ipucu al"), "course": S_("Fənnə bax")}


def _link(action: str, cap: dict) -> str:
    return {"message": f"/messages?to={cap.get('teacher_id')}", "office_hours": f"/office-hours?teacher={cap.get('teacher_id')}",
            "attendance": "/student/attendance", "excuse": "/student/attendance", "open_work": f"/student/work/{cap.get('work_id')}",
            "plan": f"/student/plan/{cap.get('plan_id')}", "tutor": f"/student/tutor/{cap.get('course_id')}?mode=socratic",
            "course": f"/student/course/{cap.get('course_id')}"}[action]


def next_step(kind: str, level: str, cap: dict) -> dict:
    """The one next step of a warning: a fixed ladder over what is open to the student (``cap``: ``teacher_id``, ``dm``
    the student may write to the teacher, ``hours`` the teacher has office hours, ``plan_id`` an open Radar plan of the
    course, ``tutor`` the AI consent and no open exam of the course, ``excuse`` the excuse request is offered,
    ``late_rule`` and ``work_id`` of a work, ``course_id``). The link is an address only: no text, topic or kind travels
    to the teacher (STA-11), and the planner writes nothing for it."""
    teacher = bool(cap.get("teacher_id"))
    dm, hours = teacher and cap.get("dm"), teacher and cap.get("hours")
    if kind == "attendance" and level == "out":
        ladder = ["excuse" if cap.get("excuse") else "", "attendance"]
    elif kind == "attendance":
        ladder = ["message" if dm else "", "office_hours" if hours else "", "attendance"]
    elif kind == "work":
        ladder = ["open_work"] if cap.get("late_rule") == "mark" else ["message" if dm else "", "open_work"]
    else:
        ladder = ["plan" if cap.get("plan_id") else "", "office_hours" if hours else "", "tutor" if cap.get("tutor") else "",
                  "message" if dm else "", "course"]
    action = next(a for a in ladder if a)
    return {"action": action, "label": E(ACTIONS[action]), "link": _link(action, cap)}
