"""Learning routes: courses, tutor, quizzes, schedule, attendance, grades, teacher tools."""
from __future__ import annotations

import base64
import urllib.parse
import json
import math
import random
import re
from datetime import datetime, timedelta

from . import engine, refs, store, tutor
from .common import (R, cite_list, cite_store, course_access, history, kb_cite_list, msg_out, q_load,
                     save_msg, search_chunks)
from ..core import tenant
from ..core.i18n import E, S, S_, T3
from ..modules.directory import service as directory
from ..modules.ai import domain as ai_domain
from ..modules.ai import service as ai
from ..modules.identity import privacy
from ..modules.journal import domain as journal_rules
from ..modules.journal import service as journal
from ..core.security import LIMITS
from .store import J, audit, begin, iso, notify, now, row, rows, setting
from ..core.web import HTTPError, Response, json_resp

QUIZ_GRACE = timedelta(minutes=2)       # network / clock slack after a quiz time limit


def _attempt_end(started_at: str, time_limit: int | None) -> datetime:
    return datetime.fromisoformat(started_at) + timedelta(minutes=time_limit or 0)


def _attempt_over(started_at: str, time_limit: int | None) -> bool:
    """An attempt takes answers until its time and QUIZ_GRACE are over: the page, the submission and the job read this."""
    return now() > _attempt_end(started_at, time_limit) + QUIZ_GRACE


def _ai_quota(u):
    if not LIMITS["ai"].hit(f"u{u['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


def _ai_consent(c, u):
    """The AI tutor and the campus assistant are optional study aids: only with the person's consent to the current
    text (Task 40, the owner's decision of 2026-11-21). Checked before anything is counted or stored."""
    if not privacy.allowed(c, u["id"], "ai"):
        raise HTTPError(403, "AI tutor və kampus köməkçisi yalnız razılığınızla işləyir. Razılığı köməkçinin səhifəsində və "
                             "ya «Profil» bölməsində verə bilərsiniz.")


def _ai_consent_to_write(c, u):
    """SA-T08 / TUT-R2: the consent read again under the write lock, so the check and the chat's writes are one
    serialised transaction: a withdrawal that commits meanwhile is seen, never written over."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")
    _ai_consent(c, u)


def _masked_history(hist, enabled):
    if not enabled:
        return hist
    return [{**m, "content": engine.mask_pii(m["content"])[0]} if m["role"] == "user" else m for m in hist]

WEEKDAYS = ["", S_("Bazar ertəsi"), S_("Çərşənbə axşamı"), S_("Çərşənbə"), S_("Cümə axşamı"), S_("Cümə"), S_("Şənbə"), S_("Bazar")]


# ---------------------------------------------------------------- courses
def my_courses(c, u):
    if u["role"] == "student":
        return rows(c, "SELECT co.* FROM courses co JOIN enrollments e ON e.course_id=co.id WHERE e.user_id=? ORDER BY co.id", (u["id"],))
    if u["role"] == "teacher":
        return rows(c, "SELECT * FROM courses WHERE teacher_id=? OR id IN (SELECT course_id FROM teaching_units WHERE teacher_id=? AND active=1) "
                       "ORDER BY id", (u["id"], u["id"]))            # the head of the course or a teacher of one of its units (Task 13)
    return rows(c, "SELECT * FROM courses ORDER BY id")


def term_span(c, course_id) -> tuple[str, str]:
    """The teaching days of the course's term (any day without a term): a next term's rows are not this week's lessons."""
    t = row(c, "SELECT t.teaching_start a, t.teaching_end b FROM courses co JOIN academic_terms t ON t.id=co.term_id WHERE co.id=?",
            (course_id,))
    return (t["a"], t["b"]) if t else ("", "9999")


def next_lesson(c, course_id):
    t = now()
    tt = rows(c, "SELECT * FROM timetable WHERE course_id=? ORDER BY weekday, start", (course_id,))
    first, last = term_span(c, course_id)
    for add in range(0, 8):
        d = t.date() + timedelta(days=add)
        if not first <= d.isoformat() <= last:
            continue
        for x in tt:
            if x["weekday"] == d.isoweekday() and (add > 0 or x["start"] > t.strftime("%H:%M")):
                return {**x, "date": d.isoformat(), "weekday": WEEKDAYS[x["weekday"]]}     # the name, not the row's number (L6)
    return None


def week_timetable(c, course_ids, off: int = 0):
    """This week's classes of these courses by weekday and start, as they are held (the timetable module reads the week's
    lessons, so a publication shows only from its effective date): indexed lookups per course, never the whole table."""
    from ..modules.timetable import service as timetable     # here: that module imports the legacy layer
    d = now().date() + timedelta(weeks=off)
    return timetable.week_of(c, list(course_ids), d - timedelta(days=d.isoweekday() - 1))


def att_summary(c, uid, course_id, standing: bool = True):
    """Lesson counts of the student's records, and the journal's standing (Task 20): planned and missed academic hours,
    the share, the effective limit and the status; the lessons-based ``limit`` and ``counted`` stay for older screens.
    Without ``standing`` (the course list and the home page show only the counts) the journal is not read: it costs a
    handful of queries per course on the busiest routes (Checkpoint C, P1)."""
    r = row(c, "SELECT COUNT(*) total, SUM(a.status='present') present, SUM(a.status='late') late, SUM(a.status='absent') absent, "
               "SUM(a.status='excused') excused FROM attendance a JOIN lessons l ON l.id=a.lesson_id WHERE a.user_id=? AND l.course_id=?",
            (uid, course_id))
    rules = tenant.load(c)["attendance"]
    out = {k: r[k] or 0 for k in ("total", "present", "late", "absent", "excused")}
    out["counted"] = out["absent"] + (out["excused"] if rules["excused_counts_toward_limit"] else 0)
    out["rate"] = round(100 * (out["present"] + out["late"]) / out["total"]) if out["total"] else 100
    if not standing:                                    # counts only: no standing is claimed that was not read
        return out
    st = next(iter(journal.course_standing(c, course_id, uid)), None)
    planned = st["planned_lessons"] if st else 0
    out.update(st or {"planned_hours": 0, "missed_hours": 0, "allowed_hours": 0, "percent": 0.0, "status": "normal", "as_of": None,
                      "limit_percent": rules["limit_percent"], "unexcused_hours": 0, "excused_hours": 0})
    out["planned"] = planned
    out["limit"] = int(planned * out["limit_percent"] / 100) if planned else None     # no term yet: unknown, not 0
    for k in ("student_id", "full_name", "student_no", "group", "planned_lessons", "opening_id", "held_hours"):
        out.pop(k, None)
    return out


def course_card(c, co, user=None, standing: bool = False):
    out = {k: co[k] for k in ("id", "code", "name", "credits", "color", "description", "tutor_locked")}
    t = row(c, "SELECT full_name, title FROM users WHERE id=?", (co["teacher_id"],))
    out["teacher"], out["teacher_title"] = (t["full_name"], t["title"]) if t else ("", "")
    out["suggestions"] = J(co["suggestions"], [])
    out["modes"] = J(co["tutor_modes"], ["socratic"])
    from ..modules.syllabus import service as syllabus
    policy = syllabus.tutor_policy(c, co["id"])
    out["tutor_policy_locked"] = bool(policy and policy[1])     # SYL-W3: the syllabus forbids AI, not a teacher's pause
    out["materials"] = row(c, f"SELECT COUNT(*) n FROM materials m WHERE course_id=? AND {CURRENT}", (co["id"],))["n"]  # nosec B608
    if not (user and user["role"] == "student"):     # staff screens show the class size; a student's never do, and its cost grows with the class
        out["students"] = row(c, "SELECT COUNT(*) n FROM enrollments WHERE course_id=?", (co["id"],))["n"]
    out["next"] = next_lesson(c, co["id"])
    if user and user["role"] == "student":
        best = rows(c, "SELECT MAX(a.score*1.0/a.max_score) p FROM attempts a JOIN quizzes q ON q.id=a.quiz_id "
                       "WHERE q.course_id=? AND a.user_id=? AND a.finished_at IS NOT NULL GROUP BY a.quiz_id", (co["id"], user["id"]))
        nq = row(c, "SELECT COUNT(*) n FROM quizzes WHERE course_id=? AND published=1", (co["id"],))["n"]
        out["progress"] = round(100 * sum(b["p"] or 0 for b in best) / nq) if nq else 0
        out["attendance"] = att_summary(c, user["id"], co["id"], standing)
    return out


@R("GET", "/api/courses")
def courses(req):
    return [course_card(req.db, co, req.user) for co in my_courses(req.db, req.user)]


@R("GET", "/api/courses/{id:int}")
def course_detail(req):
    c, u = req.db, req.user
    co = course_access(req, req.params["id"])
    out = course_card(c, co, u, standing=True)
    from ..modules.syllabus import service as syllabus
    pub = syllabus.published_for(c, u, co["id"])
    out["syllabus_id"] = co["id"] if pub else None          # the published syllabus (Task 25): what a student reads
    policy = syllabus.tutor_policy(c, co["id"])
    out["tutor_allowed"] = list(policy[0]) if policy else None   # S6: the modes the published syllabus's AI policy allows
    out["tutor_rules"] = co["tutor_rules"] or ""
    if u["role"] != "student":
        out["tutor_terms"] = co["tutor_terms"] or ""          # T-12: the head's own synonym lines (the teacher's tutor tab)
        # WALK-T11: the limits a student of the course meets, as the administrator set them (the tutor tab's guardrails)
        out["tutor_limits"] = {"course": ai.settings(c)["course_daily"], "day": ai.daily_limit(c)}
    out["materials_list"] = rows(c, "SELECT m.id, m.title, m.filename, m.chunk_count, m.term_count, m.created_at, LENGTH(m.text) chars, "
                                    "m.file_id, m.replaces_id, NOT " + CURRENT + " replaced, u.full_name uploaded_by FROM materials m "
                                    "LEFT JOIN users u ON u.id=m.uploaded_by WHERE course_id=? ORDER BY m.id", (co["id"],))
    if u["role"] == "student":                         # Task 22: a student sees the current version of each material
        out["materials_list"] = [m for m in out["materials_list"] if not m["replaced"]]
    out["schedule"] = [{**x, "weekday_name": WEEKDAYS[x["weekday"]]} for x in rows(c, "SELECT * FROM timetable WHERE course_id=? ORDER BY weekday, start", (co["id"],))]
    out["tools"] = [{**t, "areas": J(t["areas"], [])} for t in rows(c, "SELECT t.key, t.name, t.type, t.pricing, t.url, t.summary, t.areas FROM course_tools ct "
                                                                         "JOIN tools t ON t.key=ct.tool_key WHERE ct.course_id=? ORDER BY t.seq", (co["id"],))]
    out["quizzes"] = [quiz_out(c, q, u["id"] if u["role"] == "student" else None)
                      for q in rows(c, "SELECT * FROM quizzes WHERE course_id=? AND published=1 ORDER BY id DESC", (co["id"],))]
    out["references"], out["references_checked"] = refs.for_course(co["code"]), refs.checked()
    for m in out["materials_list"]:
        m["refs"] = len(refs.for_material(m["filename"]))
    return out


CURRENT = "NOT EXISTS (SELECT 1 FROM materials n WHERE n.replaces_id=m.id)"     # not replaced by a newer version (Task 22)


def _material(req, mid: int):
    """The material if the user reaches its course; a replaced version only for staff."""
    m = row(req.db, f"SELECT m.*, NOT {CURRENT} replaced FROM materials m WHERE m.id=?", (mid,))  # nosec B608 (constant SQL)
    if not m:
        raise HTTPError(404, "Material tapılmadı")
    try:
        course_access(req, m["course_id"])
    except HTTPError as ex:
        if ex.status != 403:
            raise
        raise HTTPError(404, "Material tapılmadı") from None       # another course's material: as if it were not there
    if m["replaced"] and req.user["role"] == "student":
        raise HTTPError(404, "Material tapılmadı")
    return m


@R("GET", "/api/materials/{id:int}")
def material_get(req):
    m = _material(req, req.params["id"])
    m["chunks"] = rows(req.db, "SELECT id, seq, heading, text, page, section, anchor FROM chunks WHERE material_id=? ORDER BY seq", (m["id"],))
    m["glossary"] = [{"term": t, "definition": d} for t, d in engine.glossary(m["text"])]
    m["references"], m["references_checked"] = refs.for_material(m["filename"]), refs.checked()
    return m


@R("GET", "/api/materials/{id:int}/file")
def material_file(req):
    """The material's original file, as the teacher uploaded it (Task 22)."""
    m = _material(req, req.params["id"])
    f = row(req.db, "SELECT * FROM files WHERE id=?", (m["file_id"],)) if m["file_id"] else None
    if not f:
        raise HTTPError(404, "Bu materialın orijinal faylı yoxdur")
    fname = urllib.parse.quote(f["filename"])
    try:
        data = (store.UPLOADS / f["path"]).read_bytes()
    except OSError:                                     # a restore without the uploads folder
        raise HTTPError(404, "Bu materialın orijinal faylı yoxdur") from None
    return Response(data, 200, f["mime"],
                    [("Content-Disposition", f"attachment; filename*=UTF-8''{fname}"), ("Cache-Control", "private, no-store")])


@R("GET", "/api/source/chunk/{id:int}")
def source_chunk(req):
    """A cited section with its place (page, section path, anchor), under the material's own rule (SA-T10): another
    course's section, a replaced version's for a student and a missing one answer the same 404, byte for byte."""
    ch = row(req.db, "SELECT ch.id, ch.material_id, ch.course_id, ch.seq, ch.heading, ch.text, ch.page, ch.section, ch.anchor, "
                     "m.title material, co.name course FROM chunks ch JOIN materials m ON m.id=ch.material_id "
                     "JOIN courses co ON co.id=ch.course_id WHERE ch.id=?", (req.params["id"],))
    try:
        if not ch:
            raise HTTPError(404, "Mənbə tapılmadı")
        _material(req, ch["material_id"])
    except HTTPError as ex:
        if ex.status not in (403, 404):
            raise
        raise HTTPError(404, "Mənbə tapılmadı") from None
    return ch


@R("GET", "/api/source/kb/{id:int}")
def source_kb(req):
    # a draft or archived article is the editors' (Checkpoint E, SEC-E4); they read it through /api/kb
    kb = row(req.db, "SELECT id, heading, text, source material FROM campus_kb WHERE id=? AND status='published'", (req.params["id"],))
    if not kb:
        raise HTTPError(404, "Mənbə tapılmadı")
    return kb


# ---------------------------------------------------------------- schedule, attendance, grades
@R("GET", "/api/schedule")
def schedule(req):
    c, u = req.db, req.user
    cs = {co["id"]: co for co in my_courses(c, u)}
    t = now()
    off = 1 if req.query.get("week") == "1" else 0          # this week or the next (a moved lesson shows from the next)
    monday = t.date() - timedelta(days=t.isoweekday() - 1) + timedelta(weeks=off)
    if u["role"] == "student":              # Task 54 (TT-02): their own group's and subgroup's classes, as «Mənim həftəm»
        from ..modules.timetable import service as timetable
        tt = [x for x in timetable.my_week(c, u, monday) if x["course_id"] in cs]
    else:
        tt = week_timetable(c, cs, off)
    days = []
    for i in range(5):
        d = monday + timedelta(days=i)
        items = []
        for x in tt:
            if x["weekday"] == i + 1:
                co = cs[x["course_id"]]
                tch = row(c, "SELECT full_name FROM users WHERE id=?", (co["teacher_id"],))
                items.append({**x, "course": co["name"], "code": co["code"], "color": co["color"], "teacher": tch["full_name"] if tch else ""})
        days.append({"date": d.isoformat(), "name": WEEKDAYS[i + 1], "today": d == t.date(), "items": items})
    events = rows(c, "SELECT n.id, n.title, n.event_start, n.event_end, n.location FROM news n JOIN news_rsvp r ON r.news_id=n.id "
                     "WHERE r.user_id=? AND n.event_start>=? ORDER BY n.event_start LIMIT 6", (u["id"], iso(t)))
    return {"days": days, "events": events, "now": t.strftime("%H:%M"), "week_start": monday.isoformat(), "week": off}


@R("GET", "/api/attendance", roles=("student",))
def attendance(req):
    c, u = req.db, req.user
    out = []
    for co in my_courses(c, u):
        out.append({"id": co["id"], "name": co["name"], "code": co["code"], "color": co["color"], **att_summary(c, u["id"], co["id"])})
    records = rows(c, "SELECT a.status, a.request_id, l.id lesson_id, l.day, l.start, l.end, l.kind, l.topic, co.name course, co.color, co.id course_id "
                      "FROM attendance a JOIN lessons l ON l.id=a.lesson_id JOIN courses co ON co.id=l.course_id "
                      "WHERE a.user_id=? AND a.status IN ('absent','excused','late') ORDER BY l.day DESC, l.start DESC", (u["id"],))
    pending = {}
    for r in rows(c, "SELECT id, data, status FROM requests WHERE student_id=? AND type_code='absence_excuse' AND status IN ('submitted','in_progress','returned')", (u["id"],)):
        for lid in (J(r["data"], {}) or {}).get("absences", []):
            pending[int(lid)] = r["id"]
    for r in records:
        r["pending_request"] = pending.get(r["lesson_id"])
    term = directory.current_term(c)
    return {"courses": out, "records": records, "limit_percent": tenant.load(c)["attendance"]["limit_percent"],
            "term": {k: term[k] for k in ("code", "name", "teaching_start", "teaching_end")} if term else None}


@R("GET", "/api/me/absences", roles=("student",))
def my_absences(req):
    c, u = req.db, req.user
    f, t = req.query.get("from") or "0000", req.query.get("to") or "9999"
    pend = set()
    for r in rows(c, "SELECT data FROM requests WHERE student_id=? AND type_code='absence_excuse' AND status IN ('submitted','in_progress','returned')", (u["id"],)):
        pend.update(int(x) for x in (J(r["data"], {}) or {}).get("absences", []))
    recs = rows(c, "SELECT l.id lesson_id, l.day, l.start, l.end, l.kind, co.name course, co.color FROM attendance a JOIN lessons l ON l.id=a.lesson_id "
                   "JOIN courses co ON co.id=l.course_id WHERE a.user_id=? AND a.status='absent' AND l.day>=? AND l.day<=? ORDER BY l.day, l.start",
                (u["id"], f, t))
    return [r for r in recs if r["lesson_id"] not in pend]


@R("GET", "/api/grades", roles=("student",))
def grades(req):
    """Published scores only (Task 21); the attendance component from the journal; past terms from the final grades."""
    c, u = req.db, req.user
    out = []
    today = now().date().isoformat()
    ended = {t["id"] for t in rows(c, "SELECT id FROM academic_terms WHERE closed_at IS NOT NULL OR exam_end<?", (today,))}
    for co in my_courses(c, u):
        if co["term_id"] in ended:                     # an ended term's course is a past term's, with its final grade (WALK-INT-8)
            continue
        g = journal.student_grades(c, u["id"], co)
        grading = journal.course_grading(c, co)              # the course's published syllabus, else the university's (Task 25)
        result = g["result"]
        out.append({"id": co["id"], "name": co["name"], "code": co["code"], "color": co["color"], "credits": co["credits"],
                    "items": g["items"], "semester": round(result["semester"], 1), "exam": result["exam"], "result": result,
                    "exam_max": grading["exam"]["max"], "exam_min": grading["exam"]["min"]})
    past = journal.transcript(c, u["id"])
    totals = journal_rules.transcript_totals([r for t in past for r in t["courses"]])
    return {"courses": out, "past": past, **totals}


@R("GET", "/api/courses/{id:int}/attendance", roles=("teacher", "admin", "leader"))
def course_attendance(req):
    c = req.db
    co = course_access(req, req.params["id"])
    lessons = rows(c, "SELECT l.*, SUM(a.status='present') present, SUM(a.status='late') late, SUM(a.status='absent') absent, "
                      "SUM(a.status='excused') excused FROM lessons l LEFT JOIN attendance a ON a.lesson_id=l.id WHERE l.course_id=? "
                      "AND l.day<=? GROUP BY l.id ORDER BY l.day DESC, l.start DESC LIMIT 12", (co["id"], now().date().isoformat()))
    excused = rows(c, "SELECT u.full_name student, l.day, l.kind, a.request_id FROM attendance a JOIN lessons l ON l.id=a.lesson_id "
                      "JOIN users u ON u.id=a.user_id WHERE l.course_id=? AND a.status='excused' ORDER BY l.day DESC LIMIT 20", (co["id"],))
    return {"lessons": lessons, "excused": excused}


# ---------------------------------------------------------------- student home
@R("GET", "/api/student/home", roles=("student",))
def student_home(req):
    c, u = req.db, req.user
    cs = courses(req)
    t = now()
    week_ago = iso(t - timedelta(days=7))
    attempts = rows(c, "SELECT a.*, q.title, q.course_id FROM attempts a JOIN quizzes q ON q.id=a.quiz_id "
                       "WHERE a.user_id=? AND a.finished_at IS NOT NULL ORDER BY a.finished_at DESC", (u["id"],))
    weak = {}
    for a in attempts:
        for d in J(a["details"], []):
            if not d.get("correct") and d.get("topic"):
                weak.setdefault(d["topic"], {"topic": d["topic"], "course_id": a["course_id"], "n": 0})["n"] += 1
    today = []
    by_id = {k["id"]: k for k in cs}
    for x in week_timetable(c, by_id):
        co = by_id[x["course_id"]]
        if x["weekday"] == t.isoweekday():
            state = "done" if x["end"] < t.strftime("%H:%M") else "now" if x["start"] <= t.strftime("%H:%M") <= x["end"] else "next"
            today.append({**x, "course": co["name"], "color": co["color"], "teacher": co["teacher"], "state": state, "course_id": co["id"]})
    reqs = rows(c, "SELECT r.id, r.status, r.created_at, r.updated_at, t.name type_name, t.icon FROM requests r JOIN request_types t ON t.code=r.type_code "
                   "WHERE r.student_id=? ORDER BY r.id DESC LIMIT 4", (u["id"],))
    news = rows(c, "SELECT id, kind, title, summary, cover, published_at, event_start, pinned, important FROM news WHERE status='published' "
                   "AND audience IN ('all','students') ORDER BY pinned DESC, published_at DESC LIMIT 4")
    unexcused = row(c, "SELECT COUNT(*) n FROM attendance a WHERE a.user_id=? AND a.status='absent'", (u["id"],))["n"]
    qz = [q for q in student_quizzes(req) if q["can_start"]][:4]
    return {
        "user": {"full_name": u["full_name"]}, "courses": cs, "today": today, "requests": reqs, "news": news, "quizzes": qz,
        "weak_topics": sorted(weak.values(), key=lambda w: -w["n"])[:3], "unexcused": unexcused,
        "stats": {"tutor_week": row(c, "SELECT COUNT(*) n FROM messages WHERE user_id=? AND role='user' AND created_at>=?", (u["id"], week_ago))["n"],
                  "quizzes_done": len(attempts),
                  "avg_score": round(100 * sum(a["score"] / a["max_score"] for a in attempts) / len(attempts)) if attempts else None,
                  "active_requests": sum(1 for r in reqs if r["status"] not in ("ready", "rejected"))},
    }


# ---------------------------------------------------------------- tutor
def graded_questions(c, cid: int) -> set[int]:
    """The questions of the course's published graded tests: never a practice question, a check question or a search
    result of the tutor, for any student of the course (SA-T20)."""
    out: set[int] = set()
    for r in rows(c, "SELECT question_ids FROM quizzes WHERE course_id=? AND kind='graded' AND published=1", (cid,)):
        out.update(i for i in J(r["question_ids"], []) or [] if isinstance(i, int))
    return out


def practice_pool(c, cid: int) -> list[int]:
    """The questions the tutor may ask: approved, for practice, in no graded test (SA-T20)."""
    graded = graded_questions(c, cid)
    return [r["id"] for r in rows(c, "SELECT id FROM questions WHERE course_id=? AND status='approved' AND purpose='practice'", (cid,))
            if r["id"] not in graded]


def _question_hits(cid: int, text: str, pool: list[int], k: int = 8) -> list[int]:
    allowed = set(pool)
    return [h["id"] for h in engine.INDEX["questions"].search(text, k=k, where=lambda m: m["course_id"] == cid and m["status"] == "approved")
            if h["id"] in allowed]


def _graded_reply(q, ok, given, lang):
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    cites = [q["chunk_id"]] if q["chunk_id"] else []
    ref = " [1]" if cites else ""
    if ok:
        return s("**Düzdür!** {explanation}{ref}\n\nNövbəti suala keçmək üçün **Davam** yazın.", explanation=q["explanation"], ref=ref), cites
    return (s("Bu dəfə alınmadı. Sizin cavabınız: {given}. Düzgün cavab: **{answer}**.\n\n{explanation}{ref}\n\n"
              "Mövzunu **İzah** rejimində təkrarlaya və ya **Davam** yazıb yeni sual ala bilərsiniz.",
              given=s(given), answer=s(engine.answer_display(q)), explanation=q["explanation"], ref=ref), cites)


def _practice_flag(q, ok, given) -> str:
    """The practice event's flag: correct, or wrong with the option chosen (T-25: the course's misconceptions)."""
    if ok:
        return "correct"
    return "wrong:" + given[:1] if q["qtype"] == "mcq" and given[:1] in tutor.LETTERS else "wrong"


def practice_turn(c, course, msg, hist, lang="az"):
    """Practice mode (T-25): the course's approved practice questions outside its graded tests (SA-T20), asked one at a
    time and graded on the next turn."""
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    pool = practice_pool(c, course["id"])
    pending = None
    for m in reversed(hist):
        if m["role"] == "assistant":
            if m["meta"].get("practice_qid") and not m["meta"].get("graded"):
                pending = m["meta"]["practice_qid"]
            break
    if pending not in pool:                         # a question a graded test took since is not graded here
        pending = None
    f = engine.fold(msg)
    wants_next = bool(tutor.NEXT_RX.search(f))
    if pending and not wants_next:
        q = q_load(c, pending)
        ok, given = engine.grade(q, msg)
        if ok is None:
            hint = (s("Variantın hərfini yazın (A, B, C və ya D).") if q["qtype"] == "mcq"
                    else s("**Doğru** və ya **Yanlış** yazın.") if q["qtype"] == "tf" else s("Cavabı ədəd kimi yazın."))
            return {"text": s("Cavabınızı tanıya bilmədim.") + " " + hint, "cites": [], "meta": {"mode": "practice", "practice_qid": pending}}
        text, cites = _graded_reply(q, ok, given, lang)
        return {"text": text, "cites": cites, "meta": {"mode": "practice", "practice_qid": pending, "graded": True, "correct": ok,
                                                        "topic": q["topic"], "_event": _practice_flag(q, ok, given)}}
    asked = {m["meta"].get("practice_qid") for m in hist if m["role"] == "assistant"}
    if not pool:
        return {"text": s("Bu fənn üzrə hələ təsdiqlənmiş məşq sualı yoxdur."), "cites": [], "meta": {"mode": "practice"}}
    ids = [] if wants_next else [i for i in _question_hits(course["id"], msg, pool) if i not in asked]
    if not ids:
        rest = [i for i in pool if i not in asked] or pool
        ids = [random.choice(rest)]  # nosec B311 (which practice question comes next, not a secret)
    q = q_load(c, ids[0])
    intro = s("Biliyinizi yoxlayaq.") + "\n\n" if not any(m["meta"].get("practice_qid") for m in hist if m["role"] == "assistant") else ""
    return {"text": intro + tutor.format_practice(q, lang), "cites": [], "meta": {"mode": "practice", "practice_qid": q["id"], "topic": q["topic"]}}


SKIP_RX = re.compile(r"^\W*(?:keç|kec|ötür|skip|next|пропуст\w*|дальше)\W*$", re.I)


def _pending_check(hist):
    """The explanation's check question still waiting for its answer (T-21): the last answer's, unanswered."""
    for m in reversed(hist):
        if m["role"] == "assistant":
            return m["meta"].get("check")
    return None


def check_turn(c, course, check, msg, lang):
    """The answer to the explanation's check question, or None when the message is a new question (T-21). «Keç» skips it."""
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    if SKIP_RX.match(msg):
        return {"text": s("Yaxşı, keçək. Növbəti sualınızı yazın."), "cites": [], "meta": {"mode": "explain", "check_done": "skip"}}
    if len(msg) > 40:
        return None
    if check.get("kind") == "question":
        if check.get("qid") not in practice_pool(c, course["id"]):
            return None
        q = q_load(c, check["qid"])
        ok, given = engine.grade(q, msg)
        if ok is None:
            return None
        text, cites = _graded_reply(q, ok, given, lang)
        return {"text": text, "cites": cites, "meta": {"mode": "explain", "check_done": "question", "correct": ok, "topic": q["topic"],
                                                        "_event": _practice_flag(q, ok, given), "_qid": q["id"]}}
    word = check.get("_answer") or ""
    said = set(engine.terms(msg))
    if not word or "?" in msg or len(engine.tokens(msg)) > 2:      # a gap is filled with a word or two, never a question
        return None
    ok = bool(set(engine.terms(word)) & said)
    text = s("**Düzdür!** Buraxılmış söz: **{w}**.", w=word) if ok else s("Bu dəfə alınmadı. Buraxılmış söz: **{w}**.", w=word)
    cites = [check["id"]] if check.get("id") in engine.INDEX["chunks"].docs else []
    return {"text": text + (" [1]" if cites else ""), "cites": cites, "meta": {"mode": "explain", "check_done": "cloze", "correct": ok}}


def _tutor_course(req, cid: int):
    """The course of a tutor route (SA-T10): another course's tutor answers like a course that does not exist, byte for
    byte; whom course_access lets in does not change."""
    try:
        return course_access(req, cid)
    except HTTPError as ex:
        if ex.status != 403:
            raise
        raise HTTPError(404, "Fənn tapılmadı") from None


BLOCKED = {"exam_open": S_("İmtahan davam edir: imtahan bitənə qədər AI tutor bağlıdır."),
           "quiz_open": S_("Bitməmiş testiniz var: test bitənə qədər AI tutor bağlıdır.")}
NEAR_MINUTES = 10                     # after a test or an exam, no model answers yet (SA-T26)


def _tests_in_progress(c, uid: int, cid: int) -> tuple[bool, bool]:
    """(an unfinished test blocks the tutor, a test ended so lately that no model answers): a timed test of this course
    or a graded test of any course, until its time and QUIZ_GRACE are over (F15, SA-T21)."""
    t = now()
    block = near = False
    for r in rows(c, "SELECT a.started_at, a.finished_at, q.time_limit, q.kind, q.course_id FROM attempts a JOIN quizzes q ON q.id=a.quiz_id "
                     "WHERE a.user_id=? AND a.started_at>=?", (uid, iso(t - timedelta(hours=4)))):
        end = _attempt_end(r["started_at"], r["time_limit"]) + QUIZ_GRACE
        if r["finished_at"]:
            end = min(end, datetime.fromisoformat(r["finished_at"]))
        elif t < end and (r["course_id"] == cid or r["kind"] == "graded"):
            block = True
        near = near or t < end + timedelta(minutes=NEAR_MINUTES)
    return block, near


def _block_reason(c, u, cid: int) -> tuple[str | None, bool]:
    """(why the tutor is closed for this student now, no model may answer): an open exam of the course, an exam the
    student takes or is on the roster of (every course, SA-T21), an unfinished test (F15)."""
    if u["role"] != "student":
        return None, False
    from ..modules.exam import service as exam
    if exam.open_for_course(c, cid) or exam.on_open_roster(c, u["id"]) or exam.taking(c, [u["id"]]):
        return "exam_open", True
    block, near = _tests_in_progress(c, u["id"], cid)
    if block:
        return "quiz_open", True
    return None, near or exam.ended_since(c, u["id"], NEAR_MINUTES)


def _closed_reason(c, u, course) -> str | None:
    """Why the tutor does not answer this person in this course now (read only: the history shows it)."""
    if not privacy.allowed(c, u["id"], "ai"):
        return "consent"
    if u["role"] != "student":
        return None
    from ..modules.syllabus import service as syllabus
    policy = syllabus.tutor_policy(c, course["id"])
    if policy and policy[1]:
        return "syllabus"
    if course["tutor_locked"]:
        return "locked"
    return _block_reason(c, u, course["id"])[0]


def _open_work(c, u, course) -> list[dict]:
    """The student's assignments of the course that still limit the tutor to hints (T-23, F5), from what
    ``classwork.service.list_for`` gives this student: a draft, a scheduled one, another group's and an archived one never."""
    if u["role"] != "student":
        return []
    from ..modules.classwork import service as classwork
    t_now = iso(now())
    out = []
    for w in classwork.list_for(c, u, course["id"]) or []:
        if ai_domain.open_assignment(w, t_now):
            a = classwork.view(c, u, w["id"]) or {}
            out.append({"id": w["id"], "title": w["title"], "text": f"{w['title']}\n{a.get('body') or ''}"})
    return out


def _assignment_hint(course, work: list[dict], text: str, hist: list[dict]) -> dict | None:
    """The open assignment a student's question is about (SA-T23): the question alone, or with the student's two turns
    before it (an assignment split over messages) when the question itself shares a concept with it; a turn that was
    already answered with hints only is not counted again. Compared in every language of the term list
    (``ai.domain.matches``)."""
    if not work:
        return None
    extra = engine.INDEX["tutor_terms"].docs.get(course["id"])
    before = [m["content"] for m, nxt in zip(hist, [*hist[1:], None], strict=False)
              if m["role"] == "user" and not ((nxt or {}).get("meta") or {}).get("hints_only")][-2:]
    own = engine.concept_atoms(text, extra)
    joined = " ".join([*before, text])
    for w in work:
        a_c, t_c = engine.concept_atoms(w["text"], extra), engine.concept_atoms(w["title"], extra)
        if ai_domain.matches(own, a_c, t_c, text, w["text"]):
            return w
        if before and frozenset().union(*own) & frozenset().union(*a_c) and \
                ai_domain.matches(engine.concept_atoms(joined, extra), a_c, t_c, joined, w["text"]):
            return w
    return None


def _inherits_hint(work: list[dict], hist: list[dict], msg: str, topic: str | None) -> dict | None:
    """F16: the turn after a hints-only answer stays hints-only, while its assignment is open, on the same topic or when
    it asks for the answer."""
    last = next((m for m in reversed(hist) if m["role"] == "assistant"), None)
    meta = (last or {}).get("meta") or {}
    aid = (meta.get("assignment") or {}).get("id") if meta.get("hints_only") else None
    w = next((x for x in work if x["id"] == aid), None)
    if w and (tutor._DIRECT.search(msg) or (topic and meta.get("topic") == topic)):
        return w
    return None


@R("GET", "/api/tutor/{cid:int}/history")
def tutor_history(req):
    course = _tutor_course(req, req.params["cid"])
    hs = history(req.db, req.user["id"], course["id"], "tutor", 40)
    usage = ai.usage(req.db, req.user, course["id"])
    reason = _closed_reason(req.db, req.user, course)
    if not reason and req.user["role"] == "student":     # the day's over every course, or this course's only (WALK-T5)
        reason = "limit" if usage["used"] >= usage["limit"] else "course_limit" if usage["course"]["used"] >= usage["course"]["limit"] else None
    return {"course": course_card(req.db, course), "messages": [msg_out(m) for m in hs], "usage": usage,
            "engine": engine.engine_info(req.db), "blocked": {"reason": reason} if reason else None}


@R("POST", "/api/tutor/{cid:int}/ask", roles=("student", "teacher"), slow=True)
def tutor_ask(req):
    """A question to the course's tutor (T-20), in this order, each refusal ending it: the course (another's is 404), the
    consent, the rate, the syllabus's and the teacher's lock, an exam or a test in progress (423 *returned*, so its
    event stays, F8), the day's and the course's limits (counted first, SA-T05), the mode, masking and the injection
    mark, an open assignment (hints only, F16), the search, the engine (a model only when nothing above forbids it,
    F17), the model's answer checked, then every write in this request's one short transaction: nothing is written
    while a model answers (F7)."""
    c, u = req.db, req.user
    course = _tutor_course(req, req.params["cid"])
    body = req.json()
    msg = body.text("message", 2000)
    wanted = body.get("mode")
    if not msg:
        raise HTTPError(400, "Sual boşdur")
    _ai_consent(c, u)
    _ai_quota(u)
    from ..modules.syllabus import service as syllabus
    policy = syllabus.tutor_policy(c, course["id"])         # SA-18: the published AI policy, whatever the course row says
    if u["role"] == "student" and policy and policy[1]:         # SYL-W3: the reason is the syllabus, for as long as it holds
        raise HTTPError(423, "Fənnin sillabusu süni intellektdən istifadəni qadağan edir: bu fənn üzrə tutor bağlıdır.")
    if u["role"] == "student" and course["tutor_locked"]:
        raise HTTPError(423, "Müəllim bu fənn üzrə tutoru müvəqqəti bağlayıb (məsələn, test davam edir).")
    reason, near = _block_reason(c, u, course["id"])
    if reason:
        ai.blocked(c, u, course["id"], reason)
        return json_resp({"error": S(BLOCKED[reason], req.lang), "code": reason, "reason": reason}, 423)
    used = ai.reserve(c, u, course["id"], "tutor")      # counted before it is answered, in its own transaction (SA-T05, F3)
    modes = [m for m in J(course["tutor_modes"], ["socratic"]) if not policy or m in policy[0]] or ["socratic"]
    mode = wanted if wanted in modes else modes[0]
    masking = setting(c, "limits", {}).get("pii_masking", True)
    masked, pii = engine.mask_pii(msg) if masking else (msg, [])
    searched = ai.mask(masked, ai.tokens_of(c, u["id"]))       # the asker's own name is never searched
    injected = ai.injection(msg)
    hist = history(c, u["id"], course["id"], "tutor", 12)
    lang = engine.detect_lang(msg) or req.lang          # F22: the answer in the question's language, the quotations in theirs
    note = None
    hint: dict | None = None
    flagged: list[int] = []
    pending = _pending_check(hist) if mode == "explain" else None
    result = check_turn(c, course, pending, masked, lang) if pending else None
    if result is None and mode == "practice":
        result = practice_turn(c, course, masked, hist, lang)
    elif result is None:
        hits = search_chunks(course["id"], searched)
        if not hits and tutor.follow_up(msg):   # «give me the answer», «I don't know»: the question before it, one step on
            # WALK-T2: earlier follow-ups and answers to a check question are skipped, the first real question decides:
            # one without a source stays so
            asked = [(m["content"], (hist[i + 1].get("meta") or {}) if i + 1 < len(hist) else {}) for i, m in enumerate(hist) if m["role"] == "user"]
            for prev, reply in asked[::-1][:4]:
                if tutor.follow_up(prev) or reply.get("check_done"):
                    continue
                hits = search_chunks(course["id"], ai.mask(engine.mask_pii(prev)[0], ai.tokens_of(c, u["id"])))
                break
        work = _open_work(c, u, course)
        hint = _assignment_hint(course, work, searched, hist) or _inherits_hint(work, hist, msg, tutor.topic_of(hits))
        if hint:
            mode = "socratic"                       # an open assignment's question: hints only, whatever was asked (T-23)
        # SEC-T-4: what goes to a model is checked, its title and heading too (a FAQ's heading is a student's topic title)
        flagged = [h["id"] for h in hits if ai.injection(f"{h['material']}\n{h['heading']}\n{h['text']}")]
        safe = [h for h in hits if h["id"] not in flagged]
        if hits and safe and hits[0]["id"] not in flagged and not hint and not injected and not near:
            use, note = ai.gate(c, u)     # the operator's and the administrator's switches, the budget, a teacher's cap, the consent
            if use:
                try:   # earlier turns are stored as typed; the whole body is masked again before it leaves the platform
                    # (ai.sender). The toggle only changes the offline engine: nothing leaves unmasked (Checkpoint F, SA-F5)
                    result = tutor.llm_tutor(mode, engine.mask_pii(msg)[0], safe, _masked_history(hist, True), course, lang,
                                             ai.sender(c, u, course["id"], "tutor"))
                    if mode == "explain":
                        result = tutor.attach_check(result, _check_for(c, course, searched, safe), lang)
                except tutor.Refused:
                    note = T3("Modelin cavabı yoxlamadan keçmədi: cavabı oflayn mühərrik verdi.")
                except Exception as ex:  # noqa: BLE001  network, address, size, format: the offline engine answers
                    note = T3("LLM əlçatan olmadı ({err}); demo mühərrik istifadə edildi.", err=ai.failure(ex))
        if result is None:
            graded = _graded_chunks(c, course["id"]) if mode == "explain" else frozenset()
            result = tutor.compose_tutor(
                mode, masked, hits, hist, course, lang, hints_only=bool(hint), assignment_text=(hint or {}).get("text", ""),
                example_for=lambda topic: _example_of(course["id"], topic),
                practice=_check_for(c, course, searched, hits) if mode == "explain" else None, banned=graded)
    _ai_consent_to_write(c, u)         # SA-T08: a consent withdrawn while the model was answering keeps nothing
    meta = {k: v for k, v in result["meta"].items() if k not in ("_event", "_qid")}
    if hint:
        meta.update({"hints_only": True, "assignment": {"id": hint["id"], "title": hint["title"]}})
    if injected:
        meta["injection"] = True
    if note:
        meta["note"] = note
    um = save_msg(c, u["id"], course["id"], "tutor", "user", msg, meta={"mode": mode, "pii": pii})
    am = save_msg(c, u["id"], course["id"], "tutor", "assistant", result["text"], cite_store(result["cites"]), meta)
    _events(c, u, course["id"], mode, meta, result["meta"], masked, hint, injected, flagged)
    return {"user": {"id": um, "role": "user", "content": msg, "meta": {"mode": mode, "pii": pii}, "cites": []},
            "answer": msg_out({"id": am, "role": "assistant", "content": result["text"], "meta": meta, "rating": None,
                               "created_at": iso(now()), "cites": cite_store(result["cites"])}),
            "usage": used}


def _events(c, u, cid, mode, meta, raw, masked, hint, injected, flagged):
    """The question's events for the course's anonymous insights (students only, SA-T07)."""
    topic = meta.get("topic")
    if raw.get("_event"):
        ai.event(c, u, cid, "practice", mode=mode, topic=topic, ref=raw.get("_qid") or meta.get("practice_qid"), flag=raw["_event"])
    elif not meta.get("check_done") and not meta.get("graded") and meta.get("kind") not in ("greeting", "thanks"):
        ai.event(c, u, cid, "no_source" if meta.get("no_source") else "ask", mode=mode, topic=topic, text=masked)
    if hint:
        ai.event(c, u, cid, "assignment_hint", mode=mode, topic=topic, ref=hint["id"])
    if injected:
        ai.event(c, u, cid, "injection", mode=mode, flag="question")
    for chunk in flagged:
        ai.event(c, u, cid, "injection", mode=mode, ref=chunk, flag="source")


def _graded_chunks(c, cid: int) -> frozenset:
    """The sections a graded test's questions were made from: no check question is cut out of them (SA-T20)."""
    ids = sorted(graded_questions(c, cid))
    if not ids:
        return frozenset()
    return frozenset(r["chunk_id"] for r in rows(c, f"SELECT chunk_id FROM questions WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))  # nosec B608
                     if r["chunk_id"])


def _check_for(c, course, text: str, hits: list[dict]) -> dict | None:
    """The explanation's check question (T-21): an approved practice question of the course about the same topic, in no
    graded test (SA-T20); None lets the tutor cut a gap out of the material instead."""
    if not hits:
        return None
    pool = practice_pool(c, course["id"])
    ids = _question_hits(course["id"], f"{hits[0]['heading']} {text}", pool, 4)
    chunks, topic = {h["id"] for h in hits}, tutor.topic_of(hits)
    for qid in ids:            # WALK-T8: a question of another topic is no check of this one: the material's gap instead
        q = q_load(c, qid)
        if q["chunk_id"] in chunks or q["topic"] == topic:
            return {"kind": "question", "q": q}
    return None


def _example_of(cid: int, topic: str) -> dict | None:
    """The course's worked example of a topic, for the Socratic ladder's last steps (T-21)."""
    found = engine.retrieve(engine.INDEX["chunks"], topic, 1, where=lambda m: m["course_id"] == cid and engine._is_example(m))
    return found[0] if found else None


@R("POST", "/api/tutor/{cid:int}/clear")
def tutor_clear(req):
    _tutor_course(req, req.params["cid"])
    req.db.execute("DELETE FROM messages WHERE user_id=? AND course_id=? AND channel='tutor'", (req.user["id"], req.params["cid"]))
    return {"ok": True}


@R("POST", "/api/messages/{id:int}/rate")
def rate(req):
    """A rating of one's own tutor or campus answer (SA-T28): 1, -1 or 0 (taken back); anything else is 400, any other
    message (a question of one's own, someone else's) 404."""
    c, u = req.db, req.user
    r = req.json().integer("rating", 0)
    if r not in (1, 0, -1):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="rating"))
    m = row(c, "SELECT id, course_id, channel, meta FROM messages WHERE id=? AND user_id=? AND role='assistant' AND channel IN ('tutor','campus')",
            (req.params["id"], u["id"]))
    if not m:
        raise HTTPError(404, "Mesaj tapılmadı")
    c.execute("UPDATE messages SET rating=? WHERE id=?", (r or None, m["id"]))
    if m["channel"] == "tutor" and m["course_id"]:
        ai.rate(c, u, m["course_id"], m["id"], r, (J(m["meta"], {}) or {}).get("topic"))
    return {"ok": True}


@R("POST", "/api/tutor/{cid:int}/forward", roles=("student",))
def forward(req):
    """A question forwarded to the course's teachers as a private forum topic (SA-T27): at most 5 in 10 minutes and 20 a
    day; the context is the student's own tutor answer named by ``message_id`` (never text from the page); the teacher's
    notice names the course only."""
    c, u = req.db, req.user
    course = _tutor_course(req, req.params["cid"])
    b = req.json()
    q = b.text("question", 2000)
    if not q:
        raise HTTPError(400, "Sual boşdur")
    mid = b.integer("message_id", 0)
    if not LIMITS["tutor_forward"].hit(f"u{u['id']}") or not LIMITS["tutor_forward_day"].hit(f"u{u['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    ctx = row(c, "SELECT content FROM messages WHERE id=? AND user_id=? AND course_id=? AND channel='tutor' AND role='assistant'",
              (mid, u["id"], course["id"])) if mid else None
    # a private topic of the course forum: its author and the course's teachers read it (Task 33, Checkpoint E SEC-E1)
    c.execute("INSERT INTO teacher_questions(course_id,student_id,anonymous,title,question,context,status,created_at,updated_at,private) "
              "VALUES(?,?,?,?,?,?,'open',?,?,1)", (course["id"], u["id"], 1 if b.get("anonymous") else 0, " ".join(q.split())[:80], q,
                                                 ctx["content"][:1500] if ctx else "", iso(now()), iso(now())))
    notify(c, course["teacher_id"], "question", "Yeni tələbə sualı", T3("{course}: tutordan yönləndirilmiş sual", course=course["name"]), "/teacher/questions")
    audit(c, u["id"], "forward_question", "course", course["code"])
    return {"ok": True}


# ---------------------------------------------------------------- campus assistant
@R("GET", "/api/campus/history")
def campus_history(req):
    return {"messages": [msg_out(m, kb=True) for m in history(req.db, req.user["id"], None, "campus", 40)]}


@R("POST", "/api/campus/ask")
def campus_ask(req):
    c, u = req.db, req.user
    msg = req.json().text("message", 1500)
    if not msg:
        raise HTTPError(400, "Sual boşdur")
    _ai_consent(c, u)
    _ai_quota(u)
    used = ai.reserve(c, u, None, "campus")
    masked, pii = engine.mask_pii(msg)
    from ..modules.assistant import service as assistant      # here: that module imports this one
    result = assistant.campus_answer(c, u, masked, req.lang)    # rooms and the next lesson (Task 31), then the knowledge base
    _ai_consent_to_write(c, u)
    um = save_msg(c, u["id"], None, "campus", "user", msg, meta={"pii": pii})
    meta = {**result["meta"], "actions": result["actions"]}
    am = save_msg(c, u["id"], None, "campus", "assistant", result["text"], result["cites"], meta)
    return {"user": {"id": um, "role": "user", "content": msg, "meta": {"pii": pii}, "cites": []},
            "answer": {"id": am, "role": "assistant", "content": result["text"], "meta": meta, "cites": kb_cite_list(result["cites"])},
            "usage": used}


@R("POST", "/api/campus/clear")
def campus_clear(req):
    req.db.execute("DELETE FROM messages WHERE user_id=? AND channel='campus'", (req.user["id"],))
    return {"ok": True}


# ---------------------------------------------------------------- quizzes
def quiz_out(c, qz, uid=None):
    out = {k: qz[k] for k in ("id", "course_id", "title", "kind", "time_limit", "attempts", "created_at", "show_explanations")}
    out["questions"] = len(J(qz["question_ids"], []))
    co = row(c, "SELECT name, color FROM courses WHERE id=?", (qz["course_id"],))
    out["course"], out["color"] = co["name"], co["color"]
    if uid:
        every = rows(c, "SELECT * FROM attempts WHERE quiz_id=? AND user_id=? ORDER BY id DESC", (qz["id"], uid))
        ats = [a for a in every if a["finished_at"]]
        # an attempt is used from its start: the one that still takes answers goes on (``open``), the job ends the others
        out["open"] = next((a["id"] for a in every if not a["finished_at"] and not _attempt_over(a["started_at"], qz["time_limit"])), None)
        out["used"] = min(len(every), qz["attempts"])
        out["best"] = round(100 * max(a["score"] / a["max_score"] for a in ats)) if ats else None
        out["last_attempt"] = ats[0]["id"] if ats else None
        out["can_start"] = bool(out["open"]) or len(every) < qz["attempts"]
    return out


@R("GET", "/api/quizzes", roles=("student",))
def student_quizzes(req):
    c, u = req.db, req.user
    qs = rows(c, "SELECT q.* FROM quizzes q JOIN enrollments e ON e.course_id=q.course_id WHERE e.user_id=? AND q.published=1 ORDER BY q.id DESC", (u["id"],))
    return [quiz_out(c, q, u["id"]) for q in qs]


def q_public(q):
    return {"id": q["id"], "qtype": q["qtype"], "text": q["text"], "options": q["options"], "unit": q.get("unit") or "", "topic": q["topic"], "bloom": q["bloom"]}


@R("POST", "/api/quizzes/{id:int}/start", roles=("student",))
def quiz_start(req):
    """A new attempt, or the one still open: a page opened again goes on with the same questions, answers and time left."""
    c, u = req.db, req.user
    begin(c)
    qz = row(c, "SELECT * FROM quizzes WHERE id=? AND published=1", (req.params["id"],))
    if not qz:
        raise HTTPError(404, "Test tapılmadı")
    course_access(req, qz["course_id"])
    info = quiz_out(c, qz, u["id"])
    if not info["can_start"]:
        raise HTTPError(409, "Cəhd limiti bitib")
    aid = info["open"] or c.execute("INSERT INTO attempts(quiz_id,user_id,answers,details,score,max_score,started_at) VALUES(?,?,?,?,?,?,?)",
                                    (qz["id"], u["id"], "{}", "[]", 0, info["questions"], iso(now()))).lastrowid
    a = rows(c, "SELECT started_at, answers FROM attempts WHERE id=?", (aid,))[0]
    qs = [q_public(q_load(c, qid)) for qid in J(qz["question_ids"], [])]
    end = _attempt_end(a["started_at"], qz["time_limit"])
    return {"attempt_id": aid, "quiz": info, "questions": qs, "answers": J(a["answers"], {}) or {}, "deadline": iso(end),
            "remaining_s": max(0, int((end - now()).total_seconds()))}


def attempt_result(c, a):
    qz = row(c, "SELECT * FROM quizzes WHERE id=?", (a["quiz_id"],))
    return {"id": a["id"], "quiz": quiz_out(c, qz), "score": a["score"], "max_score": a["max_score"],
            "percent": round(100 * a["score"] / a["max_score"]) if a["max_score"] else 0,
            "details": J(a["details"], []), "finished_at": a["finished_at"], "started_at": a["started_at"]}


def _own_attempt(req) -> dict:
    a = row(req.db, "SELECT * FROM attempts WHERE id=? AND user_id=?", (req.params["id"], req.user["id"]))
    if not a:
        raise HTTPError(404, "Cəhd tapılmadı")
    return a


def _answers(a: dict, qz: dict, sent: dict) -> dict:
    """The attempt's kept answers under the sent ones: this test's questions only; null takes an answer back."""
    if any(not isinstance(v, (str, int, float, type(None))) or len(str(v)) > 2000 or v in (math.inf, -math.inf) for v in sent.values()):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="answers"))
    ids = {str(i) for i in J(qz["question_ids"], [])}
    both = {**(J(a["answers"], {}) or {}), **{k: v for k, v in sent.items() if k in ids}}
    return {k: v for k, v in both.items() if v is not None}


@R("PUT", "/api/attempts/{id:int}/answers", roles=("student",))
def attempt_answers(req):
    """The answers chosen since the last call, kept with the attempt: every page of it goes on with them, and they are
    graded whichever page submits, or none."""
    c = req.db
    begin(c)
    a = _own_attempt(req)
    qz = row(c, "SELECT * FROM quizzes WHERE id=?", (a["quiz_id"],))
    if a["finished_at"] or _attempt_over(a["started_at"], qz["time_limit"]):
        raise HTTPError(409, "Bu cəhd bitib: cavab qəbul olunmur")
    c.execute("UPDATE attempts SET answers=? WHERE id=?", (json.dumps(_answers(a, qz, req.json().obj("answers")), ensure_ascii=False), a["id"]))
    return {"saved": True}


def _finish(c, a: dict, qz: dict, answers: dict, at: str, late: bool):
    """Grade the attempt and close it (under the write lock, on an attempt read under it)."""
    details, score = [], 0
    for qid in J(qz["question_ids"], []):
        q = q_load(c, qid)
        given = answers.get(str(qid))
        ok, shown = (engine.grade(q, given) if given not in (None, "") else (False, "—"))
        ok = bool(ok)
        score += ok
        cite = cite_list([q["chunk_id"]]) if q["chunk_id"] else []
        details.append({"qid": qid, "text": q["text"], "qtype": q["qtype"], "options": q["options"], "given": shown, "correct": ok,
                        "answer": engine.answer_display(q), "explanation": q["explanation"], "topic": q["topic"], "source": cite[0] if cite else None})
    c.execute("UPDATE attempts SET answers=?, details=?, score=?, finished_at=? WHERE id=?",
              (json.dumps(answers, ensure_ascii=False), json.dumps(details, ensure_ascii=False), score, at, a["id"]))
    audit(c, a["user_id"], "quiz_submit", "quiz", f"{qz['title']}: {score}/{len(details)}" + (" (vaxt bitib)" if late else ""))


@R("POST", "/api/attempts/{id:int}/submit", roles=("student",))
def attempt_submit(req):
    c = req.db
    begin(c)                                    # of two submissions the first counts; an answer another page keeps is in it or refused
    a = _own_attempt(req)
    if not a["finished_at"]:
        qz = row(c, "SELECT * FROM quizzes WHERE id=?", (a["quiz_id"],))
        sent = req.json().obj("answers")
        # the time limit is enforced here, not only by the browser timer: an answer sent late is not graded, one kept in time is
        late = _attempt_over(a["started_at"], qz["time_limit"])
        _finish(c, a, qz, _answers(a, qz, {} if late else sent), iso(now()), late)
        a = _own_attempt(req)
    return attempt_result(c, a)


def finish_overdue(c) -> str:
    """The job ``quiz.finish``: an attempt nobody submitted ends with its time, graded with the answers it kept. The
    student gets a result and the teacher sees the attempt; before, it stayed unfinished for ever. One short transaction
    each: a whole group's test does not hold the write lock."""
    done = 0
    for x in rows(c, "SELECT a.id, a.started_at, q.time_limit FROM attempts a JOIN quizzes q ON q.id=a.quiz_id WHERE a.finished_at IS NULL"):
        if not _attempt_over(x["started_at"], x["time_limit"]):
            continue
        begin(c)
        a = row(c, "SELECT * FROM attempts WHERE id=? AND finished_at IS NULL", (x["id"],))
        try:
            if a:                               # else its page submitted it just now
                qz = row(c, "SELECT * FROM quizzes WHERE id=?", (a["quiz_id"],))
                _finish(c, a, qz, _answers(a, qz, {}), iso(_attempt_end(a["started_at"], qz["time_limit"])), True)
                done += 1
            c.commit()
        except HTTPError:                       # a question deleted from the bank: this test opens for nobody; the others go on
            c.rollback()
    return f"finished {done}"


@R("GET", "/api/attempts/{id:int}", roles=("student",))
def attempt_get(req):
    return attempt_result(req.db, _own_attempt(req))


# ---------------------------------------------------------------- teacher
@R("GET", "/api/teacher/home", roles=("teacher",))
def teacher_home(req):
    c, u = req.db, req.user
    cs = courses(req)
    for co in cs:       # Task 51 (T-30): the anonymous summary of the AI module, five students at least (SA-T30)
        co["insights"] = ai.insights(c, u, co, full=False)
    qs = teacher_questions(req)
    done = row(c, "SELECT COUNT(*) n, COALESCE(SUM(m.minutes),0) mins FROM academy_progress p JOIN academy_modules m ON m.id=p.module_id "
                  "WHERE p.user_id=? AND p.status='completed'", (u["id"],))
    total = row(c, "SELECT COUNT(*) n FROM academy_modules")["n"]
    t = now()
    today = []
    day = t.date().isoformat()
    held = {k["id"] for k in cs for first, last in [term_span(c, k["id"])] if first <= day <= last}     # not a next term's rows
    for x in rows(c, "SELECT * FROM timetable WHERE weekday=? ORDER BY start", (t.isoweekday(),)):
        co = next((k for k in cs if k["id"] == x["course_id"]), None)
        if co and co["id"] in held:
            today.append({**x, "course": co["name"], "color": co["color"], "course_id": co["id"]})
    excused = rows(c, "SELECT u.full_name student, l.day, co.name course FROM attendance a JOIN lessons l ON l.id=a.lesson_id JOIN courses co ON co.id=l.course_id "
                      "JOIN users u ON u.id=a.user_id WHERE co.teacher_id=? AND a.status='excused' ORDER BY l.day DESC LIMIT 5", (u["id"],))
    return {"user": {"full_name": u["full_name"], "title": u["title"]}, "courses": cs, "questions": [q for q in qs if q["status"] == "open"][:4],
            "open_questions": sum(q["status"] == "open" for q in qs), "today": today, "excused": excused,
            "academy": {"done": done["n"], "total": total, "hours": round(done["mins"] / 60, 1)},
            "drafts": row(c, "SELECT COUNT(*) n FROM questions q JOIN courses co ON co.id=q.course_id WHERE co.teacher_id=? AND q.status='draft'", (u["id"],))["n"]}


@R("POST", "/api/courses/{id:int}/materials", roles=("teacher",), slow=True)   # SEC-T-2: a PDF can take its 15 s extraction limit
def upload_material(req):
    c = req.db
    co = course_access(req, req.params["id"])
    if not LIMITS["upload"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    b = req.json()
    name = b.text("filename", 200) or "material.txt"
    try:
        data = base64.b64decode(b.text("content_b64"), validate=False)
    except ValueError:
        raise HTTPError(400, "Fayl oxunmadı") from None
    if not data:
        raise HTTPError(400, "Fayl boşdur")
    if len(data) > store.MAX_FILE:
        raise HTTPError(413, "Fayl 10 MB-dan böyükdür")
    try:
        text = engine.extract_text(name, data)
    except ValueError as ex:
        raise HTTPError(400, str(ex)) from None
    except Exception:
        raise HTTPError(400, "Fayldan mətn çıxarmaq mümkün olmadı") from None
    if len(text.strip()) < 40:
        raise HTTPError(400, "Fayldan kifayət qədər mətn çıxarılmadı")
    title = (b.text("title") or re.sub(r"\.[^.]+$", "", name)).strip()[:200]
    if not text.lstrip().startswith("# "):              # a deck's or a PDF's "## Slayd/Səhifə N" still gets the title (T-10)
        text = f"# {title}\n\n" + text
    replaces = b.integer("replaces", None, lo=1)
    if replaces is not None:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")                # two uploads replacing one version: the second sees the first
        old = row(c, f"SELECT m.uploaded_by FROM materials m WHERE m.id=? AND m.course_id=? AND {CURRENT}", (replaces, co["id"]))  # nosec B608
        if not old:
            raise HTTPError(404, "Material tapılmadı")
        if co["teacher_id"] != req.user["id"] and old["uploaded_by"] != req.user["id"]:
            raise HTTPError(403, "Bu fənn sizə aid deyil")
    try:
        original = store.save_file(c, req.user["id"], name, data, accept="material")      # Task 22: the file itself is kept
    except ValueError as ex:
        raise HTTPError(400, str(ex)) from None
    info = store.add_material(c, co["id"], title, name, text, req.user["id"], file_id=original["id"], replaces_id=replaces)
    audit(c, req.user["id"], "material_upload", "course", f"{co['code']}: {title}")
    return {"ok": True, **info, "title": title}


@R("DELETE", "/api/materials/{id:int}", roles=("teacher",))
def material_delete(req):
    m = row(req.db, "SELECT * FROM materials WHERE id=?", (req.params["id"],))
    if not m:
        raise HTTPError(404, "Material tapılmadı")
    co = course_access(req, m["course_id"])
    if co["teacher_id"] != req.user["id"] and m["uploaded_by"] != req.user["id"]:
        raise HTTPError(403, "Bu fənn sizə aid deyil")             # a unit's teacher removes only what that teacher uploaded
    store.delete_material(req.db, m["id"])
    audit(req.db, req.user["id"], "material_delete", "material", m["title"])
    return {"ok": True}


@R("PUT", "/api/courses/{id:int}/tutor", roles=("teacher",))
def tutor_settings(req):
    co = course_access(req, req.params["id"], head=True)
    b = req.json()
    modes = [m for m in b.array("modes") if isinstance(m, str) and m in tutor.MODES] or ["socratic"]
    from ..modules.syllabus import service as syllabus
    policy = syllabus.tutor_policy(req.db, co["id"])         # S6: the published syllabus's AI policy binds the tutor
    if policy and any(m not in policy[0] for m in modes):
        raise HTTPError(400, "Sillabusun AI siyasəti bu tutor rejiminə icazə vermir")
    if policy and policy[1] and not b.get("locked"):
        raise HTTPError(400, "Sillabusun AI siyasəti süni intellekti qadağan edir: tutor bağlı qalır")
    terms = co.get("tutor_terms") or ""
    if "terms" in b:            # the head's own synonyms for the tutor's search: literal phrases, never a pattern (T-12, SA-T13)
        terms, bad = engine.clean_terms(b.text("terms"))
        if bad == 0:
            raise HTTPError(400, T3("Terminlər ən çox {n} sətir ola bilər", n=engine.TERM_LINES))
        if bad:
            raise HTTPError(400, T3("Sətir {n}: «termin = sinonim, sinonim» şəklində olmalıdır (ən çox {max} simvol)",
                                    n=bad, max=engine.TERM_CHARS))
    req.db.execute("UPDATE courses SET tutor_modes=?, tutor_rules=?, tutor_locked=?, tutor_terms=? WHERE id=?",
                   (json.dumps(modes), b.text("rules", 2000), 1 if b.get("locked") else 0, terms or None, co["id"]))
    if terms != (co.get("tutor_terms") or ""):
        engine.INDEX["tutor_terms"].add(co["id"], terms)
        store.log_index(req.db, "tutor_terms", [co["id"]])         # every worker's search reads the new lines
    audit(req.db, req.user["id"], "tutor_settings", "course", co["code"])
    return course_detail(req)


@R("GET", "/api/teacher/questions", roles=("teacher",))
def teacher_questions(req):
    qs = rows(req.db, "SELECT tq.*, co.name course, co.color, u.full_name student FROM teacher_questions tq JOIN courses co ON co.id=tq.course_id "
                      "JOIN users u ON u.id=tq.student_id WHERE co.teacher_id=? ORDER BY tq.status='answered', tq.id DESC", (req.user["id"],))
    for q in qs:
        if q["anonymous"]:                           # no id either: it names the student elsewhere (Checkpoint E, OLD-1)
            q["student"] = "Anonim tələbə"
            q.pop("student_id", None)
    return qs


@R("POST", "/api/teacher/questions/{id:int}/answer", roles=("teacher",))
def answer_question(req):
    c = req.db
    a = req.json().text("answer")
    if not a:
        raise HTTPError(400, "Cavab boşdur")
    from ..modules.qa import service as qa                  # the topic's accepted reply in the forum; the FAQ follows it (Task 33)
    if qa.answer(c, req.user, req.params["id"], a[:3000])[0] == "missing":
        raise HTTPError(404, "Sual tapılmadı")
    return {"ok": True}


# ---------------------------------------------------------------- studio
def q_out(c, q):
    q = dict(q)
    for k, d in (("options", []), ("answer", None), ("flags", [])):
        if isinstance(q.get(k), str):
            q[k] = J(q[k], d)
    src = cite_list([q["chunk_id"]]) if q.get("chunk_id") else []
    q["source"] = src[0] if src else None
    return q


@R("POST", "/api/studio/generate", roles=("teacher",))
def studio_generate(req):
    c, u = req.db, req.user
    _ai_quota(u)
    b = req.json()
    co = course_access(req, b.integer("course_id", 0))
    count = b.integer("count", 6, 1, 15)
    types = [t for t in (b.array("types") or ["mcq", "tf", "numeric"]) if t in ("mcq", "tf", "numeric")] or ["mcq"]
    material_id = b.integer("material_id")
    if material_id:
        chunks = rows(c, "SELECT id, heading, text FROM chunks WHERE material_id=? AND course_id=? ORDER BY seq", (material_id, co["id"]))
    else:
        chunks = rows(c, "SELECT id, heading, text FROM chunks WHERE course_id=? ORDER BY material_id, seq", (co["id"],))
    if not chunks:
        raise HTTPError(400, "Əvvəlcə material yükləyin")
    course_gl = [g for m in rows(c, f"SELECT text FROM materials m WHERE course_id=? AND {CURRENT}", (co["id"],))  # nosec B608
                 for g in engine.glossary(m["text"])]
    gen = engine.generate_questions(chunks, course_gl, count, types, seed=random.randint(1, 10 ** 6))
    if not gen:
        raise HTTPError(422, "Materialdan sual yaratmaq mümkün olmadı. Materialda «Termin — tərif» formatında anlayışlar olmalıdır.")
    existing = rows(c, "SELECT text FROM questions WHERE course_id=? AND status='approved'", (co["id"],))
    out = []
    for g in gen:
        flags = ["source_ok"] + (["similar"] if any(engine.similarity(g["text"], x["text"]) > 0.55 for x in existing) else [])
        qid = c.execute("INSERT INTO questions(course_id,chunk_id,qtype,text,options,answer,unit,explanation,bloom,difficulty,topic,status,origin,flags,created_by,created_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?,?,'draft','ai',?,?,?)",
                        (co["id"], g["chunk_id"], g["qtype"], g["text"], json.dumps(g["options"], ensure_ascii=False), json.dumps(g["answer"]),
                         g.get("unit", ""), g["explanation"], g["bloom"], g["difficulty"], g["topic"], json.dumps(flags), u["id"], iso(now()))).lastrowid
        q = row(c, "SELECT * FROM questions WHERE id=?", (qid,))
        store.index_question(q)
        store.log_index(c, "questions", [qid])
        out.append(q_out(c, q))
    audit(c, u["id"], "ai_generate", "course", f"{co['code']}: {len(out)} sual")
    return {"questions": out, "engine": engine.engine_info(c)}


@R("GET", "/api/questions", roles=("teacher",))
def questions(req):
    co = course_access(req, req.qint("course_id", 0))
    st = req.query.get("status")
    sql = "SELECT * FROM questions WHERE course_id=?" + (" AND status=?" if st else "") + " ORDER BY status='approved', id DESC"
    return [q_out(req.db, q) for q in rows(req.db, sql, (co["id"], st) if st else (co["id"],))]


def _own_question(req, q):
    """A question is changed by the course's head teacher or by the teacher who made it (Checkpoint C, S1)."""
    co = course_access(req, q["course_id"])
    if co["teacher_id"] != req.user["id"] and q["created_by"] != req.user["id"]:
        raise HTTPError(403, "Bu fənn sizə aid deyil")
    return co


@R("PUT", "/api/questions/{id:int}", roles=("teacher",))
def question_update(req):
    c = req.db
    begin(c)                                    # no exam opens between the check and the write; options and answer stay one edit's
    q = q_load(c, req.params["id"])
    _own_question(req, q)
    _exam_question_free(c, q)
    b = req.json()
    fields = {k: str(b[k])[:3000] for k in ("text", "explanation", "topic", "bloom", "difficulty", "unit") if k in b}
    options = [str(o)[:300] for o in b.array("options")][:6] if "options" in b else q["options"]
    answer = b["answer"] if "answer" in b else q["answer"]
    _check_answer(q["qtype"], options, answer)
    if "options" in b:
        fields["options"] = json.dumps(options, ensure_ascii=False)
    if "answer" in b:
        fields["answer"] = json.dumps(answer)
    if b.get("status") in ("draft", "approved"):
        if q.get("purpose") == "exam" and q["status"] == "approved" and b["status"] == "draft":
            raise HTTPError(400, "Təsdiqlənmiş imtahan sualı qaralamaya qaytarılmır")   # its purpose would come loose (Checkpoint D)
        fields["status"] = b["status"]
    if "purpose" in b:                                  # chosen by the time the question is first approved, then fixed (Task 26)
        if b["purpose"] not in ("practice", "exam"):
            raise HTTPError(400, "Sualın təyinatı məşq və ya imtahan olmalıdır")
        if q["status"] == "approved" and b["purpose"] != (q.get("purpose") or "practice"):
            raise HTTPError(400, "Təsdiqlənmiş sualın təyinatı dəyişdirilə bilməz")
        fields["purpose"] = b["purpose"]
    if fields:
        # bandit B608: column names from a fixed whitelist
        c.execute(f"UPDATE questions SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), q["id"]))  # nosec B608
    nq = row(c, "SELECT * FROM questions WHERE id=?", (q["id"],))
    store.index_question(nq)
    store.log_index(c, "questions", [nq["id"]])
    if (q.get("purpose") or "practice") == "exam" and fields:
        store.audit(c, req.user["id"], "exam_question_changed", "question", f"#{q['id']} · {', '.join(sorted(fields))}")
    return q_out(c, nq)


def _exam_question_free(c, q):
    from ..modules.exam import service as exam
    if exam.question_locked(c, q):
        raise HTTPError(409, "İmtahan açıq ikən onun sualı dəyişdirilmir və silinmir")


def _check_answer(qtype, options, answer):
    """A stored answer must be gradable: an edited question with an answer outside its options broke every quiz submit."""
    if qtype == "mcq":
        ok = isinstance(answer, int) and not isinstance(answer, bool) and len(options) >= 2 and 0 <= answer < len(options)
    elif qtype == "tf":
        ok = isinstance(answer, bool)
    else:
        try:
            ok = not isinstance(answer, bool) and math.isfinite(float(answer))
        except (TypeError, ValueError):
            ok = False
    if not ok:
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="answer"))


@R("DELETE", "/api/questions/{id:int}", roles=("teacher",))
def question_delete(req):
    begin(req.db)
    q = q_load(req.db, req.params["id"])
    _own_question(req, q)
    _exam_question_free(req.db, q)
    if (q.get("purpose") or "practice") == "exam":
        store.audit(req.db, req.user["id"], "exam_question_deleted", "question", f"#{q['id']}")
    req.db.execute("DELETE FROM questions WHERE id=?", (q["id"],))
    engine.INDEX["questions"].remove(q["id"])
    store.log_index(req.db, "questions", [q["id"]], "delete")
    return {"ok": True}


@R("GET", "/api/teacher/quizzes", roles=("teacher",))
def teacher_quizzes(req):
    c = req.db
    out = []
    for qz in rows(c, "SELECT q.* FROM quizzes q JOIN courses co ON co.id=q.course_id WHERE co.teacher_id=? ORDER BY q.id DESC", (req.user["id"],)):
        o = quiz_out(c, qz)
        ats = rows(c, "SELECT score, max_score FROM attempts WHERE quiz_id=? AND finished_at IS NOT NULL", (qz["id"],))
        o["attempts_count"] = len(ats)
        o["avg"] = round(100 * sum(a["score"] / a["max_score"] for a in ats) / len(ats)) if ats else None
        out.append(o)
    return out


@R("POST", "/api/quizzes", roles=("teacher",))
def quiz_create(req):
    c = req.db
    b = req.json()
    co = course_access(req, b.integer("course_id", 0))
    ids = list(dict.fromkeys(b.ids("question_ids", 200)))
    if not ids:
        raise HTTPError(400, "Ən azı bir sual seçin")
    ok = {r["id"] for r in rows(c, f"SELECT id FROM questions WHERE course_id=? AND status='approved' AND purpose='practice' "  # nosec B608
                                   f"AND id IN ({','.join('?' * len(ids))})", (co["id"], *ids))}
    if len(ok) != len(ids):                             # an exam question never goes into a practice test (Task 26)
        raise HTTPError(400, "Yalnız təsdiqlənmiş məşq sualları testə əlavə oluna bilər")
    title = b.text("title", 200) or "Yeni test"
    kind = "graded" if b.get("kind") == "graded" else "practice"
    qid = c.execute("INSERT INTO quizzes(course_id,title,kind,question_ids,time_limit,attempts,show_explanations,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (co["id"], title, kind, json.dumps(ids), b.integer("time_limit", 15, 1, 180),
                     b.integer("attempts", 3 if kind == "practice" else 1, 1, 10), 1, iso(now()))).lastrowid
    studs = [r["user_id"] for r in rows(c, "SELECT user_id FROM enrollments WHERE course_id=?", (co["id"],))]
    notify(c, studs, "quiz", T3("Yeni test: {title}", title=title), T3("{course} · {n} sual", course=co["name"], n=len(ids)), "/student/quizzes")
    audit(c, req.user["id"], "quiz_publish", "quiz", title)
    return quiz_out(c, row(c, "SELECT * FROM quizzes WHERE id=?", (qid,)))


@R("GET", "/api/quizzes/{id:int}/results", roles=("teacher",))
def quiz_results(req):
    c = req.db
    qz = row(c, "SELECT * FROM quizzes WHERE id=?", (req.params["id"],))
    if not qz:
        raise HTTPError(404, "Test tapılmadı")
    course_access(req, qz["course_id"])
    ats = rows(c, "SELECT * FROM attempts WHERE quiz_id=? AND finished_at IS NOT NULL", (qz["id"],))
    lows, labels = tenant.bands(tenant.load(c)["grading"]["scale"])
    buckets, per_q = [0] * len(labels), {}
    for a in ats:
        p = 100 * a["score"] / a["max_score"] if a["max_score"] else 0
        buckets[tenant.band(p, lows)] += 1
        for d in J(a["details"], []):
            s = per_q.setdefault(d["qid"], [0, 0])
            s[0] += 1
            s[1] += bool(d.get("correct"))
    qs = []
    for qid in J(qz["question_ids"], []):
        q = q_load(c, qid)
        n, k = per_q.get(qid, [0, 0])
        qs.append({"id": qid, "text": q["text"], "topic": q["topic"], "bloom": q["bloom"], "n": n, "correct_rate": round(100 * k / n) if n else None})
    return {"quiz": quiz_out(c, qz), "attempts": len(ats), "avg": round(sum(100 * a["score"] / a["max_score"] for a in ats) / len(ats)) if ats else None,
            "buckets": buckets, "labels": labels, "questions": qs}
