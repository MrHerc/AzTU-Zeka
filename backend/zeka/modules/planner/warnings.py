"""The student planner's warnings, notices and morning digest (Task 54, batch B2: W-03, N-02, N-03; final-plan §1.3,
§1.12–§1.15; security amendments STA-07, STA-10, STA-12, STA-13, STA-24, STA-25, STA-40, STA-46).

Two of the three warning kinds are kept by jobs, never computed in a request (the third, ``work``, is read live from the
student's own work: ``service.warnings``):

- ``planner.warnings`` (every 10 minutes) recomputes only the courses with a new grade-ledger event since the last run
  (``journal.changed_courses``: every attendance mark, score and work return is one), at most 200 a run (20 while an
  exam is open), each course in its own short transaction: everything is read first, then the write lock is taken and
  only the rows that changed are written, with the run's pointer (``planner_seq``) in the same transaction, so an
  interrupted run loses no course and tells nobody twice. It then tells the attendance warnings whose level has held
  30 minutes (STA-12) and rose above the level told before (``notified_level``): one notice of the kind ``risk``, the
  course's name in the title, no number anywhere (the numbers are on the page only, §1.15). A course of a closed term
  is passed over (its rows go), a student no longer on the course is told nothing, and a course with a ledger event not
  read yet keeps its notices waiting: the event may be the correction.
- ``planner.sweep`` (daily at 04:30, waits while an exam is open) walks every course of the term in progress 100 at a
  time (a timetable, an enrolment or a syllabus limit changes a standing without a ledger event) and drops the rows of a
  course not in that term (a closed term). The 'ok' rows of 30 days go with ``retention.purge`` (``service.purge``).
- ``planner.digest`` (every 15 minutes from 08:00 to 12:00) gives each student who asked for it one notice a day with the
  day's numbers only (D14): classes, deadlines, study blocks; the warnings' count in the portal's copy only (STA-24).

A row's facts are the student's own numbers from the journal and their returned work (STA-10): replaced whole at each
computation, never a name, another student or a class average. The planner's rows decide nothing: the exam roster and
the grade page read the journal (STA-13).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta

from ...core import jobs, tenant
from ...core.i18n import T3
from ...legacy import store
from ...legacy.store import iso, now
from ..classwork import service as classwork
from ..comms import service as comms
from ..directory import service as directory
from ..exam import service as exam
from ..journal import service as journal
from . import domain, repo

SEQ, SWEEP = "planner_seq", "planner_sweep"            # the settings that hold the jobs' places
COURSES_RUN, COURSES_EXAM = 200, 20                    # courses a run of planner.warnings recomputes (STA-46: fewer in an exam)
SWEEP_PART = 100
BUDGET_S = 20.0                                        # a run gives the runner back after this long; the next one goes on
NOTICES_RUN = 500
DIGEST_RUN = 200
DIGEST_FROM, DIGEST_UNTIL = 8, 12                      # the digest's hours (D14)
LINK = "/student/week"


def settings(c) -> dict:
    return tenant.load(c)["planner"]


def _facts(facts: dict) -> str:
    return json.dumps(facts, sort_keys=True, separators=(",", ":"))


# ---------------------------------------------------------------- one course
def compute(c, cid: int) -> tuple[set[int], dict[tuple[int, str], tuple[str, dict]]]:
    """(the course's students today, {(student, kind): (level, facts)}) of one course: reads only, no lock."""
    roster = {s["id"] for s in classwork.course_students(c, cid)}
    standing = [s for s in journal.course_standing(c, cid) if s["student_id"] in roster]
    scores = journal.planner_scores(c, cid, standing)
    returned = classwork.returned_scores(c, cid)
    out: dict[tuple[int, str], tuple[str, dict]] = {}
    for st in standing:
        sid = st["student_id"]
        out[(sid, "attendance")] = domain.attendance_level(st)
        if scores:
            out[(sid, "score")] = domain.score_facts(scores["cols"], scores["scores"].get(sid, {}), scores["attendance"].get(sid),
                                                     scores["pass_mark"], scores["exam_min"], returned.get(sid, []))
    return roster, out


def apply(c, cid: int, roster: set[int], found: dict[tuple[int, str], tuple[str, dict]], at: datetime) -> int:
    """Write what changed of one course under the write lock (the caller commits): a student no longer on the course
    loses their rows (STA-07); an unchanged row is not written (its ``updated_at`` stays); a row whose condition is gone
    becomes 'ok', so its level is not told again in the term. An attendance level above the one told waits 30 minutes
    (``notify_at``) from the time it was reached; a fall to a level already told ends the wait. Rows written."""
    repo.lock(c)
    have = repo.course_warnings(c, cid)
    n = repo.drop_warnings(c, cid, sorted({sid for sid, _ in have} - roster))
    t = iso(at)
    for key, (level, facts) in found.items():
        old = have.get(key)
        text = _facts(facts)
        if (not old and level == "ok") or (old and old["level"] == level and old["facts"] == text):
            continue
        moved = not old or old["level"] != level
        told = old["notified_level"] if old else None
        notify_at = old["notify_at"] if old else None
        if key[1] == "attendance":
            if domain.RANK[level] <= domain.RANK[told or "ok"]:
                notify_at = None
            elif moved:
                notify_at = iso(at + timedelta(minutes=domain.NOTICE_WAIT_MIN))
        repo.put_warning(c, {"student_id": key[0], "course_id": cid, "kind": key[1], "level": level, "facts": text,
                             "first_at": old["first_at"] if old else t, "updated_at": t,
                             "level_since": old["level_since"] if old and not moved else t, "notified_level": told, "notify_at": notify_at})
        n += 1
    return n


def refresh(c, cid: int, at: datetime | None = None) -> int:
    """One course computed and written in its own transaction (tests, the demo, the sweep)."""
    roster, found = compute(c, cid)
    n = apply(c, cid, roster, found, at or now())
    c.commit()
    return n


def _live_term(c) -> dict | None:
    """The term the planner warns in: the one begun, until its exams end (STA-07: a closed term warns of nothing)."""
    term = directory.current_term(c)
    return term if term and term["exam_end"] >= now().date().isoformat() else None


def seed(c) -> None:
    """The demo's warnings (``service.seed_demo``): every course of the term in progress, told to nobody."""
    term = _live_term(c)
    for cid in directory.term_course_ids(c, term["id"], 0, 1000) if term else []:
        apply(c, cid, *compute(c, cid), now())
    repo.settle(c)
    repo.set_pointer(c, SEQ, journal.ledger_head(c))


# ---------------------------------------------------------------- the jobs
def run(c) -> str:
    """The job ``planner.warnings``: the changed courses of the term in progress, then the notices that are due. A
    correction or an import in a closed term's course warns of nothing: what rows the course still has go (STA-07)."""
    after = repo.pointer(c, SEQ)
    if after is None:                                  # a first run starts at the ledger's head; the sweep covers the rest
        repo.lock(c)
        repo.set_pointer(c, SEQ, journal.ledger_head(c))
        c.commit()
        return "started" + " · " + tell(c)
    limit = COURSES_EXAM if exam.open_count(c) else COURSES_RUN
    courses, last = journal.changed_courses(c, int(after), limit)
    term = _live_term(c)
    live = directory.courses_of_term(c, term["id"], [cid for cid, _ in courses]) if term else set()
    started, done, written = time.monotonic(), 0, 0
    for i, (cid, _) in enumerate(courses):
        if time.monotonic() - started > BUDGET_S:
            break
        if cid in live:
            roster, found = compute(c, cid)
            written += apply(c, cid, roster, found, now())
        else:
            repo.lock(c)
            written += repo.drop_course(c, cid)
        repo.set_pointer(c, SEQ, courses[i + 1][1] if i + 1 < len(courses) else last)
        c.commit()
        done += 1
    if not courses and last != int(after):
        repo.lock(c)
        repo.set_pointer(c, SEQ, last)
        c.commit()
    return f"courses {done}/{len(courses)} · rows {written} · " + tell(c)


def tell(c) -> str:
    """The attendance notices due now (N-02, STA-12): once per level reached, to an active student who did not mute the
    kind, and only while the university keeps the notices on (STA-40). A muted kind's or a switched-off notice ends its
    wait without a notice; an account no longer an active student's, or no longer on the course, too (STA-07). A course
    with a ledger event this job has not read yet keeps its notices waiting: the event may be the correction (STA-12)."""
    at = iso(now())
    repo.lock(c)
    for r in repo.stale_notices(c, at, at[:10], NOTICES_RUN):
        repo.told(c, r["student_id"], r["course_id"], r["kind"], None)
    unread = journal.courses_changed_after(c, int(repo.pointer(c, SEQ) or 0), repo.due_courses(c, at))
    due = repo.due_notices(c, at, at[:10], sorted(unread), NOTICES_RUN)
    on = settings(c)["notices"]
    mutes = repo.prefs_of(c, sorted({r["student_id"] for r in due}))
    sent = 0
    for r in due:
        mute = mutes.get(r["student_id"], {}).get("mute")
        if not on or (isinstance(mute, list) and r["kind"] in mute):
            repo.told(c, r["student_id"], r["course_id"], r["kind"], None if not on else r["level"])
            continue
        store.notify(c, r["student_id"], "risk", T3("Davamiyyət xəbərdarlığı: {course}", course=r["course"] or ""),
                     T3("Ətraflı: Mənim həftəm"), LINK)
        repo.told(c, r["student_id"], r["course_id"], r["kind"], r["level"])
        sent += 1
    c.commit()
    return f"notices {sent}"


def sweep(c) -> str:
    """The job ``planner.sweep``: every course of the term in progress, from where the day's walk stopped."""
    if exam.open_count(c):
        raise jobs.Wait("waiting: an exam is open")
    day = now().date().isoformat()
    term = _live_term(c)
    place = repo.pointer(c, SWEEP) or {}
    if place.get("day") == day and place.get("done"):
        return "done today"
    after = place.get("after", 0) if place.get("day") == day else 0
    started, n = time.monotonic(), 0
    live = term is not None
    tid = term["id"] if term else 0
    if after == 0:                                     # once a day: the rows of a closed term's course
        keep = set()
        if live:
            last = 0
            while part := directory.term_course_ids(c, tid, last, 1000):
                keep.update(part)
                last = part[-1]
        repo.lock(c)
        for cid in repo.warning_courses(c):
            if cid not in keep:
                repo.drop_course(c, cid)
        repo.set_pointer(c, SWEEP, {"day": day, "after": 0})
        c.commit()
    while live:
        part = directory.term_course_ids(c, tid, after, SWEEP_PART)
        if not part:
            break
        for cid in part:
            refresh(c, cid)
            after, n = cid, n + 1
            repo.lock(c)
            repo.set_pointer(c, SWEEP, {"day": day, "after": after})
            c.commit()
        if time.monotonic() - started > BUDGET_S:
            raise jobs.Wait(f"waiting: {n} courses done, more to go")
    repo.lock(c)
    repo.set_pointer(c, SWEEP, {"day": day, "after": after, "done": True})
    c.commit()
    return f"courses {n}"


def digest(c) -> str:
    """The job ``planner.digest`` (N-03): from 08:00 until noon, once a day, to each active student who asked for it; a
    day with no class, deadline or block is marked and tells nothing; a student sitting an exam is left for a later run
    (STA-25). Numbers only: the e-mail copy (when the student chose e-mail) has no warnings' count, the push has no text
    at all (STA-23, STA-24)."""
    from . import service                               # here: the service imports this module
    t = now()
    if not DIGEST_FROM <= t.hour < DIGEST_UNTIL:
        return "waiting for the morning"
    if not settings(c)["notices"]:
        return "notices are off"
    if exam.open_count(c):
        raise jobs.Wait("waiting: an exam is open")
    day = t.date().isoformat()
    due = repo.digest_due(c, day, DIGEST_RUN)
    busy = exam.taking(c, due)
    counts = {sid: service.day_counts(c, {"id": sid, "role": "student"}, t.date()) for sid in due if sid not in busy}
    repo.lock(c)
    sent = 0
    for sid, k in counts.items():
        if k["lessons"] or k["deadlines"] or k["blocks"]:
            title = T3("Bu gün: {lessons} dərs, {deadlines} son tarix", lessons=k["lessons"], deadlines=k["deadlines"])
            body = T3("{blocks} hazırlıq bloku", blocks=k["blocks"])
            portal = T3("{blocks} hazırlıq bloku · {warnings} xəbərdarlıq", blocks=k["blocks"], warnings=k["warnings"]) if k["warnings"] else body
            store.notify(c, sid, "digest", title, portal, LINK, email=False)
            comms.notify_email(c, [sid], "digest", title, body, LINK)
            sent += 1
        repo.digest_given(c, sid, day)
    c.commit()
    return f"digests {sent} of {len(counts)}"


jobs.periodic("planner.warnings", timedelta(minutes=10), run)
jobs.periodic("planner.sweep", timedelta(days=1), sweep, at=datetime.strptime("04:30", "%H:%M").time())
jobs.periodic("planner.digest", timedelta(minutes=15), digest)
