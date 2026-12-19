"""Attendance rules (tasks/todo.md, Task 20). No I/O.

Percent = missed academic hours / planned academic hours of a student in a course. Planned: the hours of the course's
lessons in the teaching period that are not cancelled and that the student is on the list of (an enrolment in force on
the day, the unit's group and subgroup). Missed: before the cut-over date, the imported hours (an opening balance, or
lesson-level rows with source 'legacy'); after it, the absences recorded in Zəka. An unexcused absence always counts;
an excused one when the university says so. Status: 'normal', 'warning' (past 80% of the limit), 'not_admitted' (past
the limit) or 'incomplete' (lessons before the cut-over date but nothing imported for them: never 'not_admitted').
"""
from __future__ import annotations

from datetime import datetime, timedelta

from ...core.i18n import E

MARKS = ("present", "absent", "late")        # what a teacher marks; 'excused' comes from an approved request
STATUSES = ("present", "absent", "late", "excused")
DEFAULT_HOURS = 2                            # shortcut: a lesson made before Task 19 has no academic hours; one pair is 2
WARNING_SHARE = 0.8


def hours(lesson: dict) -> int:
    return lesson.get("academic_hours") or DEFAULT_HOURS


def marks_input(body, roster: set[int]) -> tuple[dict[int, str], int | None, dict | None]:
    """({student id: mark} of the students named in {"marks": {"<id>": "absent" | "late" | "present"}}, the count of
    "all_present", a problem). Only a named student's mark changes (Task 49, V8: a correction of one student once marked
    everyone else present). "all_present": N is the explicit «everyone else was here» of a lesson's first save, with the
    number of students it covers, which the service checks."""
    raw = body.get("marks") or {}
    if not isinstance(raw, dict):
        return {}, None, E("Qeydlər siyahı kimi göndərilməlidir")
    out: dict[int, str] = {}
    for k, v in raw.items():
        uid = int(k) if isinstance(k, str) and k.isascii() and k.isdigit() else None
        if uid not in roster:
            return {}, None, E("Tələbə bu dərsin siyahısında deyil")
        if v not in STATUSES:                       # 'excused' passes only for a row that is excused already (the service checks)
            return {}, None, E("Qeyd iştirak, qayıb və ya gecikmə olmalıdır")
        out[uid] = v
    rest = body.get("all_present")
    if rest is not None and (type(rest) is not int or not 0 <= rest <= len(roster)):
        return {}, None, E("«Qalan hamı iştirak etdi» tələbələrin sayı ilə göndərilir")
    return out, rest, None


def window_open(day: str, end: str, now: datetime, hours_: int) -> bool:
    """A teacher writes the lesson's attendance from its day on, until ``hours_`` after it ends."""
    start_of_day = datetime.fromisoformat(day)
    return start_of_day <= now <= datetime.fromisoformat(f"{day}T{end}") + timedelta(hours=hours_)


def standing(lessons: list[dict], records: dict[int, dict], *, cutover: str | None, opening: dict | None,
             excused_counts: bool, limit_percent: float) -> dict:
    """The student's standing in one course. ``lessons``: the lessons the student is on the list of in the teaching
    period, not cancelled (id, day, academic_hours). ``records``: their attendance by lesson id (status, source)."""
    planned = sum(hours(x) for x in lessons)
    unexcused = excused = 0
    before = [x for x in lessons if cutover and x["day"] <= cutover]
    imported = False
    if opening:
        unexcused, excused, imported = opening["unexcused_hours"], opening["excused_hours"], True
    for x in lessons:
        r = records.get(x["id"])
        if not r:
            continue
        if cutover and x["day"] <= cutover:
            if opening or r.get("source") != "legacy":
                continue                                # an opening balance holds them; Zəka rows before the cut-over do not count
            imported = True
        if r["status"] == "absent":
            unexcused += hours(x)
        elif r["status"] == "excused":
            excused += hours(x)
    missed = unexcused + (excused if excused_counts else 0)
    percent = round(100 * missed / planned, 1) if planned else 0.0
    if before and not imported:
        status = "incomplete"
    elif planned and missed * 100 > limit_percent * planned:
        status = "not_admitted"
    elif planned and missed * 100 > WARNING_SHARE * limit_percent * planned:
        status = "warning"
    else:
        status = "normal"
    return {"planned_hours": planned, "unexcused_hours": unexcused, "excused_hours": excused, "missed_hours": missed,
            "percent": percent, "limit_percent": limit_percent, "allowed_hours": int(planned * limit_percent / 100),
            "status": status, "as_of": opening["as_of"] if opening else cutover}


def effective_limit(tenant_limit: float, syllabus_limit: float | None) -> float:
    return min(tenant_limit, syllabus_limit) if syllabus_limit is not None else tenant_limit


# ---------------------------------------------------------------- grades (Task 21)
def scheme(grading: dict) -> list[dict]:
    """The columns of a course's grade table: the scheme's components, then the exam. ``kind``: 'attendance' (computed
    from the journal, never typed), 'component' or 'exam'."""
    out = [{"key": x["name"], "name": x["name"], "max": x["max"], "kind": "attendance" if x.get("attendance") else "component"}
           for x in grading["components"]]
    return out + [{"key": grading["exam"]["name"], "name": grading["exam"]["name"], "max": grading["exam"]["max"], "kind": "exam"}]


def cell_value(v, maximum: float) -> tuple[float | None, dict | None]:
    """A typed or pasted score: a number, or text like "8,5"; empty clears the cell."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, bool):
        return None, E("Bal ədəd olmalıdır")
    if isinstance(v, str):
        try:
            v = float(v.strip().replace(",", "."))
        except ValueError:
            return None, E("Bal ədəd olmalıdır")
    if not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return None, E("Bal ədəd olmalıdır")
    if not 0 <= v <= maximum:
        return None, E("Bal 0 ilə {max} arasında olmalıdır", max=maximum)
    return round(float(v), 2), None


def attendance_score(st: dict, max_points: float, rule: list) -> float | None:
    """The attendance component from the journal's standing: the share of the hours held so far that were not missed."""
    held = st.get("held_hours") or 0
    if not held:
        return None
    attended = max(held - st["missed_hours"], 0)
    missed = 100 * (held - attended) / held
    if rule:
        return float(min(next((p for limit, p in rule if missed <= limit), 0), max_points))
    return round(max_points * attended / held, 1)


def transcript_totals(rows: list[dict]) -> dict:
    """Average = sum(score x credits) / sum(credits) over every final grade; total credits only of the passed ones."""
    credits = sum(r["credits"] for r in rows)
    avg = round(sum(r["score"] * r["credits"] for r in rows) / credits, 1) if credits else None
    return {"average": avg, "credits": sum(r["credits"] for r in rows if r["passed"])}


# ---------------------------------------------------------------- statements and changes of published scores (Task 49)
REASON_MIN = 10                                  # meaningful characters a reason for changing a published score needs (I-16)
EMPTY_WORDS = {"yox", "xxx", "test", "səbəb", "sebeb", "no", "none", "nothing", "нет", "тест", "asd", "qwe", "abc"}


def reason_problem(reason) -> dict | None:
    """Why a reason does not explain a change of a published score, or None: at least ten letters or digits, not one
    character repeated («aaaaaaaaaaa»), not only filler words («yox», «xxx», «test», «-»)."""
    text = " ".join(str(reason or "").split())
    chars = [ch for ch in text.casefold() if ch.isalnum()]
    words = {"".join(ch for ch in w if ch.isalnum()) for w in text.casefold().split()} - {""}
    if len(chars) < REASON_MIN or len(set(chars)) < 3 or not words - EMPTY_WORDS:
        return E("Dəyişikliyin səbəbini ən azı 10 mənalı simvolla yazın")
    return None


RETAKE_RESULTS = ("absent", "exam_min", "pass_mark")     # who a retake sheet may name: failed or without a result


def row_result(standing_status: str | None, absent: bool, outcome: dict) -> str:
    """A student's result on a statement: not admitted by attendance, absent from the exam, passed, or why not."""
    if standing_status == "not_admitted":
        return "not_admitted"
    if absent or outcome.get("passed") is None:
        return "absent"
    return "passed" if outcome["passed"] else (outcome.get("reason") or "pass_mark")
