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

from ...core.i18n import E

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
PREF_KEYS = frozenset({"from", "to", "days", "daily_max", "mute", "digest"})   # what PUT /api/planner/prefs takes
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
