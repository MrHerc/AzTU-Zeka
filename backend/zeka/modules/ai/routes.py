"""HTTP routes of the AI module (Task 51, T-04): the administrator's AI settings and this month's use (SA-T06)."""
from __future__ import annotations

from ...core.web import HTTPError
from ...legacy.common import R, course_access
from . import service

READERS = ("office", "dept_head", "academic_office")      # within their scope (syllabus.service.covers)


@R("GET", "/api/admin/ai", roles=("admin",))
def admin_ai(req):
    """The provider as the operator set it (its host only, never the key or the address), the settings, whether a
    model is in use now and why not, and this month's use per provider and course (no person)."""
    return service.admin_view(req.db)


@R("PUT", "/api/admin/ai", roles=("admin",), stepup=True)
def admin_ai_save(req):
    status, out = service.admin_update(req.db, req.user, req.json())
    if status != "ok":
        raise HTTPError(400, out)
    return out


@R("GET", "/api/courses/{id:int}/tutor/insights")
def tutor_insights(req):
    """The course's anonymous tutor insights (T-30, SA-30): its teachers, and a department head, dean's office or academic
    office whose scope covers it. Anyone else, another course and a missing one answer the same 404, byte for byte."""
    c, u, cid = req.db, req.user, req.params["id"]
    weeks = req.qint("weeks", 8, 1, service.WEEKS_MAX)
    co = None
    if u["role"] == "teacher":
        try:
            co = course_access(req, cid)
        except HTTPError as ex:
            if ex.status != 403:
                raise
    elif u["role"] in READERS:
        from ..syllabus import service as syllabus        # here: syllabus loads after this module
        co = service.course(c, cid) if syllabus.covers(c, u, cid) else None
    if not co:
        raise HTTPError(404, "Fənn tapılmadı")
    return service.insights(c, u, co, weeks)
