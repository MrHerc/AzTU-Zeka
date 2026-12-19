"""HTTP routes of classwork (Task 22; Task 50, classroom). The URLs of Task 22 are kept. Only students and teachers reach
them: the offices, the leadership and the administrator are refused by role before any object is read (SA-04), and every
object outside the caller's reach is the same 404 (SA-03)."""
from __future__ import annotations

import math
import urllib.parse

from ...core.security import LIMITS
from ...core.i18n import E
from ...core.web import HTTPError, Response, Upload
from ...legacy import store
from ...legacy.common import R
from . import filecheck, service

STUDENT, TEACHERS = ("student",), service.TEACHERS
BOTH = STUDENT + TEACHERS
GONE, GONE_WORK, GONE_FILE = "Tapşırıq tapılmadı", "Göndəriş tapılmadı", "Fayl tapılmadı"


def _answer(status, value, missing=GONE):
    if status == "missing":
        raise HTTPError(404, missing)
    if status in ("invalid", "late"):
        raise HTTPError(400 if status == "invalid" else 409, value)
    if status == "forbidden":
        raise HTTPError(403, value)
    return value


def _found(value, missing=GONE):
    if value is None:
        raise HTTPError(404, missing)
    return value


@R("GET", "/api/courses/{id:int}/assignments", roles=BOTH)
def assignments(req):
    return _found(service.list_for(req.db, req.user, req.params["id"]), "Fənn tapılmadı")


@R("POST", "/api/courses/{id:int}/assignments", roles=TEACHERS)
def create(req):
    return _answer(*service.create(req.db, req.user, req.params["id"], req.json()), missing="Fənn tapılmadı")


@R("GET", "/api/assignments/{id:int}", roles=BOTH)
def assignment(req):
    return _found(service.view(req.db, req.user, req.params["id"]))


@R("POST", "/api/assignments/{id:int}/submit", roles=STUDENT)
def submit(req):
    return _answer(*service.submit(req.db, req.user, req.params["id"], req.json()))


@R("GET", "/api/assignments/{id:int}/submissions", roles=TEACHERS)
def submissions(req):
    return _found(service.submissions(req.db, req.user, req.params["id"]))


@R("GET", "/api/submissions/{id:int}", roles=BOTH, audit_read="submission")
def submission(req):
    s = _found(service.submission(req.db, req.user, req.params["id"]), GONE_WORK)
    req.read_owner, req.read_object = s.get("student_id", req.user["id"]), s["id"]
    return s


@R("POST", "/api/submissions/{id:int}/grade", roles=TEACHERS)
def grade(req):
    return _answer(*service.grade(req.db, req.user, req.params["id"], req.json()), missing=GONE_WORK)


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
    """Before a byte of the body is read (SA-10, SA-12): the name's type, the count and size limits, free disk space."""
    name = store.clean_name(req.query.get("name") or "")
    kind, problem = filecheck.name_problem(name)
    if problem:
        raise HTTPError(400, problem)
    if not req.length:
        raise HTTPError(400, "Fayl boşdur")
    uid = req.user["id"]
    if not LIMITS["upload"].hit(f"u{uid}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    if not LIMITS["cw_upload_mb"].hit(f"u{uid}", cost=math.ceil(req.length / 2 ** 20)):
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


@R("POST", "/api/classwork/files", roles=STUDENT, upload=Upload(filecheck.MAX_FILE, service.upload_tmp, _admit, _inspect))
def upload(req):
    """The raw body of one file (application/octet-stream, ?name=), checked; a student's work file until handed in."""
    return service.keep_upload(req.db, req.user, req.upload)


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

