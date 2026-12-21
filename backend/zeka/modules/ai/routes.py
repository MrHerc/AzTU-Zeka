"""HTTP routes of the AI module (Task 51, T-04): the administrator's AI settings and this month's use (SA-T06)."""
from __future__ import annotations

from ...core.web import HTTPError
from ...legacy.common import R
from . import service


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
