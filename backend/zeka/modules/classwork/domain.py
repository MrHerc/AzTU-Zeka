"""Classwork (Task 22; Task 50, classroom): assignments, a student's work on them and what the student sees. No I/O.

A teacher sets an assignment of a course: text, due time, maximum score, the grade component it counts toward and what a
late submission is ('mark': accepted and marked late, 'refuse': not accepted). A graded submission's score goes to that
component: the sum of the student's graded assignments of the component, never above the component's maximum.

A student's work moves through the states of ``state`` (docs/plans/classroom/final-plan.md §2): assigned, missing (the
effective due time passed without a submission), submitted (marked late when after it), graded (the teacher's view
only: the student still sees "submitted"), returned (the score and the feedback are open to the student) and revision
(sent back for another version). The effective due time is the latest of the assignment's, the group's extension, the
student's own and the revision's own: a later due time never takes time away. Every answer a student receives about their work goes through ``student_view``
(SA-06): the score and the feedback are not in it until the work is returned.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta

from ...core.i18n import E

LATE_RULES = ("mark", "refuse")
DUE = re.compile(r"^\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d$", re.ASCII)        # local university time, minutes
STATES = ("assigned", "missing", "submitted", "graded", "returned", "revision")
TEXT_MAX = 20000
MAX_FILES = 10                                   # files of one version (decision 11)
MAX_TOTAL = 50 * 1024 * 1024                     # their sum
COMMENT_MAX = 2000
FEEDBACK_MAX = 5000
NOTE_MAX = 2000
POST_MAX = 10000
MAX_TARGETS = 50
MAX_STUDENTS = 500                               # ids of one bulk request (SA-42)
NOTICE = timedelta(hours=24)                     # a shortened due time leaves at least this much (decision 16)
RETURNED_ONLY = ("score", "feedback", "graded_at", "graded_by", "rubric_marks", "score_reason")   # SA-06
STUDENT_KEYS = ("id", "assignment_id", "submitted_at", "late", "version_no", "returned_at", "revision_at", "revision_note",
                "revision_due")


def assignment_input(body, components: dict[str, float]) -> tuple[dict, dict | None]:
    """title, body, due_at, max_score, component, late_rule; ``components``: {name: maximum} the score may count toward."""
    title = plain(" ".join(str(body.get("title") or "").split()))
    text = str(body.get("body") or "").strip()
    if not 2 <= len(title) <= 200:
        return {}, E("«{field}» sahəsi 2–200 simvol olmalıdır", field="title")
    if not 1 <= len(text) <= TEXT_MAX:
        return {}, E("Tapşırığın mətnini yazın")
    due = body.get("due_at")
    if not (isinstance(due, str) and DUE.fullmatch(due) and _real_date(due)):
        return {}, E("Son tarix İİİİ-AA-GGTSS:DD formatında olmalıdır")
    comp = body.get("component")
    if not isinstance(comp, str) or comp not in components:
        return {}, E("Komponent fənnin sxemində yoxdur: {x}", x=str(comp))
    mx = body.get("max_score")
    if isinstance(mx, bool) or not isinstance(mx, (int, float)) or not 0 < mx <= components[comp]:
        return {}, E("Maksimum bal 0-dan böyük və komponentin maksimumundan ({n}) çox olmamalıdır", n=components[comp])
    rule = body.get("late_rule") or "mark"
    if rule not in LATE_RULES:
        return {}, E("Gecikmə qaydası: qeyd et və ya qəbul etmə")
    return {"title": title, "body": text, "due_at": due, "max_score": float(mx), "component": comp, "late_rule": rule}, None


def plain(text: str) -> str:
    """A one-line name without control and direction characters (SA-42: U+202E cannot turn a title around)."""
    return "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")


_AZ_LOWER = str.maketrans({"İ": "i", "I": "ı"})


def fold(text: str) -> str:
    """A name for a case-insensitive match in Azerbaijani (İ/i and I/ı are pairs): a teacher's search of their students."""
    return plain(text).translate(_AZ_LOWER).lower().strip()


def due_input(due) -> str | None:
    return due if isinstance(due, str) and DUE.fullmatch(due) and _real_date(due) else None


def _real_date(due: str) -> bool:
    try:
        datetime.strptime(due, "%Y-%m-%dT%H:%M")
        return True
    except ValueError:                                  # 2026-02-31
        return False


def is_late(submitted_at: str, due_at: str) -> bool:
    """``submitted_at`` is an ISO time with seconds; ``due_at`` is to the minute and includes that minute."""
    return submitted_at[:16] > due_at


def component_total(scores: list[float], maximum: float) -> float | None:
    return round(min(sum(scores), maximum), 2) if scores else None


def effective_due(due_at: str, group_due: str | None = None, student_due: str | None = None, revision_due: str | None = None) -> str:
    """The due time that counts for one student: the latest of the assignment's, the group's extension, the student's
    own and a return for revision's own. None takes time away: an extension or a later due time granted while a work is
    sent back for revision counts for it too, and a revision's due time is only ever a later one."""
    return max(x for x in (due_at, group_due, student_due, revision_due) if x)


def late(sub: dict | None, due: str) -> bool:
    """Whether a work's latest hand-in is after the effective due time ``due``: the one rule (SA-22), read wherever the
    mark is shown, so an extension or a later due time granted after the hand-in clears it. A version's own stored mark
    stays as it was when that version was handed in."""
    return bool(sub and sub.get("submitted_at") and is_late(sub["submitted_at"], due))


def state(sub: dict | None, due: str, now: str) -> str:
    """The teacher's view of a student's work; ``due`` the effective due time, ``now`` the local time (ISO)."""
    if sub and sub.get("revision_at"):
        return "revision"
    if sub and sub.get("score") is not None:
        return "returned" if sub.get("returned_at") else "graded"
    if sub and sub.get("submitted_at"):
        return "submitted"
    return "missing" if now[:16] > due else "assigned"


def student_state(sub: dict | None, due: str, now: str) -> str:
    """The student's view: a score not yet returned is not there."""
    s = state(sub, due, now)
    if s != "graded":
        return s
    return "submitted" if sub and sub.get("submitted_at") else ("missing" if now[:16] > due else "assigned")


def student_view(sub: dict | None, due: str, now: str) -> dict | None:
    """The one form of a submission a student is given (SA-06): the score, the feedback and who graded it only once the
    work is returned; the state as the student sees it."""
    if not sub:
        return None
    out = {k: sub.get(k) for k in STUDENT_KEYS}
    out["late"] = int(late(sub, due))
    if sub.get("returned_at") and not sub.get("revision_at"):
        out.update({k: sub[k] for k in RETURNED_ONLY if k in sub})
        if "rubric_marks" in out:
            out["rubric_marks"] = marks_of(out["rubric_marks"])
    out["state"] = student_state(sub, due, now)
    return out


def receipt(assignment_id: int, student_id: int, version_no: int, submitted_at: str, text: str | None, file_hashes: list[str]) -> str:
    """The SHA-256 of what was handed in and when (SA-20): the student keeps it, the teacher's page recomputes it."""
    doc = [assignment_id, student_id, version_no, submitted_at, hashlib.sha256((text or "").encode("utf-8")).hexdigest(), sorted(file_hashes)]
    return hashlib.sha256(json.dumps(doc, separators=(",", ":")).encode("ascii")).hexdigest()


def work_input(body) -> tuple[str | None, list[int], dict | None]:
    """A version's text and file ids: at most ``TEXT_MAX`` characters, ``MAX_FILES`` distinct ids, one of the two."""
    raw = body.get("text")
    if raw is not None and not isinstance(raw, str):
        return None, [], E("Yanlış dəyər: {field}", field="text")
    text = (raw or "").strip() or None
    if text and len(text) > TEXT_MAX:
        return None, [], E("Mətn ən çox {n} simvol ola bilər", n=TEXT_MAX)
    ids = body.get("file_ids")
    if ids is None:
        ids = []
    if not isinstance(ids, list) or any(isinstance(x, bool) or not isinstance(x, int) or x <= 0 for x in ids):
        return None, [], E("Yanlış dəyər: {field}", field="file_ids")
    if len(set(ids)) > MAX_FILES:
        return None, [], E("Ən çox {n} fayl əlavə etmək olar", n=MAX_FILES)
    if not text and not ids:
        return None, [], E("Mətn yazın və ya fayl əlavə edin")
    return text, list(dict.fromkeys(ids)), None


def comment_input(body) -> tuple[str, dict | None]:
    raw = body.get("body")
    if not isinstance(raw, str) or not raw.strip():
        return "", E("Şərhi yazın")
    text = raw.strip()
    if len(text) > COMMENT_MAX:
        return "", E("Şərh ən çox {n} simvol ola bilər", n=COMMENT_MAX)
    return text, None


# ---------------------------------------------------------------- the teacher's side (CW-20, CW-21)
def targets_input(raw) -> tuple[list[tuple[int, int | None]] | None, dict | None]:
    """An assignment's or a post's targets: [{group_id, subgroup?}], at most ``MAX_TARGETS``; [] is the whole course,
    None (not given) leaves them as they are. A subgroup of a group also named whole is the whole group."""
    if raw is None:
        return None, None
    if not isinstance(raw, list) or len(raw) > MAX_TARGETS:
        return None, E("Yanlış dəyər: {field}", field="targets")
    out: set[tuple[int, int | None]] = set()
    for t in raw:
        g = t.get("group_id") if isinstance(t, dict) else None
        s = t.get("subgroup") if isinstance(t, dict) else None
        if not isinstance(g, int) or not _id(g) or (s is not None and (isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 9)):
            return None, E("Yanlış dəyər: {field}", field="targets")
        out.add((g, s))
    return sorted(((g, s) for g, s in out if s is None or (g, None) not in out), key=lambda x: (x[0], x[1] or 0)), None


def ids_input(raw, field: str, most: int) -> tuple[list[int], dict | None]:
    """A list of row ids (distinct, in order), at most ``most``."""
    if not isinstance(raw, list) or len(raw) > most or not all(_id(x) for x in raw):
        return [], E("Yanlış dəyər: {field}", field=field)
    return list(dict.fromkeys(raw)), None


def _id(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63


def reaches(scope: list[tuple[list[int], int | None]], course_groups: list[int], group: int, subgroup: int | None) -> bool:
    """Whether a teacher's units reach all of a target: the group (any of the course's for a unit naming none) and, for a
    unit of one subgroup, that subgroup only."""
    return any((group in groups if groups else group in course_groups) and (sub is None or sub == subgroup) for groups, sub in scope)


def whole_course(scope: list[tuple[list[int], int | None]], course_groups: list[int]) -> bool:
    """Whether a teacher's units reach every student of the course (a lecturer): only they may aim at the whole course."""
    return any(not groups and sub is None for groups, sub in scope) or (
        bool(course_groups) and all(reaches(scope, course_groups, g, None) for g in course_groups))


def edit_problem(old: dict, new: dict, handed_in: bool, ever_graded: bool, now: str) -> dict | None:
    """Decision 16 and SA-22: a due time moves later at any time, earlier only while nobody has handed anything in and
    with at least a day's notice (a draft's students have not been told: no notice); the maximum, the component and the
    rubric stay once a score is given; a late submission stops being accepted only before the first one."""
    if new["due_at"] < old["due_at"]:
        if handed_in:
            return E("Təhvil verən var: son tarixi yalnız uzatmaq olar")
        if old.get("published_at", True) and datetime.strptime(new["due_at"], "%Y-%m-%dT%H:%M") < datetime.fromisoformat(now[:19]) + NOTICE:
            return E("Son tarixi yalnız yeni tarixə ən azı 24 saat qaldıqda qısaltmaq olar")
    if ever_graded and (new["max_score"] != old["max_score"] or new["component"] != old["component"]):
        return E("Qiymət verildikdən sonra maksimum bal və komponent dəyişmir")
    if ever_graded and rubric_of(new.get("rubric", old.get("rubric"))) != rubric_of(old.get("rubric")):   # 2 and 2.0 are one points
        return E("Qiymət verildikdən sonra rubrika dəyişmir")
    if handed_in and old["late_rule"] == "mark" and new["late_rule"] == "refuse":
        return E("Təhvil verən var: gecikmiş göndərişi qəbul etməmək qaydası indi qoyula bilməz")
    return None


# ---------------------------------------------------------------- rubrics (CW-40, decision 19)
RUBRIC_CRITERIA, RUBRIC_LEVELS, RUBRIC_BYTES = 20, 6, 32 * 1024        # SA-42
NAME_MAX, LEVEL_TEXT_MAX, REASON_MAX = 200, 1000, 1000


def rubric_input(raw, maximum: float) -> tuple[dict | None, dict | None]:
    """A rubric: {"criteria": [{"title", "text"?, "levels": [{"title", "points", "text"?}]}]}, at most RUBRIC_CRITERIA
    criteria of at most RUBRIC_LEVELS levels and RUBRIC_BYTES in all; the highest levels of the criteria add up to the
    assignment's maximum. None: no rubric."""
    if raw is None:
        return None, None
    bad = E("Yanlış dəyər: {field}", field="rubric")
    if not isinstance(raw, dict) or not isinstance(raw.get("criteria"), list):
        return None, bad
    try:
        size = len(json.dumps(raw, ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return None, bad
    if size > RUBRIC_BYTES:
        return None, E("Rubrika çox böyükdür")
    crits = raw["criteria"]
    if not 1 <= len(crits) <= RUBRIC_CRITERIA:
        return None, E("Rubrikada 1–{n} meyar olmalıdır", n=RUBRIC_CRITERIA)
    out: list[dict] = []
    for cr in crits:
        title, text = _named_part(cr)
        if title is None:
            return None, E("Hər meyarın və səviyyənin adını yazın (ən çox {n} simvol)", n=NAME_MAX)
        levels = cr.get("levels")
        if not isinstance(levels, list) or not 1 <= len(levels) <= RUBRIC_LEVELS:
            return None, E("Hər meyarda 1–{n} səviyyə olmalıdır", n=RUBRIC_LEVELS)
        lv: list[dict] = []
        for level in levels:
            name, note = _named_part(level)
            if name is None:
                return None, E("Hər meyarın və səviyyənin adını yazın (ən çox {n} simvol)", n=NAME_MAX)
            p = level.get("points")
            if isinstance(p, bool) or not isinstance(p, (int, float)) or p != p or not 0 <= p <= maximum:
                return None, E("Səviyyənin balı 0 ilə {max} arasında olmalıdır", max=maximum)
            lv.append({"title": name, "points": round(float(p), 2), **({"text": note} if note else {})})
        out.append({"title": title, **({"text": text} if text else {}), "levels": lv})
    total = round(sum(max(x["points"] for x in cr["levels"]) for cr in out), 2)
    if abs(total - maximum) > 0.005:
        return None, E("Meyarların ən yüksək səviyyələrinin cəmi ({sum}) maksimum bala ({max}) bərabər olmalıdır", sum=total, max=maximum)
    return {"criteria": out}, None


def _named_part(x) -> tuple[str | None, str | None]:
    """(title, text) of a criterion or a level; title None when missing, too long or not text."""
    if not isinstance(x, dict) or not isinstance(x.get("title"), str) or (x.get("text") is not None and not isinstance(x.get("text"), str)):
        return None, None
    title = plain(" ".join(x["title"].split()))
    text = (x.get("text") or "").strip() or None
    if not 1 <= len(title) <= NAME_MAX or (text and len(text) > LEVEL_TEXT_MAX):
        return None, None
    return title, text


def rubric_of(raw) -> dict | None:
    """A stored rubric (JSON text) as a value."""
    return json.loads(raw) if isinstance(raw, str) and raw else raw or None


def marks_of(raw) -> list[int] | None:
    return json.loads(raw) if isinstance(raw, str) and raw else raw or None


def marks_input(raw, rubric: dict | None) -> tuple[list[int] | None, float | None, dict | None]:
    """(the level chosen for each criterion, their points' sum) of a grade; (None, None) when none are given."""
    if raw is None:
        return None, None, None
    if not rubric:
        return None, None, E("Bu tapşırığın rubrikası yoxdur")
    crits = rubric["criteria"]
    if not isinstance(raw, list) or len(raw) != len(crits) or not all(
            isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(cr["levels"]) for i, cr in zip(raw, crits, strict=True)):
        return None, None, E("Hər meyar üçün bir səviyyə seçin")
    return list(raw), round(sum(cr["levels"][i]["points"] for i, cr in zip(raw, crits, strict=True)), 2), None


def rubric_score(body, rubric: dict | None, maximum: float) -> tuple[tuple | None, dict | None]:
    """((score, marks, reason), None) of a grade, or (None, its problem). With a rubric, the score is the chosen levels'
    sum unless the teacher writes another one, which needs a reason (decision 19); a score without levels is such a one."""
    marks, by_levels, problem = marks_input(body.get("rubric_marks"), rubric)
    if problem:
        return None, problem
    if body.get("score") is None and by_levels is not None:
        score: float | None = by_levels
    else:
        score, problem = score_input(body.get("score"), maximum)
        if problem or score is None:
            return None, problem
    reason, problem = text_input(body.get("score_reason"), "score_reason", REASON_MAX)
    if problem:
        return None, problem
    if not rubric or score == by_levels:
        return (score, marks, None), None
    if not reason:
        return None, E("Bal rubrikadan fərqlidir: səbəbini yazın")
    return (score, marks, reason), None


# ---------------------------------------------------------------- syllabus weeks (CW-41) and publication (CW-44)
def week_input(raw, plan: list[dict]) -> tuple[tuple[int | None, str | None] | None, dict | None]:
    """(week, the topic's text copied from the published plan) of a link; (None, None) unlinks; None: not given. A week
    outside the plan (or no published plan at all) is refused."""
    if raw is None:
        return (None, None), None
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None, E("Yanlış dəyər: {field}", field="week")
    hit = next((p for p in plan if p.get("week") == raw), None)
    if not hit:
        return None, E("Bu həftə fənnin dərc olunmuş sillabusunun planında yoxdur")
    topic = hit.get("topic")
    return (raw, topic if isinstance(topic, str) and topic.strip() else None), None


def publish_input(body, due_at: str, now: str) -> tuple[tuple[str, str | None] | None, dict | None]:
    """('now'|'draft'|'scheduled', publish_at) of a new assignment: ``draft`` true keeps it a draft; ``publish_at`` (local
    time to the minute, after now and before the due time) schedules it; neither publishes at once."""
    draft, at = body.get("draft"), body.get("publish_at")
    if draft is not None and not isinstance(draft, bool):
        return None, E("Yanlış dəyər: {field}", field="draft")
    if at is None:
        return ("draft", None) if draft else ("now", None), None
    if draft or not due_input(at):
        return None, E("Dərc vaxtı İİİİ-AA-GGTSS:DD formatında olmalıdır")
    if at <= now[:16]:
        return None, E("Dərc vaxtı gələcəkdə olmalıdır")
    if at >= due_at:
        return None, E("Dərc vaxtı son tarixdən əvvəl olmalıdır")
    return ("scheduled", at), None


def score_input(v, maximum: float) -> tuple[float | None, dict | None]:
    """A score between 0 and the assignment's maximum (SA-21: never a bool, NaN or infinity)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0 <= v <= maximum:
        return None, E("Bal 0 ilə {max} arasında olmalıdır", max=maximum)
    return round(float(v), 2), None


def text_input(raw, field: str, most: int) -> tuple[str | None, dict | None]:
    """A free text of at most ``most`` characters; empty is None."""
    if raw is not None and not isinstance(raw, str):
        return None, E("Yanlış dəyər: {field}", field=field)
    text = (raw or "").strip() or None
    if text and len(text) > most:
        return None, E("Mətn ən çox {n} simvol ola bilər", n=most)
    return text, None


def counts(states: list[str]) -> dict[str, int]:
    out = dict.fromkeys(STATES, 0)
    for s in states:
        out[s] += 1
    return out


def in_targets(student: dict, targets: list[dict]) -> bool:
    """``repo._audience``'s target rule for one student (``group_id``: the effective group): no target is the whole course."""
    return not targets or any(t["group_id"] == student["group_id"] and (t["subgroup"] is None or t["subgroup"] == student["subgroup"])
                              for t in targets)


# ---------------------------------------------------------------- reminders (CW-30, CW-32; decisions 3 to 6)
TIERS = (("48h", timedelta(hours=48)), ("24h", timedelta(hours=24)), ("2h", timedelta(hours=2)), ("due", timedelta(0)))
EMAIL_TIER = "24h"                  # decision 3: a reminder is e-mailed on this tier only
LATE_WINDOW = timedelta(hours=6)    # decision 6: «vaxt keçdi» still goes this long after the due time, never later
LEAD = timedelta(minutes=10)        # a tier before the due time goes out up to this much early: the 5-minute job sends one
                                    # moved to the start of the quiet hours before they begin (the deadline tier never early)
MAX_PULL = timedelta(hours=24)      # quiet hours are shorter than a day: a tier moves at most this much earlier
HORIZON = TIERS[0][1] + MAX_PULL + LEAD   # the furthest due time a reminder can be due for now
MANUAL_EVERY = timedelta(hours=12)  # the teacher's «Xatırlat»: one student at most once in this time


def to_do(sub: dict | None) -> bool:
    """Whether a student still owes the work: nothing handed in nor graded, or sent back for revision."""
    return not sub or bool(sub.get("revision_at")) or (not sub.get("submitted_at") and sub.get("score") is None)


def quiet_start(quiet, local: datetime) -> datetime | None:
    """The start of the quiet hours ``local`` (a naive local time) falls in, None outside them; ``quiet`` is the day's
    (start, end) times, None for none. Its first minute is the start itself, its last the minute before the end."""
    if not quiet:
        return None
    start, end = quiet
    t = local.time()
    day = local.replace(hour=start.hour, minute=start.minute, second=0, microsecond=0)
    if start < end:                                   # within one day, e.g. 13:00-15:00
        return day if start <= t < end else None
    if t >= start:                                    # across midnight, e.g. 22:00-08:00: the evening part
        return day
    return day - timedelta(days=1) if t < end else None


def fire_time(due: datetime, tier: str, quiet) -> datetime:
    """When a tier's reminder is meant for: its time before ``due``, moved earlier to the start of the quiet hours it
    falls in (decision 5: the student is not woken and the warning is not lost), so never after the due time. The
    deadline tier stays at the due time: inside the quiet hours it goes in the portal only (``reminder_channels``)."""
    at = due - dict(TIERS)[tier]
    return at if tier == "due" else quiet_start(quiet, at) or at


def reminder_plan(due: datetime, since: datetime, quiet, settled: set[str], now: datetime) -> tuple[str | None, list[str]]:
    """(the tier to send now or None, the tiers to record as passed unsent) for one student's missing work. ``due``: their
    effective due time; ``since``: when it came into force (the publication, the edit that moved it, the extension, the
    return for revision): a tier before it is not sent, the student was just told of the time; ``settled``: the tiers
    already sent or passed for this due time. A tier before the due time is worth nothing once it passes, the deadline
    tier for LATE_WINDOW; a job that stood still sends only the nearest one still worth it (decision 6: no flood)."""
    ready = []
    for tier, _ in TIERS:
        at = fire_time(due, tier, quiet)
        if tier not in settled and (due <= now < due + LATE_WINDOW if tier == "due" else at - LEAD <= now < due):
            ready.append((tier, at))
    sendable = [tier for tier, at in ready if at >= since]
    send = sendable[-1] if sendable else None
    passed = [tier for tier, _ in ready if tier != send]
    if send:                                          # a tier before the one sent never goes after it
        passed += [t for t, _ in TIERS[:[t for t, _ in TIERS].index(send)] if t not in settled and t not in passed]
    return send, passed


def reminder_channels(tier: str, due: datetime, quiet, now: datetime) -> tuple[bool, bool]:
    """(e-mail, push) of a tier's reminder: e-mail on the 24-hour tier only (decision 3); push on every tier but the
    deadline's when the due time or the moment of sending is within the quiet hours (decision 5: the portal only)."""
    if tier == "due":
        return False, quiet_start(quiet, due) is None and quiet_start(quiet, now) is None
    return tier == EMAIL_TIER, True


# ---------------------------------------------------------------- similarity hints (CW-43, decision 20)
# A text's terms are its word trigrams (case folded), hashed; those of the assignment's own text and files are dropped,
# so answers that repeat the task or fill in its template do not look alike. A text keeps at most SKETCH of them, the
# smallest hashes (a bottom-k sketch): two texts' resemblance is exact below that size and an estimate above it.
SIMILAR, MIN_CHARS, SKETCH = 0.85, 200, 2048
WORD = re.compile(r"[^\W_]+")


def _gram(words: list[str]) -> int:
    return int.from_bytes(hashlib.blake2b(" ".join(words).encode("utf-8"), digest_size=8).digest(), "big")


def grams(text: str) -> set[int]:
    words = WORD.findall(text.casefold())
    return {_gram(words[i:i + 3]) for i in range(len(words) - 2)}


def terms_of(text: str, own: set[int]) -> tuple[int, list[int]]:
    """(the characters of the words no trigram of the assignment's own covers, the sketch of the other trigrams)."""
    words = WORD.findall(text.casefold())
    hashes = [_gram(words[i:i + 3]) for i in range(len(words) - 2)]
    covered = [False] * len(words)
    for i, h in enumerate(hashes):
        if h in own:
            covered[i] = covered[i + 1] = covered[i + 2] = True
    chars = sum(len(w) + 1 for w, cov in zip(words, covered, strict=True) if not cov)
    return max(chars - 1, 0), sorted({h for h in hashes if h not in own})[:SKETCH]


def resemblance(a: list[int] | set[int], b: list[int] | set[int]) -> float:
    """Jaccard of two sketches: exact when both hold all their terms, else estimated on the union's smallest SKETCH."""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    both = sa & sb
    if len(sa) < SKETCH and len(sb) < SKETCH:
        return len(both) / len(sa | sb)
    if len(both) < SIMILAR * SKETCH:                    # the estimate below cannot reach the threshold: skip the sort
        return len(both) / SKETCH
    union = sorted(sa | sb)[:SKETCH]
    return sum(1 for h in union if h in both) / len(union)


def similar(mine: dict, other: dict) -> list[tuple[str, float]]:
    """The flags of a pair of works ({chars, terms, files}): the same file bytes ('file', 1.0), and texts of at least
    MIN_CHARS own characters each that share at least SIMILAR of their terms ('text', the share)."""
    out: list[tuple[str, float]] = []
    if set(mine["files"]) & set(other["files"]):
        out.append(("file", 1.0))
    if mine["chars"] >= MIN_CHARS and other["chars"] >= MIN_CHARS:
        r = resemblance(mine["terms"], other["terms"])
        if r >= SIMILAR:
            out.append(("text", round(r, 3)))
    return out
