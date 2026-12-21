"""HTTP routes of classwork (Task 22; Task 50, classroom). The URLs of Task 22 are kept. Only students and teachers reach
them: the offices, the leadership and the administrator are refused by role before any object is read (SA-04), and every
object outside the caller's reach is the same 404 (SA-03)."""
from __future__ import annotations

import functools
import math
import urllib.parse

from ...core.security import LIMITS
from ...core.i18n import E, S_, lit3
from ...core.web import HTTPError, Response, Upload
from ...legacy import common, store
from . import filecheck, service

STUDENT, TEACHERS = ("student",), service.TEACHERS
BOTH = STUDENT + TEACHERS
GONE, GONE_WORK, GONE_FILE = S_("Tapşırıq tapılmadı"), S_("Göndəriş tapılmadı"), S_("Fayl tapılmadı")
# CR-ACC-1: the keys of an answer that hold what a teacher or a student typed: an assignment's title, text and topic, a
# rubric, a work's text, feedback, notes and file names, a comment, a post. Everything else (course and component
# names, terms, T3 labels) is localised as usual; state codes are never translated anyway.
TYPED = frozenset({"title", "body", "text", "feedback", "note", "revision_note", "score_reason", "topic", "filename", "rubric"})


def as_typed(v, key: str = ""):
    """The answer with each typed text as the same text in every language: shown as written, never from the catalogue."""
    if isinstance(v, dict):
        return {k: as_typed(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [as_typed(x, key) for x in v]
    return lit3(v) if key in TYPED else v


def R(method: str, pattern: str, **kw):
    """The legacy router's decorator, the handler's answer passed through ``as_typed`` first."""
    def deco(fn):
        @functools.wraps(fn)
        def handler(req):
            return as_typed(fn(req))
        return common.R(method, pattern, **kw)(handler)
    return deco


def _answer(status, value, missing=GONE):
    if status == "missing":
        raise HTTPError(404, missing)
    if status in ("invalid", "late", "conflict"):
        raise HTTPError(400 if status == "invalid" else 409, value)
    if status == "forbidden":
        raise HTTPError(403, value)
    return value


def _limit(name: str, key: str):
    if not LIMITS[name].hit(key):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")


def _found(value, missing=GONE):
    if value is None:
        raise HTTPError(404, missing)
    return value


@R("GET", "/api/courses/{id:int}/assignments", roles=BOTH)
def assignments(req):
    return _found(service.list_for(req.db, req.user, req.params["id"]), "Fənn tapılmadı")


@R("POST", "/api/courses/{id:int}/assignments", roles=TEACHERS)
def create(req):
    return _answer(*service.create(req.db, req.user, req.params["id"], req.json(), gate=lambda: _limit("cw_assign", f"u{req.user['id']}")),
                   missing="Fənn tapılmadı")


@R("GET", "/api/courses/{id:int}/weeks", roles=TEACHERS)
def weeks(req):
    """The weeks of the course's published syllabus an assignment may be linked to (CW-41)."""
    return _found(service.weeks(req.db, req.user, req.params["id"]), "Fənn tapılmadı")


@R("GET", "/api/courses/{id:int}/assignments/sources", roles=TEACHERS)
def copy_sources(req):
    """The teacher's own earlier assignments of this course's code (CW-42)."""
    return {"items": _found(service.copy_sources(req.db, req.user, req.params["id"]), "Fənn tapılmadı")}


@R("POST", "/api/courses/{id:int}/assignments/copy", roles=TEACHERS)
def copy(req):
    return _answer(*service.copy(req.db, req.user, req.params["id"], req.json(), gate=lambda: _limit("cw_assign", f"u{req.user['id']}")))


@R("GET", "/api/assignments/{id:int}", roles=BOTH)
def assignment(req):
    return _found(service.view(req.db, req.user, req.params["id"]))


@R("POST", "/api/assignments/{id:int}/submit", roles=STUDENT)
def submit(req):
    """A new version; at most LIMITS['cw_submit'] an hour per assignment, counted for a valid one only (its rows stay)."""
    key = f"u{req.user['id']}a{req.params['id']}"
    return _answer(*service.submit(req.db, req.user, req.params["id"], req.json(), gate=lambda: _limit("cw_submit", key)))


@R("GET", "/api/assignments/{id:int}/submissions", roles=TEACHERS, audit_read="class_list")
def submissions(req):
    out = _found(service.submissions(req.db, req.user, req.params["id"]))
    _list_read(req, f"A{req.params['id']}")
    return out


def _list_read(req, what: str):
    """SA-04: a teacher's list of students' work is one audit row per request, the object being the assignment (A…), the
    class (C…/G…) or the review queue."""
    req.read_owner, req.read_object = "class", what


@R("GET", "/api/submissions/{id:int}", roles=BOTH, audit_read="submission")
def submission(req):
    s = _found(service.submission(req.db, req.user, req.params["id"]), GONE_WORK)
    req.read_owner, req.read_object = s.get("student_id", req.user["id"]), s["id"]
    return s


@R("POST", "/api/submissions/{id:int}/grade", roles=TEACHERS)
def grade(req):
    return _answer(*service.grade(req.db, req.user, req.params["id"], req.json()), missing=GONE_WORK)


# ---------------------------------------------------------------- the teacher's side (CW-20, CW-21)
@R("PUT", "/api/assignments/{id:int}", roles=TEACHERS)
def edit(req):
    return _answer(*service.edit(req.db, req.user, req.params["id"], req.json()))


@R("DELETE", "/api/assignments/{id:int}", roles=TEACHERS)
def remove(req):
    return _answer(*service.remove(req.db, req.user, req.params["id"]))


@R("POST", "/api/assignments/{id:int}/publish", roles=TEACHERS)
def publish(req):
    """«Dərc et»: a draft or a scheduled assignment now (CW-44)."""
    return _answer(*service.publish_now(req.db, req.user, req.params["id"]))


@R("POST", "/api/assignments/{id:int}/restore", roles=TEACHERS)
def restore(req):
    return _answer(*service.restore(req.db, req.user, req.params["id"]))


@R("POST", "/api/assignments/{id:int}/files", roles=TEACHERS)
def add_files(req):
    return _answer(*service.add_files(req.db, req.user, req.params["id"], req.json()))


@R("DELETE", "/api/assignments/{id:int}/files/{fid:int}", roles=TEACHERS)
def drop_file(req):
    return _answer(*service.drop_file(req.db, req.user, req.params["id"], req.params["fid"]))


@R("POST", "/api/assignments/{id:int}/extend", roles=TEACHERS)
def extend(req):
    return _answer(*service.extend(req.db, req.user, req.params["id"], req.json()))


@R("POST", "/api/assignments/{id:int}/remind", roles=TEACHERS)
def remind(req):
    """«Xatırlat» (CW-32): the chosen students who still owe the work, each at most once in 12 hours."""
    return _answer(*service.remind_students(req.db, req.user, req.params["id"], req.json(),
                                            gate=lambda: _limit("cw_remind", f"u{req.user['id']}a{req.params['id']}")))


@R("POST", "/api/assignments/{id:int}/students/{uid:int}/grade", roles=TEACHERS)
def grade_student(req):
    return _answer(*service.grade_student(req.db, req.user, req.params["id"], req.params["uid"], req.json()))


@R("POST", "/api/assignments/{id:int}/grades", roles=TEACHERS)
def grade_many(req):
    return _answer(*service.grade_many(req.db, req.user, req.params["id"], req.json()))


@R("POST", "/api/submissions/{id:int}/return", roles=TEACHERS)
def return_one(req):
    return _answer(*service.return_one(req.db, req.user, req.params["id"], req.json()), missing=GONE_WORK)


@R("POST", "/api/assignments/{id:int}/return", roles=TEACHERS)
def return_many(req):
    return _answer(*service.return_many(req.db, req.user, req.params["id"], req.json()))


@R("POST", "/api/submissions/{id:int}/revision", roles=TEACHERS)
def revision(req):
    return _answer(*service.revision(req.db, req.user, req.params["id"], req.json()), missing=GONE_WORK)


# ---------------------------------------------------------------- «Siniflərim» (CW-22)
@R("GET", "/api/classes", roles=TEACHERS)
def classes(req):
    return service.classes(req.db, req.user)


@R("GET", "/api/classes/department", roles=("dept_head",))
def department(req):
    """A department head's read-only view: the department's courses with the counts of their work only (CW-45)."""
    return service.department(req.db, req.user)


@R("GET", "/api/classes/department/{course:int}", roles=("dept_head",))
def department_course(req):
    return _found(service.department_course(req.db, req.user, req.params["course"]), "Fənn tapılmadı")


@R("GET", "/api/classes/review", roles=TEACHERS, audit_read="class_list")
def review(req):
    out = service.review_queue(req.db, req.user, req.qint("page", 1, 1, 10 ** 6))
    _list_read(req, "review")
    return out


@R("GET", "/api/classes/{course:int}/{group:int}", roles=TEACHERS, audit_read="class_list")
def class_page(req):
    out = _found(service.class_page(req.db, req.user, req.params["course"], req.params["group"], req.qint("subgroup", None, 1, 9)),
                 S_("Sinif tapılmadı"))
    _list_read(req, f"C{req.params['course']}/G{req.params['group']}")
    return out


@R("GET", "/api/assignments/{id:int}/status", roles=TEACHERS, audit_read="class_list")
def assignment_status(req):
    out = _found(service.status(req.db, req.user, req.params["id"], req.qint("group", None, 1, 2 ** 62), req.qint("subgroup", None, 1, 9)))
    _list_read(req, f"A{req.params['id']}")
    return out


# ---------------------------------------------------------------- class posts (CW-24)
@R("GET", "/api/courses/{id:int}/posts", roles=BOTH)
def posts(req):
    return _found(service.posts(req.db, req.user, req.params["id"], req.qint("before", None, 1, 2 ** 62)), "Fənn tapılmadı")


@R("POST", "/api/courses/{id:int}/posts", roles=TEACHERS)
def post_create(req):
    return _answer(*service.post_create(req.db, req.user, req.params["id"], req.json(),
                                        gate=lambda: _limit("cw_post", f"u{req.user['id']}c{req.params['id']}")), missing="Fənn tapılmadı")


@R("PUT", "/api/posts/{id:int}", roles=TEACHERS)
def post_edit(req):
    return _answer(*service.post_edit(req.db, req.user, req.params["id"], req.json()), missing=S_("Elan tapılmadı"))


@R("DELETE", "/api/posts/{id:int}", roles=TEACHERS)
def post_delete(req):
    return _answer(*service.post_delete(req.db, req.user, req.params["id"]), missing=S_("Elan tapılmadı"))


# ---------------------------------------------------------------- private comments (CW-12)
@R("GET", "/api/assignments/{id:int}/comments", roles=BOTH, audit_read="thread")
def comments(req):
    t = _found(service.thread(req.db, req.user, req.params["id"], req.qint("student")))
    req.read_owner, req.read_object = t["student_id"], req.params["id"]
    return t


@R("POST", "/api/assignments/{id:int}/comments", roles=BOTH)
def add_comment(req):
    if not LIMITS["cw_comment"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    return _answer(*service.comment(req.db, req.user, req.params["id"], req.qint("student"), req.json()))


# ---------------------------------------------------------------- "My work" (CW-13)
@R("GET", "/api/me/work", roles=STUDENT)
def my_work(req):
    status = req.query.get("status") or ""
    if status not in ("", *service.TABS.values()):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="status"))
    days = [req.query.get(k) or None for k in ("from", "to")]
    if any(d and not (len(d) == 10 and d[4] == d[7] == "-" and d.replace("-", "").isdigit()) for d in days):
        raise HTTPError(400, "Tarix İİİİ-AA-GG formatında olmalıdır")
    ahead = req.qint("days", None, 0, 60)               # the next N days by the server's calendar (the home page's card)
    if ahead is not None:
        days = service.days_ahead(ahead)
    return service.my_work(req.db, req.user, status, req.qint("course"), days[0], days[1])


# ---------------------------------------------------------------- files (CW-10)
def _admit(req):
    """Before a byte of the body is read (SA-10, SA-12): the administrator's switch (SA-60), the name's type, the count
    and size limits, free disk space."""
    if not service.uploads_on(req.db):
        raise HTTPError(503, "Fayl yükləmə müvəqqəti dayandırılıb. Bir az sonra yenidən cəhd edin.")
    name = store.clean_name(req.query.get("name") or "")
    kind, problem = filecheck.name_problem(name)
    if problem:
        raise HTTPError(400, problem)
    if not req.length:
        raise HTTPError(400, "Fayl boşdur")
    staff = req.user["role"] in TEACHERS
    if staff and req.length > service.MATERIAL_MAX:        # decision 11: a teacher's file stays at the material limit
        raise HTTPError(413, E("Fayl çox böyükdür (maks. {n} MB)", n=service.MATERIAL_MAX // 2 ** 20))
    uid = req.user["id"]
    if not LIMITS["upload"].hit(f"u{uid}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    if not LIMITS["cw_upload_mb_staff" if staff else "cw_upload_mb"].hit(f"u{uid}", cost=math.ceil(req.length / 2 ** 20)):
        raise HTTPError(429, "Bu gün üçün fayl yükləmə həddinə çatdınız. Sabah yenidən cəhd edin.")
    if not service.disk_ok():
        raise HTTPError(503, "Serverdə yer azdır: fayl qəbul olunmur. Bir az sonra yenidən cəhd edin.")
    req.upload = {"name": name, "kind": kind}


def _inspect(path, req) -> dict:
    """The spooled file's content against its name (SA-14): in the upload stream, outside a handler slot."""
    with open(path, "rb") as fp:
        kind, problem = filecheck.check(fp, req.upload["name"], req.length)
    if problem:
        raise HTTPError(400, problem)
    return {"kind": kind}


@R("POST", "/api/classwork/files", roles=BOTH, upload=Upload(filecheck.MAX_FILE, service.upload_tmp, _admit, _inspect))
def upload(req):
    """The raw body of one file (application/octet-stream, ?name=), checked: a student's work file until handed in, a
    teacher's file until attached to an assignment or a post."""
    return service.keep_upload(req.db, req.user, req.upload)


@R("GET", "/api/admin/classwork", roles=("admin",))
def admin_classwork(req):
    """SA-60: whether students and teachers may upload classwork files."""
    return {"uploads": service.uploads_on(req.db)}


@R("PUT", "/api/admin/classwork", roles=("admin",))
def set_admin_classwork(req):
    """SA-60: the uploads off (an incident) or on again, at once in every worker, audited; downloads go on."""
    on = req.json().get("uploads")
    if not isinstance(on, bool):
        raise HTTPError(400, E("Yanlış dəyər: {field}", field="uploads"))
    return {"uploads": service.set_uploads(req.db, req.user, on)}


@R("GET", "/api/classwork/files/{id:int}", roles=BOTH, audit_read="file")
def file_get(req):
    """Always a download (SA-15): never shown in the portal's origin, whatever the file holds."""
    f = _found(service.file_for(req.db, req.user, req.params["id"]), GONE_FILE)
    try:
        data = (store.UPLOADS / f["path"]).read_bytes()
    except OSError:
        raise HTTPError(404, GONE_FILE) from None
    req.read_owner, req.read_object = f["owner_id"], f["id"]
    return Response(data, 200, "application/octet-stream",
                    [("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(f['filename'])}"),
                     ("Content-Security-Policy", "sandbox; default-src 'none'"), ("Cache-Control", "private, no-store")])

