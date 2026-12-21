"""HTTP routes of the notification channels: e-mail and push per kind and the quiet hours (Task 36, slice 2; Task 50),
this browser's push subscription (CW-02), the administrator's push switch, and the service worker served from the root
so that its scope is the whole portal (CW-06)."""
from __future__ import annotations

from ...core.web import HTTPError, Response
from ...legacy import store
from ...legacy.common import R
from . import service

MAX_SUBSCRIPTION = 4096                      # a PushSubscription's JSON is well under 1 KB (SA-31)
STATUS = {"invalid": 400, "forbidden": 403, "limited": 429, "off": 503}


@R("GET", "/api/me/notifications")
def my_prefs(req):
    return service.prefs(req.db, req.user)


@R("PUT", "/api/me/notifications")
def set_my_prefs(req):
    status, value = service.set_prefs(req.db, req.user, req.json())
    if status != "ok":
        raise HTTPError(400, value)
    return value


@R("GET", "/api/me/push")
def my_push(req):
    return service.status(req.db, req.user)


@R("GET", "/api/push/key")
def push_key(req):
    key = service.public_key(req.db)
    if not key:
        raise HTTPError(503, "Push bildirişləri hazırda işləmir")
    return {"key": key}


@R("POST", "/api/push/subscribe")
def subscribe(req):
    if req.length > MAX_SUBSCRIPTION:
        raise HTTPError(413, "Sorğu çox böyükdür")
    status, value = service.subscribe(req.db, req.user, req.json(), req.headers.get("User-Agent") or "")
    if status != "ok":
        raise HTTPError(STATUS[status], value)
    return value


@R("DELETE", "/api/push/subscriptions/{id:int}")
def unsubscribe(req):
    if not service.unsubscribe(req.db, req.user, req.params["id"]):
        raise HTTPError(404, "Tapılmadı")
    return {"ok": True}


@R("GET", "/api/admin/push", roles=("admin",))
def admin_push(req):
    return service.admin_status(req.db)


@R("PUT", "/api/admin/push", roles=("admin",))
def set_admin_push(req):
    on = req.json().get("enabled")
    if not isinstance(on, bool):
        raise HTTPError(400, "Bildiriş ayarları düzgün deyil")
    return service.set_enabled(req.db, req.user, on)


@R("GET", "/sw.js", auth=False)
def service_worker(req):
    """The one script served outside /static/ (SA-15): a fixed file, never built from the request, revalidated on every
    load so that a fix reaches every browser (SA-34)."""
    return Response((store.ROOT / "frontend" / "sw.js").read_bytes(), 200, "text/javascript; charset=utf-8",
                    [("Cache-Control", "no-cache")])
