"""The attendance journal (tasks/todo.md, Task 20): a lesson's list and marks, the teacher's edit window, corrections by a
department head with a reason, a substitute teacher, and each student's share of missed hours per course."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from ...core import config, ledger, perms, reqctx, tenant
from ...core.security import LIMITS
from ...core.web import HTTPError, an_id
from ...core.i18n import E, Lit, T3
from ...legacy import store
from ...legacy.store import audit, iso, notify, now
from ..integrity import service as integrity
from ..timetable import domain as timetable_rules
from ..timetable import service as timetable
from . import domain, repo, schemes, statements

READERS = ("admin", "academic_office", "leader", "office")          # see every course (a dean's office: its faculty's students)


def _today() -> str:
    return now().date().isoformat()


# ---------------------------------------------------------------- the grade ledger (Task 49, I-02, I-03)
GENESIS = "0" * 64
BATCH = 5000
EVENT_COLS = repo.EVENT_COLS              # the columns a ledger event's MAC covers (the nightly check verifies them)


def _cell(score, status: str, exam_id=None, attempt_no=None) -> str:
    """A score cell as the ledger holds it: canonical text, never a float."""
    v: dict = {"score": ledger.num(score), "status": status}
    if exam_id:
        v |= {"exam_id": exam_id, "attempt_no": attempt_no or 1}
    return ledger.canonical(v)


def _cell_of(r) -> str | None:
    return _cell(r["score"], r["status"], r.get("exam_id"), r.get("attempt_no")) if r else None


def _final_of(r) -> str | None:
    return ledger.canonical({"score": ledger.num(r["score"]), "letter": r["letter"], "passed": int(r["passed"])}) if r else None


def _marks_text(marks: dict) -> str:
    return ledger.canonical({str(k): v for k, v in marks.items()})


def _opening_of(r) -> str | None:
    return ledger.canonical({k: r[k] for k in ("held_hours", "unexcused_hours", "excused_hours", "as_of")}) if r else None


def _events(c, items: list[dict], start: bool = False) -> None:
    """Append to the grade ledger: the only writer of ``grade_events``. It runs inside the write transaction of the change
    it records, so both commit or roll back together, and reads the head under the write lock, so two writers never
    chain from one head. Each item names its kind and what changed; who acted comes from the request (an item's ``by``
    names the actor of a writer outside one: an import, an exam's release). An empty chain is started only by
    ``ensure_baseline``: a chain that vanished refuses every write (SA-06)."""
    if not items:
        return
    if not ledger.loaded():
        ledger.load(store.DATA, config.prod())
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    head = repo.event_head(c)
    if head is None and not start:
        raise HTTPError(503, "Qiymət dəftəri tapılmadı: yazı dayandırılıb. Tədris hissəsinə xəbər verin")
    seq, prev = (head["seq"], head["mac"]) if head else (0, GENESIS)
    x, kid, at = reqctx.get(), ledger.current(), iso(now())
    out = []
    for it in items:
        seq += 1
        f = dict.fromkeys(repo.EVENT_COLS)
        f.update(seq=seq, at=at, actor_id=x["actor_id"], actor_role=x["role"], session=x["session"], request_id=x["request_id"],
                 kid=kid, prev=prev)
        by = it.get("by")
        f.update({k: v for k, v in it.items() if k != "by"})
        if by is not None:
            f["actor_id"] = by
        f["mac"] = prev = ledger.mac(kid, f)
        out.append(f)
    repo.add_events(c, out)
    _observe(c, out)


def _observe(c, out: list[dict]) -> None:
    """The alert rules of the events just written (Task 49, I-23): the facts only the journal knows (who teaches or covers
    the course, who taught the lesson) are gathered here, the rules are the integrity module's."""
    if not any(e["actor_id"] is not None and e["kind"] not in ("genesis", "baseline") for e in out):
        return
    outside, seen = set(), {}
    for e in out:
        actor, cid = e["actor_id"], e["course_id"]
        if actor is None or not cid or e["kind"] not in integrity.WRITES:
            continue
        key = (actor, cid, e["lesson_id"] if e["kind"] == "attendance" else None)
        if key not in seen:
            seen[key] = _covers(c, actor, cid, e["kind"], e["lesson_id"])
        if not seen[key]:
            outside.add((actor, cid))
    integrity.observe(c, out, outside)


def _covers(c, actor: int, course_id: int, kind: str, lesson_id: int | None) -> bool:
    """Whether the actor of a score or a mark may write it: a teacher of the course (its head or a unit's), the lesson's own
    teacher (a substitute), or for a mark or an opening balance a department head covering the course."""
    if repo.teaches(c, actor, course_id):
        return True
    if kind == "attendance" and lesson_id and (repo.lesson(c, lesson_id) or {}).get("teacher_id") == actor:
        return True
    co = repo.course(c, course_id)
    return kind in ("attendance", "opening") and bool(co) and repo.dept_head_covers(c, actor, course_id, co.get("department_id"))


def ensure_baseline(c, sink_roots: bool = False) -> dict:
    """The ledger's start, once in a database's life (I-03, SA-06): when it holds no event and no root, and the outside
    folder (prod: ``sink_roots``) holds none either, a ``genesis`` event (each ledger table's row count and the SHA-256
    of its rows), then one ``baseline`` event per score, final grade, lesson's marks and opening balance, and the
    genesis root. A later start never writes one: a row without an event is a finding of the check (B4). A chain that
    is gone while a root remains is never restarted: every write is refused (``_events``) and the academic office,
    leadership and the security contact are told."""
    if repo.event_head(c):
        return {"events": 0}
    if repo.roots_count(c) or sink_roots:
        integrity.alert(c, "ledger_missing", "critical", detail="grade_events")
        return {"events": 0, "halted": True}
    counts, digest = {}, hashlib.sha256()
    for t in repo.STATE:
        counts[t] = 0
        digest.update(f"{t}\n".encode())
        for (text,) in repo.state_text(c, t):
            digest.update(text.encode() + b"\n")
            counts[t] += 1
    _events(c, [{"kind": "genesis", "new": ledger.canonical({"counts": counts, "sha256": digest.hexdigest()})}], start=True)
    n = 1 + _baseline(c)
    head = repo.event_head(c)
    integrity.anchor(c, "genesis", head["seq"], head["mac"])
    return {"events": n}


def _baseline(c) -> int:
    n, batch = 0, []

    def add(item):
        nonlocal n, batch
        batch.append({"kind": "baseline", **item})
        if len(batch) >= BATCH:
            _events(c, batch)
            n, batch = n + len(batch), []

    for r in repo.state_rows(c, "grades"):
        add({"user_id": r["user_id"], "course_id": r["course_id"], "component": r["component"], "new": _cell_of(dict(r))})
    for r in repo.state_rows(c, "final_grades"):
        add({"user_id": r["user_id"], "course_id": r["course_id"], "component": "final", "new": _final_of(r),
             "ref": None if r["course_id"] else f"final_grades#{r['id']}"})
    lesson, course = None, None
    marks: dict[int, str] = {}
    for r in repo.lesson_marks(c):
        if r["lesson_id"] != lesson and marks:
            add({"lesson_id": lesson, "course_id": course, "component": "attendance", "new": _marks_text(marks)})
            marks = {}
        lesson, course = r["lesson_id"], r["course_id"]
        marks[r["user_id"]] = r["status"]
    if marks:
        add({"lesson_id": lesson, "course_id": course, "component": "attendance", "new": _marks_text(marks)})
    for r in repo.state_rows(c, "attendance_opening"):
        add({"user_id": r["student_id"], "course_id": r["course_id"], "component": "opening", "new": _opening_of(r),
             "ref": f"attendance_opening#{r['id']}"})
    for r in repo.works(c):                         # MRG-SEC-1: a graded work of an upgraded database, as a later one is
        add({"kind": "work", "user_id": r["student_id"], "course_id": r["course_id"], "component": r["component"], "new": work_text(r),
             "ref": f"submission#{r['id']}"})
    _events(c, batch)
    return n + len(batch)


def record_restore(c, by: int, reason: str, from_seq: int, lost: dict, os_user: str) -> None:
    """Task 49 (SA-12): the database was restored from a backup and the outside roots name events after ``from_seq`` the
    chain no longer has. The ledger records the cut (who ordered it, why, the last root lost, who ran it on the host),
    and its root goes outside: the check then shows the lost range apart, never as clean."""
    _events(c, [{"kind": "restore", "by": by, "reason": reason, "ref": f"restore:{os_user}"[:200],
                 "new": ledger.canonical({"from_seq": from_seq, "lost": lost})}])
    head = repo.event_head(c)
    integrity.anchor(c, "restore", head["seq"], head["mac"])


def head_covers(c, uid: int, course_id: int, department_id: int | None) -> bool:
    """Whether a department head's grants cover the course (as for the journal; also a request's step, Task 46)."""
    return repo.dept_head_covers(c, uid, course_id, department_id)


def may_correct(c, user, course: dict) -> bool:
    """A department head whose grant covers the course (Checkpoint C, J1): a grant of its department, of its faculty or of
    the course itself; a department head with no grant, of the department the person belongs to. It corrects attendance
    after the teacher's window, opening balances and a lesson's substitute, never a score (Task 49, SA-04); the
    administrator never (Task 49, V6). ``course`` is a course row or a row of one (a lesson, an opening) with
    ``course_id``."""
    if not perms.has(user["role"], "journal.correct"):
        return False
    return repo.dept_head_covers(c, user["id"], course.get("course_id") or course["id"], course.get("department_id"))


def _audience(c, lessons: list[dict]):
    return timetable.audience(c, sorted({x["unit_id"] for x in lessons if x.get("unit_id")}))


def roster(c, les: dict) -> list[dict]:
    """The students on a lesson's list: an enrolment in force on its day, the unit's group and subgroup."""
    aud = _audience(c, [les])
    return [s for s in repo.enrolments(c, les["course_id"]) if timetable_rules.on_list(s, les, aud)]


def lesson_view(c, user, lid: int) -> dict | None:
    """The lesson, its list with the marks, and what this user may do; None when the user may not see it."""
    les = repo.lesson(c, lid)
    if not les:
        return None
    corrector = may_correct(c, user, les)
    mine = les["teacher_id"] == user["id"] or les["course_teacher"] == user["id"]
    if not (mine or corrector or user["role"] in ("admin", "academic_office", "leader")):
        return None
    rules = tenant.load(c)["journal"]
    cutover = rules["cutover_date"]
    before = bool(cutover and les["day"] <= cutover)
    window = domain.window_open(les["day"], les["end"], now(), rules["edit_hours"])
    teacher_may = les["teacher_id"] == user["id"] and window and not before
    held = les["status"] != "cancelled" and les["day"] <= _today()
    marks = repo.marks(c, lid)
    students = [{"id": s["id"], "full_name": s["full_name"], "student_no": s["student_no"], "group": s["grp"], "subgroup": s["subgroup"],
                 "status": (marks.get(s["id"]) or {}).get("status"), "source": (marks.get(s["id"]) or {}).get("source"),
                 "request_id": (marks.get(s["id"]) or {}).get("request_id")} for s in roster(c, les)]
    return {"lesson": {k: les[k] for k in ("id", "course_id", "course", "course_code", "day", "start", "end", "kind", "room", "status",
                                           "note", "teacher_id", "teacher", "academic_hours", "unit_id")},
            "students": students, "recorded": bool(marks), "before_cutover": before, "window_open": window, "corrector": corrector,
            "reader": not (mine or corrector),         # the academic office, leadership, the administrator: they read it (Task 49)
            "edit_hours": rules["edit_hours"], "can_mark": held and (teacher_may or corrector), "needs_reason": held and corrector and not teacher_may,
            "can_substitute": corrector and les["day"] >= _today() and les["status"] != "cancelled"}


def save_marks(c, user, lid: int, body) -> tuple[str, object]:
    """('ok', view) | ('missing', None) | ('forbidden', reason) | ('invalid', reason). Saving the same marks again changes
    nothing; an excused absence (an approved request) is never overwritten by a mark."""
    repo.begin(c)
    view = lesson_view(c, user, lid)
    if not view:
        return "missing", None
    if view["reader"]:                              # the academic office, leadership, the administrator: they read it (Task 49)
        return "forbidden", "Bu bölməyə giriş icazəniz yoxdur"
    if not view["can_mark"]:
        les = view["lesson"]
        if les["status"] == "cancelled" or les["day"] > _today():
            return "forbidden", E("Bu dərs keçirilməyib: davamiyyət yazılmır")
        if view["before_cutover"]:
            return "forbidden", E("Kəsid tarixinə qədərki dərsin davamiyyəti köhnə sistemdən idxal olunur; onu kafedra müdiri düzəldir")
        return "forbidden", E("Düzəliş müddəti ({n} saat) bitib: dəyişikliyi kafedra müdiri səbəb göstərməklə edir", n=view["edit_hours"])
    reason = " ".join(str(body.get("reason") or "").split())[:300]
    if view["needs_reason"] and len(reason) < 3:
        return "invalid", E("Düzəlişin səbəbini yazın")
    marks, rest, problem = domain.marks_input(body, {s["id"] for s in view["students"]})
    if problem:
        return "invalid", problem
    current = {s["id"]: s for s in view["students"]}
    if rest is not None:                            # «everyone else was here»: a first save only, its count checked (V8)
        others = [uid for uid in current if uid not in marks]
        if view["recorded"] or view["before_cutover"]:
            return "invalid", E("«Qalan hamı iştirak etdi» yalnız dərsin ilk qeydində verilir: sonra yalnız dəyişən tələbələr göndərilir")
        if rest != len(others):
            return "invalid", E("«Qalan hamı iştirak etdi» sayı siyahıya uyğun gəlmir: adı çəkilməyən {n} tələbədir", n=len(others))
        marks |= dict.fromkeys(others, "present")
    if any(m == "excused" and current[uid]["status"] != "excused" for uid, m in marks.items()):
        return "invalid", E("Qeyd iştirak, qayıb və ya gecikmə olmalıdır")          # 'excused' comes from an approved request
    changes = [(uid, current[uid]["status"], m) for uid, m in marks.items()
               if current[uid]["status"] != m and not (current[uid]["status"] == "excused" and current[uid]["request_id"])]
    if not view["corrector"] and any(current[uid]["source"] == "legacy" for uid, _, _ in changes):
        return "forbidden", E("İdxal olunmuş davamiyyəti yalnız kafedra müdiri səbəb göstərməklə dəyişir")
    if view["before_cutover"] and any(current[uid]["source"] != "legacy" for uid, _, _ in changes):
        # before the cut-over only imported rows count (Checkpoint C, J7): a new row there would change nothing
        return "forbidden", E("Kəsid tarixinə qədərki dərsin davamiyyəti köhnə sistemdən idxal olunur; onu kafedra müdiri düzəldir")
    if changes:                                     # Task 49: a closed or submitted statement, a closed term (I-11, I-15)
        co = repo.course(c, view["lesson"]["course_id"])
        enrolled = {s["id"]: s for s in repo.enrolments(c, co["id"])}
        statements.guard(c, co, [(enrolled.get(uid) or {"id": uid, "group_id": None}, "attendance") for uid, _, _ in changes])
        if view["needs_reason"]:                    # SA-23: a correction after the teacher's window asks the second factor
            _require_stepup(c, user, f"/api/journal/lessons/{lid}/attendance")
        _limit(c, user, "attendance", len(changes), co["id"])
        repo.write_marks(c, lid, [(uid, new) for uid, _, new in changes], user["id"], iso(now()))
        _events(c, [{"kind": "attendance", "course_id": view["lesson"]["course_id"], "lesson_id": lid, "component": "attendance",
                     "old": _marks_text({uid: old for uid, old, _ in changes}), "new": _marks_text({uid: new for uid, _, new in changes}),
                     "reason": reason or None, "ref": f"all_present:{rest}" if rest is not None else None}])
        refresh_finals(c, view["lesson"]["course_id"], [uid for uid, _, _ in changes])
        if view["needs_reason"] or any(old is not None for _, old, _ in changes):
            audit(c, user["id"], "attendance_corrected" if view["needs_reason"] else "attendance_changed", "lesson",
                  f"#{lid} · " + ", ".join(f"#{uid}: {old or '-'} → {new}" for uid, old, new in changes if old is not None or view["needs_reason"])
                  + (f" · {reason}" if reason else ""))
    return "ok", lesson_view(c, user, lid)


def substitute(c, user, lid: int, body) -> tuple[str, object]:
    """A department head names another teacher for one lesson, with a reason; the change is in the audit log."""
    les = repo.lesson(c, lid)
    if not les or not may_correct(c, user, les):
        return "missing", None
    tid = an_id(body.get("teacher_id"))
    new = repo.teacher(c, tid) if tid else None
    reason = " ".join(str(body.get("reason") or "").split())[:300]
    if not new:
        return "invalid", E("Müəllimi seçin")
    if len(reason) < 3:
        return "invalid", E("Əvəzetmənin səbəbini yazın")
    if les["status"] == "cancelled" or les["day"] < _today():
        return "invalid", E("Yalnız qarşıdakı dərsin müəllimi dəyişdirilir")
    repo.set_teacher(c, lid, new["id"], iso(now()))
    audit(c, user["id"], "lesson_substitute", "lesson", f"#{lid} · {les['course']} {les['day']} {les['start']} · "
                                                        f"#{les['teacher_id']} → #{new['id']} · {reason}")
    return "ok", lesson_view(c, user, lid)


# ---------------------------------------------------------------- standing
def course_standing(c, course_id: int, uid: int | None = None) -> list[dict]:
    """Each active student's standing in the course (one student with ``uid``): hours, share, status."""
    co = repo.course(c, course_id)
    if not co:
        return []
    term = timetable.term(c, co["term_id"])
    rules = _rules(c, co)
    att, cutover = rules["attendance"], rules["journal"]["cutover_date"]
    limit = domain.effective_limit(att["limit_percent"], _attendance_limit(c, co))
    lessons = [x for x in repo.course_lessons(c, course_id, term["teaching_start"], term["teaching_end"]) if x["status"] != "cancelled"] \
        if term else []
    aud = _audience(c, lessons)
    recs = repo.records(c, course_id, uid)
    opens = repo.openings(c, course_id, term["id"] if term else None, uid)
    today = _today()
    out = []
    lists: dict[tuple, tuple[list[dict], int]] = {}     # classmates share one lesson list and its held hours: made once, not per student
    for s in repo.enrolments(c, course_id, uid):
        cohort = (s["group_id"], s["subgroup"], s["begin_date"], s["end_date"])         # all that on_list reads of a student
        if cohort not in lists:
            mine = [x for x in lessons if timetable_rules.on_list(s, x, aud)]
            lists[cohort] = mine, sum(domain.hours(x) for x in mine if x["day"] <= today)
        mine, held = lists[cohort]
        opening = opens.get(s["id"])
        st = domain.standing(mine, {x["id"]: recs[(s["id"], x["id"])] for x in mine if (s["id"], x["id"]) in recs},
                             cutover=opening["as_of"] if opening else cutover, opening=opening,
                             excused_counts=att["excused_counts_toward_limit"], limit_percent=limit)
        out.append({"student_id": s["id"], "full_name": s["full_name"], "student_no": s["student_no"], "group": s["grp"],
                    "planned_lessons": len(mine), "opening_id": opening["id"] if opening else None,
                    "held_hours": held, **st})
    return out


# ---------------------------------------------------------------- for the student's planner (Task 54, W-02)
def changed_courses(c, after: int, limit: int, rows_at_most: int = 5000) -> tuple[list[tuple[int, int]], int]:
    """The courses with a ledger event after ``after`` (an attendance mark, a score, a work's return: every write of the
    academic record is one, Task 49), in the order of their first such event, at most ``limit``: ([(course, the seq
    before its first event)], the seq the reader may move to once every listed course is done). One read by the
    ledger's primary key, at most ``rows_at_most`` events."""
    out: dict[int, int] = {}
    last = after
    for e in repo.events_after(c, after, rows_at_most):
        cid = e["course_id"]
        if cid and cid not in out:
            if len(out) >= limit:
                return list(out.items()), e["seq"] - 1
            out[cid] = e["seq"] - 1
        last = e["seq"]
    return list(out.items()), last


def courses_changed_after(c, seq: int, cids: list[int]) -> set[int]:
    """Which of these courses the academic record changed in after a ledger seq (the planner's notices wait for them)."""
    return repo.courses_with_events_after(c, seq, cids)


def ledger_head(c) -> int:
    head = repo.event_head(c)
    return head["seq"] if head else 0


def planner_scores(c, course_id: int, standing: list[dict] | None = None) -> dict | None:
    """A course's published scores for the planner's score warnings (Task 54, W-01, STA-09): the scheme's columns, the
    university's pass mark and exam minimum, each student's published cells only (a draft is not there) and the
    attendance cell as the student's grade page shows it (the frozen one of a closed statement, else from ``standing``,
    the journal's ``course_standing`` of the course, read once by the caller)."""
    co = repo.course(c, course_id)
    if not co:
        return None
    cols, rules = columns(c, co), _rules(c, co)
    published: dict[int, dict] = {}
    for (uid, key), r in repo.grade_rows(c, course_id).items():
        if r["status"] == "published":
            published.setdefault(uid, {})[key] = r["score"]
    stand = standing if standing is not None else course_standing(c, course_id)
    frozen = repo.frozen_attendance(c, course_id)
    att = {s["student_id"]: frozen[s["student_id"]] if s["student_id"] in frozen else _attendance_cell(c, co, cols, s, rules)
           for s in stand}
    g = rules["grading"]
    return {"course": co["name"], "cols": [{k: x[k] for k in ("key", "name", "max", "kind")} for x in cols], "pass_mark": g["pass_mark"],
            "exam_min": (g.get("exam") or {}).get("min") or 0, "scores": published, "attendance": att}


def can_read_course(c, user, course_id: int) -> bool:
    co = repo.course(c, course_id)
    return bool(co) and (user["role"] in READERS or repo.teaches(c, user["id"], course_id) or may_correct(c, user, co))


def has_scores(c, course_id: int) -> bool:
    """A score is entered in the course (a published syllabus that changes its scheme then needs a permission, Task 25)."""
    return bool(repo.graded(c, [course_id]))


def graded_of(c, course_ids: list[int]) -> set[int]:
    """Of these courses, those with a score entered: one read for a page of the syllabus queue."""
    return repo.graded(c, sorted(set(course_ids)))


def planned_until(c, student_id: int, course_id: int, as_of: str) -> int | None:
    """The hours Zəka planned for a student in a course up to ``as_of`` (an import compares the held hours with it)."""
    co = repo.course(c, course_id)
    term = timetable.term(c, co["term_id"]) if co else None
    if not term:
        return None
    lessons = [x for x in repo.course_lessons(c, course_id, term["teaching_start"], min(as_of, term["teaching_end"]))
               if x["status"] != "cancelled"]
    aud = _audience(c, lessons)
    s = repo.enrolments(c, course_id, student_id)
    return sum(domain.hours(x) for x in lessons if s and timetable_rules.on_list(s[0], x, aud))


def correct_opening(c, user, oid: int, body) -> tuple[str, object]:
    repo.begin(c)                               # an hour the body leaves out keeps the row's own value
    o = repo.opening(c, oid)
    if not o or not may_correct(c, user, o):
        return "missing", None
    values = {}
    for k in ("held_hours", "unexcused_hours", "excused_hours"):
        v = body.get(k, o[k])
        if type(v) is not int or not 0 <= v <= 5000:
            return "invalid", E("Saatlar 0 ilə 5000 arasında tam ədəd olmalıdır")
        values[k] = v
    if values["unexcused_hours"] + values["excused_hours"] > values["held_hours"]:
        return "invalid", E("Buraxılmış saatlar keçilmiş saatlardan çox ola bilməz")
    reason = " ".join(str(body.get("reason") or "").split())[:300]
    if len(reason) < 3:
        return "invalid", E("Düzəlişin səbəbini yazın")
    co = repo.course(c, o["course_id"])
    statements.guard(c, co, [(next(iter(repo.enrolments(c, co["id"], o["student_id"])), {"id": o["student_id"], "group_id": None}),
                              "attendance")])
    repo.update_opening(c, oid, values, iso(now()))
    _events(c, [{"kind": "opening", "user_id": o["student_id"], "course_id": o["course_id"], "component": "opening",
                 "old": _opening_of(o), "new": _opening_of({**o, **values}), "reason": reason, "ref": f"attendance_opening#{oid}"}])
    refresh_finals(c, o["course_id"], [o["student_id"]])
    audit(c, user["id"], "opening_corrected", "attendance_opening",
          f"#{oid} · " + ", ".join(f"{k}: {o[k]} → {values[k]}" for k in values if o[k] != values[k]) + f" · {reason}")
    return "ok", {**o, **values}


def teacher_lessons(c, user, day: str | None) -> list[dict]:
    d = day or _today()
    first = (now().date() - timedelta(days=14)).isoformat() if not day else d
    return repo.lessons_of_teacher(c, user["id"], first, d)


# ---------------------------------------------------------------- grades (Task 21)
def columns(c, co: dict) -> list[dict]:
    """The course's components: the published syllabus's scheme (Task 25), the university's until there is one."""
    return domain.scheme(course_grading(c, co))


def _rules(c, co: dict) -> dict:
    """The university's rules a course is computed by: its term's frozen grading and attendance rules once the term has a
    published score (Task 49, I-15), the settings as they are until then."""
    return schemes.term_rules(c, co.get("term_id"))


def term_rules(c, co: dict) -> dict:
    """``_rules`` for another module: what a course's syllabus is checked and published by (syllabus/service.py)."""
    return _rules(c, co)


def _attendance_limit(c, co: dict):
    snap = schemes.course_snapshot(c, co)
    return snap["attendance_limit"] if snap else co.get("attendance_limit")


def course_grading(c, co: dict) -> dict:
    """The grading scheme a course is marked by: the components and exam of its published syllabus; the pass mark,
    the letter scale and the exam minimum are always the university's. Once the course has a published score, the
    scheme frozen then (Task 49, I-15): a later syllabus or setting changes it only through ``rescheme``."""
    snap = schemes.course_snapshot(c, co)
    if snap:
        return snap["grading"]
    return schemes.live_grading(c, co)


def _on_units(c, units: list[dict], students: list[dict]) -> set[int]:
    """The students on the lists of these units (their groups and subgroups)."""
    aud = timetable.audience(c, [u["id"] for u in units])
    return {s["id"] for s in students if any(timetable_rules.attends(s, *aud[u["id"]]) for u in units)}


def course_students(c, course_id: int) -> set[int]:
    return {s["id"] for s in repo.enrolments(c, course_id)}


def scope_students(c, user, course_id: int) -> set[int] | None:
    """The course's students whose records this user reads (Task 49, S1): None for every one of them (the course's own
    teacher, a teacher of its lecture, a department head covering it, the offices and leadership: a dean's office is
    limited to its faculty's students by its routes); else the students on the lists of the user's own units of the
    course, a seminar's or a lab's group; an empty set for anyone else. The grade table, its log and the standing read
    through it; classwork's lists read ``unit_scope``, the narrower rule of whose scores one writes (Task 50)."""
    co = repo.course(c, course_id)
    if not co:
        return set()
    if user["role"] in READERS or co["teacher_id"] == user["id"] or may_correct(c, user, co):
        return None
    if user["role"] not in ("teacher", "dept_head"):
        return set()
    mine = repo.units_of(c, course_id, user["id"])
    if any(u["kind"] == "lecture" for u in mine):
        return None
    return _on_units(c, mine, repo.enrolments(c, course_id)) if mine else set()


def writable(c, user, co: dict, students: list[dict]) -> set[int]:
    return _writable(c, user, co, students)


def _writable(c, user, co: dict, students: list[dict]) -> set[int]:
    """The students whose scores this user writes: the students on the lists of their own units of the course (all of them
    for the course's teacher when the course has no units). Nobody else writes a score: not a department head, whose
    correction of a closed statement is a request (Task 49, SA-04), nor the administrator (V6)."""
    sc = unit_scope(c, user, co)
    return {s["id"] for s in students if any(timetable_rules.attends(s, groups, sub) for groups, sub in sc)} if sc else set()


def unit_scope(c, user, co: dict) -> list[tuple[list[int], int | None]] | None:
    """The groups and subgroup of each of the user's own units of the course: whose scores the user writes (``_writable``)
    and whose classwork a teacher reaches (Task 50, ``classwork.service.scope``: its lists, queues and counts read these as
    one SQL condition; SA-37). [([], None)], every student, for the course's teacher when the course has no units; None
    for anyone else."""
    if user["role"] not in ("teacher", "dept_head"):
        return None
    mine = repo.units_of(c, co["id"], user["id"])
    if not mine:
        return [([], None)] if co["teacher_id"] == user["id"] and not repo.units_of(c, co["id"]) else None
    aud = timetable.audience(c, [u["id"] for u in mine])
    return [aud[u["id"]] for u in mine]


def _attendance_cell(c, co: dict, cols: list[dict], standing: dict | None, rules: dict | None = None) -> float | None:
    col = next((x for x in cols if x["kind"] == "attendance"), None)
    if not col or not standing:
        return None
    return domain.attendance_score(standing, col["max"], (rules or _rules(c, co))["attendance"]["points_rule"])


def _result(c, cols: list[dict], cells: dict, attendance: float | None, rules: dict) -> dict:
    """The outcome by the columns' own components and exam (a course's published scheme or the university's) and the
    pass mark, letter scale and exam minimum the course is computed by (``course_grading``)."""
    base = rules["grading"]
    exam_col = next(x for x in cols if x["kind"] == "exam")
    grading = {**base, "components": [{"name": x["key"], "max": x["max"]} for x in cols if x["kind"] != "exam"],
               "exam": {**base["exam"], "name": exam_col["key"], "max": exam_col["max"]}}
    scores = {x["key"]: (attendance if x["kind"] == "attendance" else cells.get(x["key"])) for x in cols if x["kind"] != "exam"}
    exam = next((cells.get(x["key"]) for x in cols if x["kind"] == "exam"), None)
    return tenant.outcome(scores, exam, grading)


def grade_table(c, user, course_id: int) -> dict | None:
    """The course's grade table for staff: every component, drafts included, with what this user may write."""
    co = repo.course(c, course_id)
    if not co or not can_read_course(c, user, course_id):
        return None
    cols = columns(c, co)
    scope = scope_students(c, user, course_id)
    students = [s for s in repo.enrolments(c, course_id) if scope is None or s["id"] in scope]      # S1: a seminar's own group
    rows_ = {k: v for k, v in repo.grade_rows(c, course_id).items() if scope is None or k[0] in scope}
    stand = {x["student_id"]: x for x in course_standing(c, course_id)}
    frozen_att = repo.frozen_attendance(c, course_id)
    writable = _writable(c, user, co, students)
    rules = _rules(c, co)
    st = statements.state(c, course_id)
    exam_key = next(x["key"] for x in cols if x["kind"] == "exam")
    out = []
    for s in students:
        cells = {x["key"]: rows_.get((s["id"], x["key"])) for x in cols if x["kind"] != "attendance"}
        att = frozen_att[s["id"]] if s["id"] in frozen_att else _attendance_cell(c, co, cols, stand.get(s["id"]), rules)
        # Task 49: why a cell is not written now (closed, submitted, enrolled after the close), and an online exam's cell
        # is changed on the exam's page (V1) unless an open retake sheet names the student
        locks = {k: statements.blocked(st, s, k) for k in cells}
        out.append({"id": s["id"], "full_name": s["full_name"], "student_no": s["student_no"], "group": s["grp"], "group_id": s["group_id"] or 0,
                    "writable": s["id"] in writable,
                    "cells": {k: ({"score": v["score"], "status": v["status"], "source": v["source"], "exam_id": v["exam_id"]} if v else None)
                              for k, v in cells.items()},
                    "blocked": {k: v for k, v in locks.items() if v},
                    "retake": bool(statements.retake_open(st, s["id"], (cells.get(exam_key) or {}).get("attempt_no"))),
                    "attendance": att, "result": _result(c, cols, {k: v["score"] if v else None for k, v in cells.items()}, att, rules)})
    drafts = sum(1 for r in rows_.values() if r["status"] == "draft")
    return {"course": {k: co[k] for k in ("id", "code", "name", "credits")}, "columns": cols, "students": out, "drafts": drafts,
            "corrector": may_correct(c, user, co), "groups": statements.groups_view(c, co, students),
            "term_closed": statements.term_closed(c, co), "overdue": statements.overdue(c, co)}


def save_grades(c, user, course_id: int, body, answer: bool = True) -> tuple[str, object]:
    """('ok', table) | ('missing', None) | ('forbidden', reason) | ('invalid', reason) | ('cells', errors). A new score is a
    draft; a change of a published one needs a reason (Task 49: ten meaningful characters) and goes to the grade journal,
    and the student is told. A closed, submitted or overdue statement, a closed term and an online exam's cell refuse the
    write with their code (403) before anything is written. With ``answer`` the scores are committed and the table is
    read after them: it counts the whole course's attendance, which the write lock must not wait for."""
    repo.begin(c)
    co = repo.course(c, course_id)
    if not co or not can_read_course(c, user, course_id):
        return "missing", None
    cells = body.get("cells")
    if not isinstance(cells, list) or len(cells) > 5000:
        return "invalid", E("Xanalar siyahı kimi göndərilməlidir")
    cols = {x["key"]: x for x in columns(c, co)}
    scope = scope_students(c, user, course_id)
    students = {s["id"]: s for s in repo.enrolments(c, course_id) if scope is None or s["id"] in scope}
    mine = _writable(c, user, co, list(students.values()))
    errors: list[dict] = []
    todo: list[tuple[int, dict, float | None]] = []
    for cell in cells:
        if not isinstance(cell, dict):
            return "invalid", E("Xanalar siyahı kimi göndərilməlidir")
        sid, key = cell.get("student_id"), cell.get("component")
        col, s = cols.get(key) if isinstance(key, str) else None, students.get(sid) if isinstance(sid, int) else None
        if not col or not s:
            errors.append({"student_id": sid, "component": key, "reason": E("Belə tələbə və ya komponent yoxdur")})
            continue
        if col["kind"] == "attendance":
            errors.append({"student_id": sid, "component": key, "reason": E("Davamiyyət balı jurnaldan hesablanır: cədvələ yazılmır")})
            continue
        if s["id"] not in mine:
            return "forbidden", E("Bu tələbə sizin tədris vahidinizin siyahısında deyil")
        value, problem = domain.cell_value(cell.get("score"), col["max"])
        if problem:
            errors.append({"student_id": sid, "component": key, "reason": problem})
            continue
        todo.append((s["id"], col, value))
    if errors:
        return "cells", errors
    reason = " ".join(str(body.get("reason") or "").split())[:300]
    rows_ = repo.grade_rows(c, course_id)
    todo = list(dict(((sid, col["key"]), (sid, col, v)) for sid, col, v in todo).values())   # one cell twice: the last wins
    todo = [(sid, col, v) for sid, col, v in todo if not ((cur := rows_.get((sid, col["key"]))) and cur["score"] == v)]
    st = statements.state(c, course_id)
    statements.guard(c, co, [(students[sid], col["key"]) for sid, col, _ in todo])
    # an open retake sheet names the student: the exam cell takes the new attempt's score, a draft until it is published
    retakes = {sid: m for sid, col, _ in todo if col["kind"] == "exam"
               and (m := statements.retake_open(st, sid, (rows_.get((sid, col["key"])) or {}).get("attempt_no")))}
    for sid, col, _ in todo:                    # V1: an online exam's score changes on the exam's page, never here
        cur = rows_.get((sid, col["key"]))
        if col["kind"] == "exam" and cur and cur["exam_id"] and sid not in retakes:
            raise HTTPError(403, E("Onlayn imtahanın balı jurnalda dəyişmir: onu imtahan səhifəsində yenidən qiymətləndirin"), code="exam_cell")
    published_changes = [(sid, col, v) for sid, col, v in todo if (cur := rows_.get((sid, col["key"]))) and cur["status"] == "published"
                         and not (col["kind"] == "exam" and sid in retakes)]
    if published_changes:
        problem = domain.reason_problem(reason)
        if problem:
            return "invalid", problem
        if statements.overdue(c, co):           # SA-15: past the term's end + 14 days, a published value waits for a correction
            raise HTTPError(403, statements.OVERDUE, code="statement_overdue")
        _require_stepup(c, user, f"/api/journal/courses/{course_id}/grades")     # SA-23: a draft asks none
    _limit(c, user, "grade_change", len(published_changes), course_id)
    _limit(c, user, "grade_draft", len(todo) - len(published_changes), course_id)
    at = iso(now())
    touched, events = set(), []
    for sid, col, v in todo:
        cur = rows_.get((sid, col["key"]))
        retake = retakes.get(sid) if col["kind"] == "exam" else None
        status = "published" if cur and cur["status"] == "published" and not retake else "draft"
        repo.put_grade(c, sid, course_id, col["key"], v, col["max"], status, user["id"], at, retake["attempt_no"] if retake else None)
        events.append({"kind": "change" if status == "published" else "draft", "user_id": sid, "course_id": course_id,
                       "component": col["key"], "old": _cell_of(cur), "reason": reason if status == "published" else None,
                       "new": _cell(v, status, None if retake else cur and cur["exam_id"],
                                    retake["attempt_no"] if retake else cur and cur["attempt_no"])})
        if status == "published":
            repo.add_change(c, sid, course_id, col["key"], cur["score"] if cur else None, v, user["id"], reason, at)
            touched.add(sid)
    _events(c, events)
    refresh_finals(c, course_id, touched)
    if published_changes:
        audit(c, user["id"], "grades_changed", "course", f"#{course_id} · {len(published_changes)} · {reason}")
    if touched:                                                     # a published score changed: other systems hear it (Task 37)
        _published(c, course_id, len(touched))
        # a cell published empty held no score: its first score is a publication, not a change (DAY-2)
        had = {sid for sid, col, _ in published_changes if rows_[(sid, col["key"])]["score"] is not None}
        tell_students(c, co, sorted(had))
        if answer:                              # otherwise the caller tells (a returned work has its own notice)
            tell_published(c, co, sorted({sid for sid, _, v in published_changes if v is not None} - had))
    if not answer:
        return "ok", None
    c.commit()
    return "ok", grade_table(c, user, course_id)


def _require_stepup(c, user, what: str) -> None:
    from ...legacy.common import require_stepup                 # here: the common layer reads the journal's modules
    require_stepup(c, user, what)


LIMITED = E("Bu qədər yazı qısa müddətdə qəbul edilmir: bir qədər sonra yenidən cəhd edin. Tədris hissəsinə xəbər verildi.")


def _limit(c, user, name: str, cells: int, course_id: int) -> None:
    """Task 49 (I-20, SA-33): the cells one account writes are counted across its sessions and the workers (``LIMITS``);
    a request over its limit writes nothing (429 with Retry-After) and is an alert. Called before the request's first
    write: the limiter takes the database's lock in a transaction of its own."""
    if not cells or not user or not user.get("id"):
        return
    lim, busy = LIMITS[name], c.in_transaction      # another module's change already writes (an assignment graded first)
    if lim.hit(user["id"], cells, conn=c if busy else None):
        return

    def alert(c_):
        integrity.alert(c_, "rate_limited", "high", actor_id=user["id"], course_id=course_id, detail=f"{name} · {cells}")
    if not busy:                                    # the refusal is kept now; with another module's write pending, once it rolled back
        alert(c)
        c.commit()
    raise HTTPError(429, LIMITED, headers=[("Retry-After", str(int(lim.window)))], kept=alert if busy else None)


def guard_published_change(c, user, course_id: int, cells: int) -> None:
    """What a published score's change passes outside the grade table too (an online exam's regrade, Task 49 review):
    past the term's end plus OVERDUE_DAYS it waits for a correction (SA-15), and it counts on the account's limit (I-20)."""
    if statements.overdue(c, repo.course(c, course_id)):
        raise HTTPError(403, statements.OVERDUE, code="statement_overdue")
    _limit(c, user, "grade_change", cells, course_id)


def tell_students(c, co: dict, uids: list[int]) -> None:
    """A published score of the course changed (Task 49, I-16): each student is told in the portal and by e-mail, once an
    hour per course; a later change that hour only raises the count of that notice. The notice names the course's code
    only, never a score, a reason or who changed it (SA-28: e-mail and push leave the system)."""
    t = now()
    link = f"/student/grades?course={co['id']}"
    title = T3("{code} fənnində dərc olunmuş balınız dəyişdi", code=Lit(co["code"]))
    for uid in uids:
        n = repo.changes_since(c, uid, co["id"], iso(t - timedelta(hours=1)))
        body = T3("Dəyişiklik sayı: {n}. Sistemə daxil olub baxın.", n=max(n, 1))
        if not repo.bump_notice(c, uid, "grade_change", link, iso(t - timedelta(hours=1)), body):
            notify(c, [uid], "grade_change", title, body, link)


def tell_published(c, co: dict, uids: list[int]) -> None:
    """A first score of these students was published (DAY-5): one notice per course and publication, the course's code
    only (SA-28), like a returned work's."""
    if uids:
        notify(c, uids, "grade", T3("{code} fənnində balınız dərc olundu", code=Lit(co["code"])), T3("Sistemə daxil olub baxın."),
               f"/student/grades?course={co['id']}")


def _published(c, course_id: int, n: int):
    from ..integration import webhooks                          # here: integration reads the journal
    co = repo.course(c, course_id)
    webhooks.emit(c, "grade.published", {"course_id": course_id, "course_code": co["code"] if co else None, "scores": n})


def publish_grades(c, user, course_id: int) -> tuple[str, object]:
    repo.begin(c)                               # a draft saved between this read and the publication would go out unchecked
    co = repo.course(c, course_id)
    if not co or not can_read_course(c, user, course_id):
        return "missing", None
    enrolled = {s["id"]: s for s in repo.enrolments(c, course_id)}
    mine = _writable(c, user, co, list(enrolled.values()))
    if not mine:
        return "forbidden", E("Bu fənndə sizin tədris vahidinizin tələbəsi yoxdur")
    drafts = [(uid, comp) for (uid, comp), r in repo.grade_rows(c, course_id).items() if r["status"] == "draft" and uid in mine]
    statements.guard(c, co, [(enrolled[uid], comp) for uid, comp in drafts])
    waiting: list[tuple[int, str]] = []         # a graded work not returned yet, nothing else in the cell: it stays a draft (DAY-2)
    if drafts:
        schemes.ensure(c, co, user["id"])                       # the term's and the course's rules freeze at the first score (I-15)
        from ..classwork import service as classwork            # here: classwork writes its totals through this module
        held = classwork.returned_totals(c, co, drafts)
        waiting = [k for k, v in held.items() if v is None]
        held = {k: v for k, v in held.items() if v is not None}
        if held:                # SEC-MRG-A: a draft holding a work not returned yet is published with the returned works' total
            status, value = save_grades(c, user, course_id, {"cells": [{"student_id": u, "component": k, "score": v}
                                                                     for (u, k), v in held.items()]}, answer=False)
            if status != "ok":
                return ("invalid", value[0]["reason"]) if status == "cells" else (status, value)  # type: ignore[index]
    cells = repo.publish(c, course_id, sorted(mine), iso(now()), waiting)
    _events(c, [{"kind": "publish", "user_id": x["user_id"], "course_id": course_id, "component": x["component"],
                 "old": _cell(x["score"], "draft", x["exam_id"], x["attempt_no"]),
                 "new": _cell(x["score"], "published", x["exam_id"], x["attempt_no"])} for x in cells])
    changed = sorted({x["user_id"] for x in cells})
    refresh_finals(c, course_id, changed)
    audit(c, user["id"], "grades_published", "course", f"#{course_id} · {len(changed)}")
    if changed:
        _published(c, course_id, len(changed))
        from ..classwork import service as classwork
        told = classwork.told_cells(c, co, cells)               # «işiniz qaytarıldı» has already said it
        tell_published(c, co, sorted({x["user_id"] for x in cells if x["score"] is not None and (x["user_id"], x["component"]) not in told}))
        st = statements.state(c, course_id)
        if statements.overdue(c, co) and any(not statements.retake_open(st, uid, 1) for uid in changed):
            # SA-15: an empty cell first published after the deadline is allowed, and told (a retake sheet's score is not late)
            integrity.alert(c, "after_close", "high", actor_id=user["id"], course_id=course_id, detail=f"publish · {len(cells)}")
    c.commit()                                  # the answer's table is read without the lock (``save_grades``)
    return "ok", {**(grade_table(c, user, course_id) or {}), "held": len(waiting)}


def excuse(c, by: int, request_id: int, student_id: int, lesson_ids: list[int]) -> list[int]:
    """The effect ``attendance.excuse`` of an approved absence excuse (Task 46): the absences become excused, with who and
    when (an export --since sees them, Task 37), and the final grades they move are recomputed. Returns the lessons whose
    absence was excused (an absence corrected meanwhile is not)."""
    if not lesson_ids:
        return []
    changed = repo.excuse(c, request_id, student_id, lesson_ids, by, iso(now()))
    _events(c, [{"kind": "excuse", "by": by, "user_id": student_id, "course_id": cid, "lesson_id": lid, "component": "attendance",
                 "old": _marks_text({student_id: "absent"}), "new": _marks_text({student_id: "excused"}), "ref": f"request#{request_id}"}
                for lid, cid in sorted(changed.items())])
    for cid in sorted(set(changed.values())):
        refresh_finals(c, cid, [student_id])
    return sorted(changed)


# ---------------------------------------------------------------- records of the old system (Task 38)
def import_mark(c, lesson_id: int, student_id: int, status: str, as_of: str, by: int | None, at: str, course_id: int,
                reason: str | None = None) -> int:
    """One lesson record of the old system up to the cut-over: source ``legacy`` with the export's date; the row's key."""
    old = repo.mark_of(c, lesson_id, student_id)
    rid = repo.put_legacy_mark(c, lesson_id, student_id, status, as_of, by, at)
    _events(c, [{"kind": "import", "by": by, "user_id": student_id, "lesson_id": lesson_id, "course_id": course_id, "component": "attendance",
                 "old": _marks_text({student_id: old["status"]}) if old else None, "new": _marks_text({student_id: status}), "reason": reason}])
    return rid


def import_grade(c, rid: int | None, v: dict, by: int | None, reason: str, as_of: str | None, at: str) -> int:
    """An imported score (Task 21; Task 49 routes it here): written as ``legacy`` and published, but a teacher's draft stays
    a draft until the teacher publishes it; a changed published score is in the grade journal like the table's own."""
    prior = repo.grade_rows(c, v["course_id"], v["user_id"]).get((v["user_id"], v["component"]))
    status = prior["status"] if prior and prior["status"] != "published" else "published"
    rid = repo.import_grade(c, v, status, by, reason, as_of, at)
    changed = prior is not None and prior["status"] == "published" and prior["score"] != v["score"]
    if prior is not None and changed:
        repo.add_change(c, v["user_id"], v["course_id"], str(v["component"]), prior["score"], v["score"], by, reason, at)
    _events(c, [{"kind": "import", "by": by, "user_id": v["user_id"], "course_id": v["course_id"], "component": v["component"],
                 "old": _cell_of(prior), "new": _cell(v["score"], status, prior and prior["exam_id"], prior and prior["attempt_no"]),
                 "reason": reason}])          # the row keeps an exam's reference it had (repo.import_grade): so does the event
    if changed:                                                 # I-16 (INT-R7): an import's overwrite is told like the table's own
        tell_students(c, repo.course(c, v["course_id"]), [v["user_id"]])
    return rid


def import_opening(c, rid: int | None, v: dict, by: int | None, reason: str, at: str) -> int:
    """An imported opening balance of attendance hours (Task 20; Task 49 routes it here)."""
    prior = repo.opening_row(c, rid) if rid is not None else None
    rid = repo.put_opening(c, rid, v, at)
    _events(c, [{"kind": "import", "by": by, "user_id": v["student_id"], "course_id": v["course_id"], "component": "opening",
                 "old": _opening_of(prior), "new": _opening_of(v), "reason": reason, "ref": f"attendance_opening#{rid}"}])
    return rid


def legacy_pairs(c) -> dict[tuple[int, int], str]:
    """(student, course) -> the day of their first lesson record of the old system: an opening balance dated on or after
    it would count those records twice."""
    return repo.legacy_pairs(c)


def hours_of(c, marks: list[int], openings: list[int]) -> dict[str, list[int]]:
    """The hours Zəka holds in these imported records, per student and course (the reconciliation, Task 38)."""
    return repo.hours_of(c, marks, openings)


def imported_hours(c, course_id: int) -> dict[int, tuple[int, int]]:
    """{student: (unexcused, excused)} hours of the course's imported records, for the reconciliation."""
    return repo.imported_hours(c, course_id)


def put_history(c, rid: int | None, v: dict, at: str, by: int | None = None, reason: str | None = None) -> int:
    """A final grade of a term before Zəka; the letter and the pass mark are the university's."""
    grading = tenant.load(c)["grading"]
    prior = repo.final_row(c, rid) if rid is not None else None
    row_ = {**v, "letter": tenant.letter(v["score"], grading["scale"]), "passed": int(v["score"] >= grading["pass_mark"])}
    rid = repo.put_history(c, rid, row_, at)
    _events(c, [{"kind": "import", "by": by, "user_id": v["user_id"], "component": "final", "old": _final_of(prior), "new": _final_of(row_),
                 "reason": reason, "ref": f"final_grades#{rid}"}])
    return rid


def refresh_final(c, uid: int, course_id: int):
    refresh_finals(c, course_id, [uid])


def refresh_finals(c, course_id: int, uids) -> list[int]:
    """The students' final grades in the course from the published scores and the journal's attendance: written once the
    exam is in, removed when not. A scheme with an attendance component and no attendance to count it from (no lesson
    held, no opening balance) gives no final grade: missing is not zero (Checkpoint C, J2). Called after every change
    that moves a total: a score, a mark, an opening balance, an excuse, the university's rules (J3). A final grade a closed
    statement locks is never recomputed (Task 49, I-11: a cancelled lesson or a changed setting moves no closed row).
    Returns the students whose final grade changed."""
    uids = set(uids)
    co = repo.course(c, course_id) if uids else None
    if not co:
        return []
    locks = repo.locks_of(c, course_id)
    uids = {u for u in uids if (u, "final") not in locks}
    has_attendance = any(x["kind"] == "attendance" for x in columns(c, co))
    t = repo.term(c, co["term_id"])
    before, events = repo.finals_for(c, course_id, uids), []
    for uid, (att, res) in published_results(c, co, uids).items():
        old = _final_of(before.get(uid))
        if res["total"] is None or (has_attendance and att is None):
            if old:
                repo.drop_final(c, uid, course_id)
                events.append({"kind": "final_drop", "user_id": uid, "course_id": course_id, "component": "final", "old": old})
            continue
        v = {"user_id": uid, "course_id": course_id, "term_id": co["term_id"], "term_name": t["name"] if t else "—",
             "term_name_en": t["name"] if t else None, "term_start": t["teaching_start"] if t else None,
             "course_code": co["code"], "course_name": co["name"], "course_name_en": None, "credits": co["credits"] or 0,
             "score": res["total"], "letter": res["letter"], "passed": int(bool(res["passed"])), "published_at": iso(now())}
        repo.upsert_final(c, v)
        if _final_of(v) != old:
            events.append({"kind": "final", "user_id": uid, "course_id": course_id, "component": "final", "old": old, "new": _final_of(v)})
    _events(c, events)
    return sorted(who for e in events if isinstance(who := e["user_id"], int))


def published_results(c, co: dict, uids, exams: dict[int, float | None] | None = None) -> dict[int, tuple[float | None, dict]]:
    """(attendance cell, result) of each student from the published scores, as ``student_grades`` gives one student's,
    in a fixed number of queries for any number of students (Checkpoint D, AR-4). Task 49 review: the attendance a closed
    statement locks is that statement's frozen value, never today's lessons (INT-R4); a student with no published exam
    score keeps the exam of their latest closed statement row (a retake not sat or not yet published leaves the earlier
    result in force, INT-R1); ``exams`` ({student: points}) stands for the exam cell (a sheet's own attempt)."""
    uids = set(uids)
    if not uids:
        return {}
    cols, rules = columns(c, co), _rules(c, co)
    exam_key = next(x["key"] for x in cols if x["kind"] == "exam")
    one = next(iter(uids)) if len(uids) == 1 else None
    published: dict[int, dict] = {}
    for (uid, key), r in repo.grade_rows(c, co["id"], one).items():
        if uid in uids and r["status"] == "published":
            published.setdefault(uid, {})[key] = r["score"]
    stand = {x["student_id"]: x for x in course_standing(c, co["id"], one)}
    frozen_att = repo.frozen_attendance(c, co["id"], one)
    exams = exams or {}
    earlier = repo.frozen_exams(c, co["id"], one) if any(u not in exams and published.get(u, {}).get(exam_key) is None for u in uids) else {}
    out = {}
    for uid in uids:
        att = frozen_att[uid] if uid in frozen_att else _attendance_cell(c, co, cols, stand.get(uid), rules)
        cells = published.get(uid, {})
        if uid in exams:
            cells = {**cells, exam_key: exams[uid]}
        elif cells.get(exam_key) is None and uid in earlier:
            cells = {**cells, exam_key: earlier[uid]}
        out[uid] = (att, _result(c, cols, cells, att, rules))
    return out


def rescheme(c, course_id: int) -> None:
    """A course's scheme changed by its syllabus published again over scores (Task 49, I-15, N1; syllabus/service.py): the
    course's frozen scheme is replaced (its old and new value in the grade ledger), the final grades follow, and each one
    that moved is an alert. Refused (409, the whole publication with it) once a statement of the course is closed."""
    co = repo.course(c, course_id)
    if not co:
        return
    if repo.has_closed_statement(c, course_id) or statements.term_closed(c, co):
        raise HTTPError(409, E("Fənnin bağlanmış cədvəli var: onun qiymətləndirmə sxemi artıq dəyişmir"), code="statement_closed")
    schemes.replace_course(c, co)
    actor = reqctx.get()["actor_id"]
    for _ in refresh_finals(c, course_id, [s["id"] for s in repo.enrolments(c, course_id)]):
        integrity.alert(c, "scheme_change", "high", actor_id=actor, course_id=course_id, detail="final")


def refresh_all_finals(c) -> None:
    """Every course's final grades again, after the university's grading or attendance rules changed."""
    for cid in repo.courses_with_published(c):
        refresh_finals(c, cid, [s["id"] for s in repo.enrolments(c, cid)])


def refresh_open_finals(c) -> int:
    """The nightly refresh before the integrity check (Task 49, I-24): an open final grade counts the attendance of the
    lessons held so far, so it moves with the calendar, not only with a write; each course in its own transaction, the
    closed ones (locked) never. The number of final grades that changed."""
    changed = 0
    for cid in repo.courses_with_published(c):
        changed += len(refresh_finals(c, cid, [s["id"] for s in repo.enrolments(c, cid)]))
        c.commit()
    return changed


def student_grades(c, uid: int, course: dict) -> dict:
    """What a student sees of one course: only published scores, the attendance component from the journal."""
    cols = columns(c, course)
    rows_ = {k[1]: r for k, r in repo.grade_rows(c, course["id"], uid).items() if r["status"] == "published"}
    st = next(iter(course_standing(c, course["id"], uid)), None)
    frozen_att = repo.frozen_attendance(c, course["id"], uid)
    att = frozen_att[uid] if uid in frozen_att else _attendance_cell(c, course, cols, st)
    items = []
    for x in cols:
        if x["kind"] == "exam":
            continue
        if x["kind"] == "attendance":
            items.append({"name": x["name"], "max": x["max"], "score": att, "note": "cari göstərici"})
        else:
            r = rows_.get(x["key"])
            items.append({"name": x["name"], "max": x["max"], "score": r["score"] if r else None, "note": "" if r else "hələ keçirilməyib"})
    return {"items": items, "result": _result(c, cols, {k: r["score"] for k, r in rows_.items()}, att, _rules(c, course)),
            "exam_name": cols[-1]["name"]}


def transcript(c, uid: int) -> list[dict]:
    """The student's final grades by term, oldest first: the only source of a transcript."""
    out: list[dict] = []
    for r in repo.finals_of(c, uid):
        key = (r["term_start"], r["term_name"])
        if not out or out[-1]["_key"] != key:
            out.append({"_key": key, "name": r["term_name"], "name_en": r["term_name_en"] or r["term_name"], "courses": []})
        out[-1]["courses"].append({"name": r["course_name"], "name_en": r["course_name_en"] or r["course_name"], "credits": r["credits"],
                                   "score": r["score"], "letter": r["letter"], "passed": bool(r["passed"])})
    for t in out:
        t.pop("_key")
    return out


def transcript_ready(c, uid: int) -> bool:
    """A transcript is issued once the student's history before Zəka is reconciled; a student admitted in or after Zəka's
    first term has none to reconcile."""
    s = repo.student(c, uid)
    if not s:
        return False
    first = repo.first_term_start(c)
    return bool(s["history_reconciled_at"]) or bool(first and s["admission_year"] and int(s["admission_year"]) >= int(first[:4]))


def history_reconciled(c, uid: int) -> bool:
    s = repo.student(c, uid)
    return bool(s and s["history_reconciled_at"])


def reconcile(c, user, sid: int) -> bool:
    s = repo.student(c, sid)
    if not s or s["role"] != "student":
        return False
    repo.set_reconciled(c, sid, iso(now()))
    audit(c, user["id"], "history_reconciled", "user", f"#{sid}")
    return True


DEBT_PAGE = 200


def debts(c, scope: str = "1=1", args: tuple = (), page: int | None = None) -> dict:
    """The final grades that did not pass: the academic debts, a page of them (``page``) or all (for the CSV)."""
    limit, offset = (DEBT_PAGE, (page - 1) * DEBT_PAGE) if page else (-1, 0)
    items = [{k: r[k] for k in ("user_id", "full_name", "student_no", "grp", "term_name", "course_code", "course_name", "credits", "score",
                                "letter")} for r in repo.failed_finals(c, scope, args, limit, offset)]
    total = repo.count_failed(c, scope, args) if page else len(items)
    return {"items": items, "total": total, "page": page or 1, "pages": max(1, -(-total // DEBT_PAGE)) if page else 1}


def published_cells(c, course_id: int, component: str, uids: list[int]) -> dict[int, float | None]:
    """{student: published score} of the students among ``uids`` whose score of ``component`` is published (classwork
    writes only what the student may see into such a cell: SA-06 of Task 50)."""
    want = set(uids)
    return {u: r["score"] for (u, key), r in repo.grade_rows(c, course_id).items()
            if key == component and u in want and r["status"] == "published"}


def work_text(r) -> str | None:
    """A classwork submission's score as the ledger holds it (MRG-SEC-1): the score and whether it was returned; None for
    a work with neither."""
    if not r or (r["score"] is None and not r["returned_at"]):
        return None
    return ledger.canonical({"score": ledger.num(r["score"]), **({"returned": 1} if r["returned_at"] else {})})


def work_events(c, course_id: int, component: str, items: list[tuple[int, int, object, object]], reason: str) -> None:
    """MRG-SEC-1: a classwork score is the source a component's cell is computed from, so each change of one (graded,
    returned, sent back for revision) is a ledger event of kind ``work`` (``ref`` submission#id), in the transaction of the
    change; the nightly check replays them against ``submissions``. ``items``: (submission, student, the row before, the
    row after); one that did not change writes nothing."""
    _events(c, [{"kind": "work", "user_id": uid, "course_id": course_id, "component": component, "old": old, "new": new,
                 "reason": reason, "ref": f"submission#{sid}"}
                for sid, uid, before, after in items if (old := work_text(before)) != (new := work_text(after))])


def write_cell(c, user, course_id: int, student_id: int, component: str, value: float | None, reason: str) -> tuple[str, object]:
    """One score from another module (an assignment, Task 22), by the table's rules: the student must be on the user's
    units, a new score is a draft, a change of a published one is logged with ``reason``."""
    status, value_ = save_grades(c, user, course_id, {"cells": [{"student_id": student_id, "component": component, "score": value}],
                                                      "reason": reason}, answer=False)
    if status == "cells":
        return "invalid", value_[0]["reason"]                # type: ignore[index]
    return status, value_


def put_exam_score(c, by: int, course_id: int, student_id: int, score: float, exam_id: int, attempt_no: int, reason: str,
                   source: str = "exam", kind: str = "exam") -> None:
    """An exam's score into the journal's exam component (Task 30): published at once with its exam and attempt number;
    a different published score before it (an earlier exam, an appeal) goes to the grade journal with ``reason``.
    ``kind``: the ledger event's ('regrade' for a teacher's new grading of the exam, Task 49 I-13). A closed or submitted
    statement or a closed term refuses it (403) before anything is written."""
    co = repo.course(c, course_id)
    col = next(x for x in columns(c, co) if x["kind"] == "exam")
    student = next(iter(repo.enrolments(c, course_id, student_id)), {"id": student_id, "group_id": None})
    statements.guard(c, co, [(student, col["key"])])
    schemes.ensure(c, co, by)
    cur = repo.grade_rows(c, course_id, student_id).get((student_id, col["key"]))
    at = iso(now())
    repo.put_exam_grade(c, student_id, course_id, col["key"], score, col["max"], by, at, exam_id, attempt_no, source)
    if cur and cur["status"] == "published" and cur["score"] != score:
        repo.add_change(c, student_id, course_id, col["key"], cur["score"], score, by, reason, at)
    _events(c, [{"kind": kind, "by": by, "user_id": student_id, "course_id": course_id, "component": col["key"], "old": _cell_of(cur),
                 "new": _cell(score, "published", exam_id, attempt_no), "reason": reason, "ref": f"exam#{exam_id}:{source}"}])
    refresh_finals(c, course_id, [student_id])
    if cur and cur["status"] == "published" and cur["score"] != score:
        tell_students(c, co, [student_id])


def put_exam_scores(c, by: int, course_id: int, scores: list[tuple[int, float]], exam_id: int, attempt_no: int, reason: str
                    ) -> tuple[list[int], list[dict]]:
    """A released exam's scores in one pass (Checkpoint D, AR-2): the course's rows read once, the finals refreshed once.
    A score of another exam stays when that exam's attempt is later (a retake over a main exam); a cell a closed or
    submitted statement holds stays (Task 49: the statement's own rule, TM-6, CR-7). Those come back as skipped."""
    co = repo.course(c, course_id)
    col = next(x for x in columns(c, co) if x["kind"] == "exam")
    current = repo.grade_rows(c, course_id)
    st = statements.state(c, course_id)
    enrolled = {s["id"]: s for s in repo.enrolments(c, course_id)}
    closed_term = statements.term_closed(c, co)
    if scores:
        schemes.ensure(c, co, by)
    at = iso(now())
    written, skipped, events = [], [], []
    for sid, score in scores:
        cur = current.get((sid, col["key"]))
        if cur and cur["exam_id"] and cur["exam_id"] != exam_id and (cur["attempt_no"] or 1) > attempt_no:
            skipped.append({"student_id": sid, "reason": "newer_exam", "exam_id": cur["exam_id"]})
            continue
        why = "term_closed" if closed_term else statements.blocked(st, enrolled.get(sid) or {"id": sid, "group_id": None}, col["key"])
        if why:
            skipped.append({"student_id": sid, "reason": "statement_closed" if why != "statement_submitted" else why,
                            "exam_id": cur["exam_id"] if cur else None})
            continue
        repo.put_exam_grade(c, sid, course_id, col["key"], score, col["max"], by, at, exam_id, attempt_no, "exam")
        if cur and cur["status"] == "published" and cur["score"] != score:
            repo.add_change(c, sid, course_id, col["key"], cur["score"], score, by, reason, at)
        events.append({"kind": "exam", "by": by, "user_id": sid, "course_id": course_id, "component": col["key"], "old": _cell_of(cur),
                       "new": _cell(score, "published", exam_id, attempt_no), "reason": reason, "ref": f"exam#{exam_id}:exam"})
        written.append(sid)
    _events(c, events)
    refresh_finals(c, course_id, written)
    return written, skipped


def exam_cell(c, course_id: int, student_id: int) -> dict | None:
    """The student's exam-component row (with exam_id and attempt_no), or None."""
    col = exam_column(c, course_id)
    return repo.grade_rows(c, course_id, student_id).get((student_id, col["key"]))


def exam_cells(c, course_id: int) -> dict[int, dict]:
    """{student: their exam-component row} of the course (exam_id, attempt_no, score): what ``exam-verify`` and the
    nightly check compare with the exam's chain."""
    key = exam_column(c, course_id)["key"]
    return {uid: r for (uid, comp), r in repo.grade_rows(c, course_id).items() if comp == key}


def expected_finals(c, course_id: int, uids) -> dict[int, str | None]:
    """{student: the final grade ``refresh_finals`` would write now, as the ledger holds it, or None for none}: the
    nightly check's recomputation of the open rows (Task 49, I-24)."""
    co = repo.course(c, course_id)
    if not co:
        return {}
    has_attendance = any(x["kind"] == "attendance" for x in columns(c, co))
    out: dict[int, str | None] = {}
    for uid, (att, res) in published_results(c, co, uids).items():
        if res["total"] is None or (has_attendance and att is None):
            out[uid] = None
        else:
            out[uid] = _final_of({"score": res["total"], "letter": res["letter"], "passed": int(bool(res["passed"]))})
    return out


def reason_problem(reason) -> dict | None:
    """The journal's rule for the reason of a published score's change, for another module that changes one (classwork)."""
    return domain.reason_problem(reason)


def cell_text(r) -> str | None:
    """A grades row as the ledger holds it (the nightly check compares it with the replayed events)."""
    return _cell_of(r)


def final_text(r) -> str | None:
    return _final_of(r)


def marks_text(marks: dict) -> str:
    return _marks_text(marks)


def opening_text(r) -> str | None:
    return _opening_of(r)


def exam_column(c, course_id: int) -> dict:
    """The course's exam component (key, max) by its grading scheme."""
    return next(x for x in columns(c, repo.course(c, course_id)) if x["kind"] == "exam")


# ---------------------------------------------------------------- for the exam module (Task 49, I-11, I-12)
def close_statement(c, user, course_id: int, group_id: int, attempt_no: int) -> tuple[str, object]:
    """The exam page's "close the statement" of a group: the journal's statement of the course, group and attempt, which
    the teacher must have submitted."""
    st = repo.statement_at(c, course_id, group_id, attempt_no)
    if not st:
        return "conflict", {"error": E("Müəllim bu qrupun cədvəlini hələ təhvil verməyib")}
    return statements.close(c, user, st["id"])


def office_students(c, uid: int, course_id: int) -> set[int]:
    """The course's students this dean's office serves (its faculties' groups; one with no group by the course's faculty)."""
    return repo.office_students(c, uid, course_id)


def term_has_scores(c, term_id: int) -> bool:
    """A course of the term has a published score (the directory holds the term's dates then, SEC-INT-4)."""
    return repo.term_published(c, term_id)


def statement_states(c, course_id: int, attempt_no: int) -> dict[int, str]:
    """{group: its journal statement's state of this attempt: open, submitted or closed} (the exam page's close button)."""
    return {s["group_id"]: s["status"] for s in repo.statements_of(c, course_id) if s["attempt_no"] == attempt_no}


def retake_students(c, course_id: int, attempt_no: int) -> set[int]:
    """The students named on the course's open later sheets of this attempt: a retake exam's roster."""
    return {m["user_id"] for m in repo.later_members(c, course_id) if m["attempt_no"] == attempt_no and m["status"] == "open"}


def exam_cell_blocked(c, course_id: int, student_id: int) -> str | None:
    """Why the student's exam cell cannot be written now (a closed or submitted statement, a closed term), or None."""
    co = repo.course(c, course_id)
    if statements.term_closed(c, co):
        return "term_closed"
    s = next(iter(repo.enrolments(c, course_id, student_id)), {"id": student_id, "group_id": None})
    return statements.blocked(statements.state(c, course_id), s, exam_column(c, course_id)["key"])


def office_covers_course(c, uid: int, course_id: int) -> bool:
    """A dean's office whose faculty holds the course's department (the statement of students with no group, SA-14)."""
    return repo.office_covers_faculty(c, uid, repo.course_faculty(c, course_id))


def propose_scheme(c, user, section: str, value: dict, effective_term_id) -> tuple[str, object]:
    """For the settings screen (Task 49, I-15): a change of the grading or attendance rules is a proposal."""
    return schemes.propose(c, user, section, value, effective_term_id)


def remind_statements(c, once) -> str:
    """The job ``statements.remind`` (legacy/periodic.py)."""
    return statements.remind(c, once)


def expire_corrections(c) -> str:
    """The job ``corrections.expire`` (legacy/periodic.py)."""
    from . import corrections
    return corrections.expire(c)


def import_checks(c, cells: list[tuple[int, int, str]]) -> dict[tuple[int, int, str], object]:
    """For an import (Task 49, I-16, V7): 'locked' for a (student, course, component) cell a closed statement locks; for a
    score cell holding a published score, that score (an overwrite needs --allow-overwrite)."""
    by_course: dict[int, list[tuple[int, str]]] = {}
    for uid, cid, comp in cells:
        by_course.setdefault(cid, []).append((uid, comp))
    out: dict[tuple[int, int, str], object] = {}
    for cid, items in by_course.items():
        locks = repo.locks_of(c, cid)
        grades = repo.grade_rows(c, cid) if any(comp != "attendance" for _, comp in items) else {}
        for uid, comp in items:
            g = grades.get((uid, comp))
            if (uid, comp) in locks:
                out[(uid, cid, comp)] = "locked"
            elif g and g["status"] == "published" and g["score"] is not None:
                out[(uid, cid, comp)] = float(g["score"])
    return out
