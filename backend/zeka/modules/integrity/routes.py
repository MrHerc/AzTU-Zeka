"""HTTP routes of the integrity screen (Task 49, I-23; SA-18, SA-27): the alerts and their acknowledgement, the nightly
check's runs, the ledger's roots, and the grade ledger read in each caller's scope.

The ledger: the university-wide academic office, leadership and the administrator read all of it (with the session,
the request and the client address from the audit log); a faculty's academic office or dean's office, a department head
and a teacher read one course they cover (a seminar's teacher only the students of their own units, S1); a student
reads the events of their own published values, never a draft, never a session or an address. A course or a student out
of the caller's scope answers as one that does not exist."""
from __future__ import annotations

from datetime import date, timedelta

from ...core.i18n import S_
from ...core.web import HTTPError
from ...legacy.common import R
from ..directory import domain as directory_rules
from ..directory import service as directory
from ..journal import service as journal
from . import domain, repo, service

READ = "integrity.read"
WIDE = ("leader", "admin")
NOT_FOUND = "Tapılmadı"
NOT_WIDE = S_("Bu bölmə universitet əhatəli tədris hissəsi, rəhbərlik və administrator üçündür")


def _page(req) -> int:
    raw = req.query.get("page") or "1"
    if not raw.isdigit() or not 1 <= int(raw) <= 100000:
        raise HTTPError(400, "Səhifə nömrəsi düzgün deyil")
    return int(raw)


def _person(req, name: str, among: set[int] | None = None) -> int | None:
    """The person a filter names (a name, a user name, a student number or an id), of those the caller reads."""
    raw = (req.query.get(name) or "").strip()
    try:
        return directory.find_person(req.db, raw, among) if raw else None
    except ValueError as ex:
        raise HTTPError(400, ex.args[0]) from None


def _only_wide(req) -> None:
    """The alerts, the runs and the roots are the whole university's: a faculty's academic office is not told of them and
    neither reads nor acknowledges them (SA-18, SA-27); it reads its faculty's courses in the ledger."""
    if not _wide(req.db, req.user):
        raise HTTPError(403, NOT_WIDE)


@R("GET", "/api/integrity/alerts", perm=READ)
def alerts(req):
    _only_wide(req)
    state = req.query.get("state") or "open"
    severity, rule = req.query.get("severity") or None, req.query.get("rule") or None
    if state not in repo.STATES or (severity and severity not in domain.SEVERITIES) or (rule and rule not in domain.RULES):
        raise HTTPError(400, "Filtr düzgün deyil")
    return service.alerts(req.db, state, _page(req), severity, rule)


@R("POST", "/api/integrity/alerts/{id:int}/ack", perm="integrity.ack", stepup=True)
def acknowledge(req):
    _only_wide(req)
    status, value = service.acknowledge(req.db, req.user, req.params["id"], req.json().text("note", 1000))
    if status == "missing":
        raise HTTPError(404, "Xəbərdarlıq tapılmadı")
    if status == "self":
        raise HTTPError(403, "Öz əməlinizin xəbərdarlığını siz qəbul edə bilməzsiniz: onu başqa əməkdaş qəbul edir")
    if status == "invalid":
        raise HTTPError(400, value)
    if status == "done":
        raise HTTPError(409, "Bu xəbərdarlıq artıq qəbul edilib")
    return value


@R("GET", "/api/integrity/runs", perm=READ)
def runs(req):
    _only_wide(req)
    return {"items": service.runs(req.db)}


@R("GET", "/api/integrity/runs/{id:int}", perm=READ)
def run(req):
    _only_wide(req)
    x = service.run(req.db, req.params["id"])
    if not x:
        raise HTTPError(404, "Yoxlama tapılmadı")
    return x


@R("GET", "/api/integrity/roots", perm=READ)
def roots(req):
    _only_wide(req)
    return {"items": service.roots(req.db)}


def _wide(c, user) -> bool:
    """Reads the whole ledger: leadership, the administrator, the university-wide academic office."""
    return user["role"] in WIDE or (user["role"] == "academic_office" and repo.academic_faculties(c, user["id"]) is None)


def _course_scope(c, user, course_id: int) -> set[int] | None:
    """The students of the course this caller reads (None: all of them); 404 when the course is out of its scope."""
    role = user["role"]
    if role == "academic_office":
        ok = repo.course_faculty(c, course_id) in (repo.academic_faculties(c, user["id"]) or set())
    elif role == "office":                        # SA-18 (SEC-INT-6): its own faculties' students, whoever's course it is
        mine = journal.office_students(c, user["id"], course_id)
        if not mine:
            raise HTTPError(404, "Fənn tapılmadı")
        return mine
    elif role in ("teacher", "dept_head"):
        ok = journal.can_read_course(c, user, course_id)
    else:
        ok = False
    if not ok:
        raise HTTPError(404, "Fənn tapılmadı")
    scope = journal.scope_students(c, user, course_id)
    if scope is not None and not scope:
        raise HTTPError(404, "Fənn tapılmadı")
    return scope


def _reach(c, user, courses: list[int] | None) -> dict[int, set[int] | None]:
    """The code's offerings this caller reads, each with its own students (``_course_scope``); 404 when none is."""
    if courses is None:
        raise HTTPError(400, "Fənni seçin")
    out = {}
    for cid in courses:
        try:
            out[cid] = _course_scope(c, user, cid)
        except HTTPError:
            continue
    if not out:
        raise HTTPError(404, "Fənn tapılmadı")
    return out


@R("GET", "/api/integrity/ledger", audit_read="ledger")
def ledger(req):
    c, u, q = req.db, req.user, req.query
    where: dict = {"kind": q.get("kind") or None}
    if where["kind"] and where["kind"] not in domain.LEDGER_KINDS:
        raise HTTPError(400, "Filtr düzgün deyil")
    for name, key in (("from", "since"), ("to", "until")):
        if q.get(name):
            if directory_rules.date_problem(name, q[name]):
                raise HTTPError(400, directory_rules.date_problem(name, q[name]))
            where[key] = q[name] if key == "since" else (date.fromisoformat(q[name]) + timedelta(days=1)).isoformat()   # the whole day
    context = _wide(c, u)
    courses = directory.find_courses(c, q["course"]) if q.get("course") else None
    if courses == [] and u["role"] != "student":          # a student's own page is empty for any other code (SA-18)
        raise HTTPError(404, "Fənn tapılmadı")
    if u["role"] == "student":
        if q.get("student") not in (None, "", str(u["id"])) or q.get("actor"):
            raise HTTPError(404, NOT_FOUND)
        where.update(user_id=u["id"], own=True, courses=courses)
    elif context:
        where.update(courses=courses, user_id=_person(req, "student"), actor_id=_person(req, "actor"))
    else:
        reach = _reach(c, u, courses)
        whole = [cid for cid, scope in reach.items() if scope is None]
        students = set().union(*(scope or () for scope in reach.values()), *(journal.course_students(c, cid) for cid in whole),
                               repo.ledger_people(c, reach, "user_id"))
        where.update(reach=reach, user_id=_person(req, "student", students), actor_id=_person(req, "actor", repo.ledger_people(c, reach, "actor_id")))
        if not whole and where["user_id"] is not None and where["user_id"] not in students:
            raise HTTPError(404, NOT_FOUND)
    if where["user_id"] and where["user_id"] != u["id"]:
        req.read_owner, req.read_object = where["user_id"], f"ledger:{next(iter(where.get('reach') or courses or '*'))}"
    return service.ledger(c, where, _page(req), context)
