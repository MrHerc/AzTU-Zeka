"""Classwork (Task 22; Task 50, classroom): assignments set by a course's teachers, the work their students hand in, version
by version with files and a private comment thread, graded into the journal.

Who sees what (SA-02): a teacher reaches the students of their own teaching units only (``scope``: the units' groups and
subgroups through ``timetable.service.audience``; every student for the course's teacher when the course has no unit);
admin, the offices and the leadership reach nothing here (the routes refuse their roles). A student reaches a published
assignment they are in the audience of today (``repo.audience``) and their own work. Anything outside that is answered
as missing, whatever the reason (SA-03). A score reaches the journal only through ``journal.service``.
"""
from __future__ import annotations

import os
import shutil
import time
from datetime import timedelta
from pathlib import Path

from ...core import jobs
from ...core.i18n import E, Lit, T3
from ...legacy import store
from ...legacy.store import audit, iso, notify, now
from ..exam import service as exam
from ..journal import service as journal
from ..timetable import domain as rules
from ..timetable import service as timetable
from . import domain, filecheck, repo

TEACHERS = ("teacher", "dept_head")
PURPOSES = ("submission",)                         # classwork files; the teacher's own come with Task 50's next batch
ORPHAN_AFTER = timedelta(hours=24)
DISK_FREE = (5 * 2 ** 30, 0.05)                    # an upload needs 5 GB and 5% of the data disk free (SA-12)


def _today() -> str:
    return now().date().isoformat()


def _components(c, co: dict) -> dict[str, float]:
    """The components a score may count toward: every column of the grade table but attendance and the exam."""
    return {x["key"]: x["max"] for x in journal.columns(c, co) if x["kind"] == "component"}


# ---------------------------------------------------------------- scope (S1, SA-02)
def scope(c, user, co: dict) -> list[tuple[list[int], int | None]] | None:
    """What a teacher covers in a course: [(groups, subgroup)] of their own active units (a unit without a teacher is the
    course teacher's; one without groups covers every group); every student, [([], None)], for the course's teacher
    when the course has no unit; None: nothing. The session's role counts: a teacher grant without a unit gives nothing.
    The one place that changes when the learning scope moves (the integrity programme's S1)."""
    if user["role"] not in TEACHERS:
        return None
    mine = repo.units_of(c, co["id"], user["id"])
    if not mine:
        return [([], None)] if co["teacher_id"] == user["id"] and not repo.has_units(c, co["id"]) else None
    aud = timetable.audience(c, [u["id"] for u in mine])
    return [aud[u["id"]] for u in mine]


def covers(sc: list | None, student: dict | None) -> bool:
    return bool(sc and student) and any(rules.attends(student, groups, sub) for groups, sub in sc or [])  # type: ignore[arg-type]


def _teaching(c, user, course_id: int):
    """(course, scope) when the user teaches some of its students, else None."""
    co = repo.course(c, course_id)
    sc = scope(c, user, co) if co else None
    return (co, sc) if sc else None


def _mine(c, user, aid: int):
    """(assignment, course, scope) of a teacher's course; None otherwise (a draft too: the teacher sees their drafts)."""
    a = repo.assignment(c, aid)
    t = _teaching(c, user, a["course_id"]) if a else None
    return (a, *t) if t else None


def _for_student(c, user, aid: int):
    """(assignment, the student's audience row) when the assignment is published and the student is in its audience
    today; None otherwise: a draft, another group's work, an ended enrolment and no such id read the same (SA-03)."""
    if user["role"] != "student":
        return None
    a = repo.assignment(c, aid)
    if not a or not a["published_at"]:
        return None
    me = repo.audience(c, a["course_id"], _today(), aid, user["id"])
    return (a, me[0]) if me else None


def _due(a: dict, student: dict, sub: dict | None, exts: list[dict] | None = None) -> str:
    exts = exts if exts is not None else []
    own = next((x["due_at"] for x in exts if x["student_id"] == student["id"]), None)
    grp = next((x["due_at"] for x in exts if x["student_id"] is None and x["group_id"] == student["group_id"]), None)
    return domain.effective_due(a["due_at"], grp, own, sub.get("revision_due") if sub else None)


PUBLIC = ("id", "course_id", "course", "course_code", "title", "body", "due_at", "max_score", "component", "late_rule", "week", "topic",
          "published_at")


# ---------------------------------------------------------------- assignments
def list_for(c, user, course_id: int) -> list[dict] | None:
    """A teacher's view (with the counts of their own students) or a student's (with their own work); None for anyone else."""
    t = _teaching(c, user, course_id)
    if t:
        co, sc = t
        day = _today()
        mine = {s["id"] for s in repo.audience(c, course_id, day) if covers(sc, s)}
        subs = repo.course_submissions(c, course_id)
        out = []
        for a in repo.of_course(c, course_id):
            own = [s for s in subs if s["assignment_id"] == a["id"] and s["student_id"] in mine]
            out.append({**a, "submitted": sum(1 for s in own if s["submitted_at"]), "graded": sum(1 for s in own if s["score"] is not None)})
        return out
    if user["role"] != "student" or not repo.audience(c, course_id, _today(), None, user["id"]):
        return None
    t_now = iso(now())
    out = []
    for w in repo.work_of(c, user["id"], _today(), course_id):
        sub = _sub_of_work(w)
        due = domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"])
        out.append({**{k: w[k] for k in PUBLIC if k in w}, "due_at": due, "assigned_due_at": w["due_at"],
                    "submission": domain.student_view(sub, due, t_now), "state": domain.student_state(sub, due, t_now)})
    return out


def _sub_of_work(w: dict) -> dict | None:
    if not w["sub_id"]:
        return None
    return {**{k: w[k] for k in domain.STUDENT_KEYS if k in w}, "id": w["sub_id"], **{k: w[k] for k in domain.RETURNED_ONLY if k in w}}


def create(c, user, course_id: int, body) -> tuple[str, object]:
    t = _teaching(c, user, course_id)
    if not t:
        return "missing", None
    co, sc = t
    values, problem = domain.assignment_input(body, _components(c, co))
    if problem:
        return "invalid", problem
    at = iso(now())
    aid = repo.insert(c, course_id, values, user["id"], at)
    repo.set_targets(c, aid, _own_groups(c, co, sc))
    audit(c, user["id"], "assignment_create", "course", f"#{course_id} · {values['title']}")
    return "ok", teacher_view(c, user, aid)


def _own_groups(c, co: dict, sc: list) -> list[tuple[int, int | None]]:
    """An assignment's targets by default: none (the whole course) for a teacher who covers every group of it whole (a
    lecturer), else the groups (and subgroups) of the teacher's own units, so a seminar teacher's assignment reaches
    their own students only."""
    if any(not groups and sub is None for groups, sub in sc):
        return []
    course = repo.course_groups(c, co["id"])
    out = {(g, sub) for groups, sub in sc for g in (groups or course)}
    if all((g, None) in out for g in course):
        return []
    return sorted(out, key=lambda x: (x[0], x[1] or 0))


def teacher_view(c, user, aid: int) -> dict | None:
    m = _mine(c, user, aid)
    if not m:
        return None
    a, co, sc = m
    day, t_now = _today(), iso(now())
    students = [s for s in repo.audience(c, co["id"], day, aid) if covers(sc, s)]
    subs = {s["student_id"]: s for s in repo.submissions_of(c, aid)}
    exts = repo.extensions(c, aid)
    counts = dict.fromkeys(domain.STATES, 0)
    for s in students:
        counts[domain.state(subs.get(s["id"]), _due(a, s, subs.get(s["id"]), exts), t_now)] += 1
    return {**a, "targets": repo.targets(c, aid), "files": repo.files_of_assignment(c, aid), "students": len(students), "counts": counts}


def view(c, user, aid: int) -> dict | None:
    """The assignment page: the teacher's view, or the student's with their own work, its versions and their files."""
    if user["role"] in TEACHERS:
        return teacher_view(c, user, aid)
    f = _for_student(c, user, aid)
    if not f:
        return None
    a, me = f
    sub = repo.submission_of(c, aid, user["id"])
    due = _due(a, me, sub, repo.extensions(c, aid, user["id"]))
    t_now = iso(now())
    return {**{k: a[k] for k in PUBLIC}, "due_at": due, "assigned_due_at": a["due_at"], "files": repo.files_of_assignment(c, aid),
            "state": domain.student_state(sub, due, t_now), "submission": domain.student_view(sub, due, t_now),
            "versions": _versions(c, sub, a, check=False) if sub else [], "limits": _limits()}


def _limits() -> dict:
    return {"files": domain.MAX_FILES, "file_mb": filecheck.MAX_FILE // 2 ** 20, "total_mb": domain.MAX_TOTAL // 2 ** 20,
            "text": domain.TEXT_MAX, "accept": sorted({"." + k for k in filecheck.KINDS})}


def _versions(c, sub: dict, a: dict, check: bool) -> list[dict]:
    """The versions handed in, newest first, with their files; ``check``: the teacher's page recomputes each receipt (SA-20)."""
    vs = repo.versions(c, sub["id"])
    files = repo.version_files(c, [v["id"] for v in vs])
    out = []
    for v in vs:
        mine = [f for f in files if f["version_id"] == v["id"]]
        x = {**{k: v[k] for k in ("version_no", "text", "submitted_at", "late", "receipt")},
             "files": [{k: f[k] for k in ("id", "filename", "size", "scan")} for f in mine]}
        if check:
            x["receipt_ok"] = None if not v["receipt"] else v["receipt"] == domain.receipt(
                a["id"], sub["student_id"], v["version_no"], v["submitted_at"], v["text"], [f["sha256"] for f in mine])
        out.append(x)
    return out


# ---------------------------------------------------------------- handing in (CW-11)
def submit(c, user, aid: int, body) -> tuple[str, object]:
    """('ok', the work) | ('missing', None) | ('invalid', reason) | ('late', reason). A new version until the work is graded;
    after a return for revision, another one. The files must be the student's own classwork uploads, not handed in with
    another work, at most MAX_FILES and MAX_TOTAL bytes."""
    text, ids, problem = domain.work_input(body)
    repo.lock(c)
    f = _for_student(c, user, aid)
    if not f:
        return "missing", None
    if problem:
        return "invalid", problem
    a, me = f
    prev = repo.submission_of(c, aid, user["id"])
    files = repo.usable_files(c, user["id"], ids, prev["id"] if prev else None) if ids else []
    if len(files) != len(ids):
        return "invalid", E("Fayl tapılmadı və ya bu işə aid deyil")
    if sum(x["size"] for x in files) > domain.MAX_TOTAL:
        return "invalid", E("Faylların cəmi {n} MB-dan çox ola bilməz", n=domain.MAX_TOTAL // 2 ** 20)
    if prev and prev["score"] is not None and not prev["revision_at"]:
        return "invalid", E("Göndəriş artıq qiymətləndirilib")
    at = iso(now())
    due = _due(a, me, prev, repo.extensions(c, aid, user["id"]))
    late = domain.is_late(at, due)
    if late and a["late_rule"] == "refuse":
        return "late", E("Son tarix keçib: bu tapşırıq gecikmiş göndərişi qəbul etmir")
    saved = repo.save_submission(c, aid, user["id"], at, late)
    if not saved:
        return "invalid", E("Göndəriş artıq qiymətləndirilib")
    sid, no = saved
    by_id = {x["id"]: x for x in files}
    receipt = domain.receipt(aid, user["id"], no, at, text, [by_id[i]["sha256"] for i in ids])
    vid = repo.add_version(c, sid, no, text, at, late, receipt)
    repo.add_version_files(c, vid, ids)
    audit(c, user["id"], "work_submitted", "submission", f"#{sid} · v{no} · {receipt[:16]}")
    # the receipt leaves the database with the student (SA-20); the device that just handed it in is not buzzed
    notify(c, user["id"], "assignment", T3("Təhvil qəbul olundu: {title}", title=Lit(a["title"])),
           T3("Versiya {n} · qəbz {receipt}", n=no, receipt=Lit(receipt)), f"/student/work/{aid}", push=False)
    sub = repo.submission(c, sid)
    return "ok", {**domain.student_view(sub, due, at), "receipt": receipt}       # type: ignore[dict-item]


# ---------------------------------------------------------------- the teacher's reading and grading
def submissions(c, user, aid: int) -> list[dict] | None:
    """The work of the teacher's own students in the assignment's audience, with each one's versions."""
    m = _mine(c, user, aid)
    if not m:
        return None
    a, co, sc = m
    mine = {s["id"] for s in repo.audience(c, co["id"], _today(), aid) if covers(sc, s)}
    out = []
    for s in repo.submissions_of(c, aid):
        if s["student_id"] in mine and (s["submitted_at"] or s["score"] is not None):
            out.append({**s, "versions": _versions(c, s, a, check=True)})
    return out


def _reads_work(c, user, course_id: int, student_id: int) -> bool:
    """A teacher reads a student's work when their scope covers the student's enrolment (an ended one too)."""
    t = _teaching(c, user, course_id)
    return bool(t) and covers(t[1] if t else None, repo.enrolment(c, course_id, student_id))


def submission(c, user, sid: int) -> dict | None:
    """Its student (in the student's form) and the teachers who cover the student read a submission."""
    s = repo.submission(c, sid)
    if not s:
        return None
    a = repo.assignment(c, s["assignment_id"])
    if user["role"] == "student":
        if s["student_id"] != user["id"] or not a["published_at"]:
            return None
        me = repo.enrolment(c, a["course_id"], user["id"])
        due = _due(a, me, s, repo.extensions(c, a["id"], user["id"])) if me else a["due_at"]
        return {**domain.student_view(s, due, iso(now())), "versions": _versions(c, s, a, check=False)}  # type: ignore[dict-item]
    if not _reads_work(c, user, s["course_id"], s["student_id"]):
        return None
    me = repo.enrolment(c, a["course_id"], s["student_id"])
    st = domain.state(s, _due(a, me, s, repo.extensions(c, a["id"], s["student_id"])), iso(now()))
    return {**s, "state": st, "versions": _versions(c, s, a, check=True)}


def grade(c, user, sid: int, body) -> tuple[str, object]:
    """Score and feedback; the student's total of the component's graded assignments goes to the grade journal. The
    student sees them once the work is returned."""
    s = repo.submission(c, sid)
    if not s or not _reads_work(c, user, s["course_id"], s["student_id"]):
        return "missing", None
    v = body.get("score")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= s["max_score"]:
        return "invalid", E("Bal 0 ilə {max} arasında olmalıdır", max=s["max_score"])
    fb = body.get("feedback")
    if fb is not None and not isinstance(fb, str):
        return "invalid", E("Yanlış dəyər: {field}", field="feedback")
    feedback = (fb or "").strip()[:5000] or None
    co = repo.course(c, s["course_id"])
    comps = _components(c, co)
    if s["component"] not in comps:                     # the grading scheme changed after the assignment was set
        return "invalid", E("Komponent fənnin sxemində yoxdur: {x}", x=s["component"])
    at = iso(now())
    repo.grade(c, sid, round(float(v), 2), feedback, user["id"], at)
    total = domain.component_total(repo.graded_scores(c, s["course_id"], s["student_id"], s["component"]), comps[s["component"]])
    status, problem = journal.write_cell(c, user, s["course_id"], s["student_id"], s["component"], total, f"Tapşırıq: {s['title']}")
    if status != "ok":
        return status, problem
    audit(c, user["id"], "assignment_graded", "submission", f"#{sid} · {v}")
    return "ok", submission(c, user, sid)


# ---------------------------------------------------------------- private comments (CW-12)
def _thread_of(c, user, aid: int, student) -> tuple[dict, int] | None:
    """(assignment, the student whose thread it is): a student's own always (whatever ``student`` says, SA-08); a
    teacher's for a student of the assignment's audience their scope covers."""
    if user["role"] == "student":
        f = _for_student(c, user, aid)
        return (f[0], user["id"]) if f else None
    m = _mine(c, user, aid)
    if not m or not isinstance(student, int):
        return None
    a, co, sc = m
    me = repo.audience(c, co["id"], _today(), aid, student)
    return (a, student) if me and covers(sc, me[0]) else None


def thread(c, user, aid: int, student) -> dict | None:
    t = _thread_of(c, user, aid, student)
    if not t:
        return None
    return {"assignment_id": aid, "student_id": t[1], "comments": repo.comments(c, aid, t[1])}


def comment(c, user, aid: int, student, body) -> tuple[str, object]:
    t = _thread_of(c, user, aid, student)
    if not t:
        return "missing", None
    text, problem = domain.comment_input(body)
    if problem:
        return "invalid", problem
    a, sid = t
    cid = repo.add_comment(c, aid, sid, user["id"], text, iso(now()))
    # the text stays in the portal: a lock screen or an inbox shows whose work it is about, never what was said (SA-33)
    title = T3("Yeni şərh: {title}", title=Lit(a["title"]))
    if user["role"] == "student":
        co = repo.course(c, a["course_id"])
        me = repo.enrolment(c, co["id"], sid)
        to = [t_["id"] for t_ in repo.course_teachers(c, co["id"]) if covers(scope(c, t_, co), me)]
        if to:
            notify(c, to, "comment", title, Lit(co["name"]), f"/teacher/course/{co['id']}")
    else:
        notify(c, sid, "comment", title, Lit(a["course"]), f"/student/work/{aid}")
    return "ok", repo.comment(c, cid)


def waiting(c, a: dict) -> list[int]:
    """The students of the assignment's audience today who have handed nothing in (the deadline reminder)."""
    done = {s["student_id"] for s in repo.submissions_of(c, a["id"]) if s["submitted_at"]}
    return [s["id"] for s in repo.audience(c, a["course_id"], _today(), a["id"]) if s["id"] not in done]


# ---------------------------------------------------------------- "My work" (CW-13)
TABS = {"assigned": "todo", "revision": "todo", "missing": "missing", "submitted": "submitted", "returned": "returned"}


def my_work(c, user, status: str, course_id: int | None, frm: str | None, to: str | None) -> dict:
    """Every published assignment of the student's courses that is for them today, in the student's form, the graded tests
    of those courses (shown, taken on their own page) and the exams as dates: a fixed number of queries."""
    day, t_now = _today(), iso(now())
    work = repo.work_of(c, user["id"], day, course_id)
    items, counts = [], dict.fromkeys(("todo", "missing", "submitted", "returned"), 0)
    for w in work:
        sub = _sub_of_work(w)
        due = domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"])
        st = domain.student_state(sub, due, t_now)
        tab = TABS[st]
        if (frm and due[:10] < frm) or (to and due[:10] > to):
            continue
        counts[tab] += 1
        if status and tab != status:
            continue
        items.append({"id": w["id"], "course_id": w["course_id"], "course": w["course"], "course_code": w["course_code"],
                      "title": w["title"], "due_at": due, "assigned_due_at": w["due_at"], "max_score": w["max_score"], "week": w["week"],
                      "topic": w["topic"], "state": st, "tab": tab, "submission": domain.student_view(sub, due, t_now)})
    courses = [{"id": x["id"], "name": x["name"], "code": x["code"]} for x in repo.enrolled_courses(c, user["id"], day)]
    ids = [course_id] if course_id else [x["id"] for x in courses]
    ids = [i for i in ids if any(x["id"] == i for x in courses)]
    return {"items": items, "counts": counts, "courses": courses, "tests": repo.graded_quizzes(c, user["id"], ids),
            "exams": exam.dates_for(c, ids, frm, to)}


def days_ahead(n: int) -> list[str]:
    today = now().date()
    return [today.isoformat(), (today + timedelta(days=n)).isoformat()]


def to_do(c, uid: int) -> int:
    """The menu's count of "My work": assignments still to hand in before their due time, or sent back for revision."""
    t_now = iso(now())
    return sum(1 for w in repo.work_of(c, uid, _today()) if TABS[domain.student_state(
        _sub_of_work(w), domain.effective_due(w["due_at"], w["group_due"], w["student_due"], w["revision_due"]), t_now)] == "todo")


# ---------------------------------------------------------------- files (CW-10)
def file_for(c, user, fid: int) -> dict | None:
    """A classwork file to its owner, and a submission's file to the teachers who cover its student (SA-02, SA-08)."""
    f = repo.file(c, fid)
    if not f:
        return None
    if f["owner_id"] == user["id"]:
        return f
    if user["role"] in TEACHERS and any(_reads_work(c, user, s["course_id"], s["student_id"]) for s in repo.file_submissions(c, fid)):
        return f
    return None


def upload_tmp() -> Path:
    return store.UPLOADS / "tmp"


def disk_ok() -> bool:
    try:
        u = shutil.disk_usage(store.DATA)
    except OSError:
        return True                                  # no answer from the disk is not a reason to refuse
    return u.free >= DISK_FREE[0] and u.free >= DISK_FREE[1] * u.total


def keep_upload(c, user, up: dict) -> dict:
    """Move a checked upload into the content-addressed store and give it its row (SA-17: the blob is in place before the
    row that names it, under the write lock the clean-up job also takes)."""
    repo.lock(c)
    dest = store.UPLOADS / f"{up['sha256']}.bin"
    try:
        os.replace(up["path"], dest)
    except PermissionError:                          # Windows: the same bytes are open for a download; they are already there
        os.utime(dest)
    if os.name == "posix":
        os.chmod(dest, 0o600)
    fid = repo.add_file(c, user["id"], up["name"], filecheck.MIME[up["kind"]], up["size"], up["sha256"], dest.name, "submission",
                        "basic", iso(now()))
    return {"id": fid, "filename": up["name"], "size": up["size"], "scan": "basic"}


def clean_files(c) -> str:
    """Hourly: classwork uploads never handed in within a day, their blobs when no row names them and nothing wrote them in
    the last day, and spooled bodies older than a day (SA-17)."""
    before = iso(now() - ORPHAN_AFTER)
    old = time.time() - ORPHAN_AFTER.total_seconds()
    rows_ = blobs = parts = 0
    for purpose in PURPOSES:
        repo.lock(c)
        for f in repo.orphan_files(c, purpose, before, 500):
            repo.drop_file(c, f["id"])
            rows_ += 1
            p = store.UPLOADS / f["path"]
            if not repo.path_used(c, f["path"]) and p.is_file() and p.stat().st_mtime < old:
                p.unlink()
                blobs += 1
        c.commit()
    tmp = upload_tmp()
    for p in tmp.glob("*.part") if tmp.is_dir() else ():
        try:
            if p.stat().st_mtime < old:
                p.unlink()
                parts += 1
        except FileNotFoundError:
            pass
    return f"files {rows_} · blobs {blobs} · parts {parts}"


jobs.periodic("classwork.files", timedelta(hours=1), clean_files)
