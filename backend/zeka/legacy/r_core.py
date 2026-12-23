"""Core routes: auth, profile, notifications, search, guide, files."""
from __future__ import annotations

import os
import base64
import json
import urllib.parse
from datetime import date, timedelta

from . import engine, pdftext, store
from .common import (ACTORS, BASE_URL, R, ROLE_HOME, STAFF, ctx, make_key, may_read_request, pub_user, serves, session_cookie,
                     start_session, waiting)
from ..core import clock, config, tenant
from ..core.i18n import norm_lang, tr
from ..core.security import CFG, LIMITS, access_code_ok, safe_next
from .store import J, audit, begin, holder, iso, now, row, rows, setting
from ..core.web import HTTPError, Response, json_resp, redirect
from ..modules.classwork import service as classwork
from ..modules.comms import service as comms
from ..modules.identity import privacy, sso
from ..modules.messaging import service as messaging
from ..modules.planner import service as planner


def _login(req, role, code, user=None):
    """Password-less demo login. With ZEKA_ACCESS_CODE set, a new visitor must present the shared code;
    a visitor who already holds a valid session may switch roles (the demo's role menu) without it."""
    c = req.db
    if not LIMITS["login"].hit(req.ip):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    if not req.user:
        if LIMITS["login_fail"].blocked(req.ip):
            raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
        if not access_code_ok(code):
            LIMITS["login_fail"].hit(req.ip)
            audit(c, None, "login_denied", "session", f"yanlış giriş kodu · {req.ip}")
            raise HTTPError(403, "Giriş kodu yanlışdır")
    logins = setting(c, "demo_logins")
    if not isinstance(role, str) or role not in logins:
        raise HTTPError(400, "Naməlum rol")
    u = row(c, "SELECT * FROM users WHERE username=?", (logins[role],))
    if user and role in ("student", "teacher"):     # demo storylines: one of the synthetic students (Zəka Radar), another
        u = row(c, "SELECT * FROM users WHERE username=? AND role=?", (str(user)[:40], role))      # demo teacher (Task 53)
        if not u:
            raise HTTPError(404, "Tələbə tapılmadı" if role == "student" else "Müəllim tapılmadı")
    sid, headers = start_session(req, u, f"demo rol: {role}")    # a role switch ends the previous session
    return u, sid, headers


def unread(c, uid):
    return row(c, "SELECT COUNT(*) n FROM notifications WHERE user_id=? AND read_at IS NULL", (uid,))["n"]


@R("GET", "/api/bootstrap", auth=False)
def bootstrap(req):
    c, u = req.db, req.user
    ct = store._load("contacts.json")
    grading = tenant.load(c)["grading"]
    info = {**ctx(c), "engine": engine.engine_info(), "news_kinds": setting(c, "news_kinds", {}), "version": "0.3", "mode": config.MODE, "tz": clock.TZ_NAME,
            "access_required": bool(CFG.access_code), "sso": sso.public(c),
            "grading": {k: grading[k] for k in ("pass_mark", "scale")},
            "services": [x["code"] for x in rows(c, "SELECT code FROM request_types WHERE enabled=1")],
            "langs": ["az", "en", "ru"], "vendor": "Safarov Industries",
            "contact": {k: ct[k] for k in ("phone", "phone_href", "email", "website", "address")}}
    return {"user": pub_user(u), "app": info, "home": ROLE_HOME.get(u["role"]) if u else None, "unread": unread(c, u["id"]) if u else 0}


@R("GET", "/healthz", auth=False)
def healthz(req):
    """Liveness for the proxy and the supervisor: the database answers; which worker answered; the university clock."""
    req.db.execute("SELECT 1")
    return {"ok": True, "worker": os.getpid(), "server_time": clock.now().isoformat(timespec="seconds"), "tz": clock.TZ_NAME}


@R("GET", "/.well-known/security.txt", auth=False)
def security_txt(req):
    """RFC 9116 (Task 41): where to report a vulnerability. The contact is the operator's ZEKA_SECURITY_CONTACT (a mailto:
    or https: address) and Expires the date the operator reviews it by, ZEKA_SECURITY_EXPIRES (YYYY-MM-DD, at most a year
    ahead). Without both, or once that date has passed, there is no file rather than an address nobody reads (SA-F11)."""
    contact = os.environ.get("ZEKA_SECURITY_CONTACT", "").strip()
    if not contact.startswith(("mailto:", "https://")) or any(ch in contact for ch in "\r\n "):
        raise HTTPError(404, "Tapılmadı")
    try:
        until = date.fromisoformat(os.environ.get("ZEKA_SECURITY_EXPIRES", "").strip())
    except ValueError:
        raise HTTPError(404, "Tapılmadı") from None
    today = clock.now().date()
    if not today < until <= today + timedelta(days=365):
        raise HTTPError(404, "Tapılmadı")
    expires = f"{until.isoformat()}T00:00:00Z"
    lines = [f"Contact: {contact}", f"Expires: {expires}", "Preferred-Languages: az, en, ru"]
    if BASE_URL["value"].startswith("https://"):
        lines.append(f"Canonical: {BASE_URL['value']}/.well-known/security.txt")
    return Response(("\n".join(lines) + "\n").encode(), 200, "text/plain; charset=utf-8")


@R("POST", "/api/auth/demo", auth=False, demo=True)
def demo_login(req):
    b = req.json()
    u, sid, headers = _login(req, b.get("role"), b.get("code"), b.get("user"))
    return json_resp({"user": pub_user(u), "home": ROLE_HOME[u["role"]]}, headers=headers)   # the id is only in the cookie


@R("GET", "/demo/login", auth=False, demo=True)
def demo_login_get(req):
    u, _, headers = _login(req, req.query.get("role", "student"), req.query.get("code"), req.query.get("user"))
    return redirect(safe_next(req.query.get("next") or "/#" + ROLE_HOME[u["role"]]), headers)


@R("POST", "/api/auth/logout")
def logout(req):
    comms.drop_session(req.db, req.user["session_id"])          # Task 50 (SA-30): this session's push subscriptions end with it
    req.db.execute("DELETE FROM sessions WHERE id=?", (req.user["session_id"],))
    return json_resp({"ok": True}, headers=[session_cookie(expire=True)])


@R("POST", "/api/consent")
def consent(req):
    """A consent per purpose and text version (Task 40): the external AI is used only with a consent to its current text."""
    status, out = privacy.record(req.db, req.user, req.json(), req.lang)
    if status != "ok":
        raise HTTPError(409 if status == "stale" else 400, out)
    return out


# ---------------------------------------------------------------- profile
@R("GET", "/api/me")
def me(req):
    c, u = req.db, req.user
    h = holder(c, u["id"])
    out = pub_user(u)
    out.update({k: h.get(k) for k in ("patronymic", "student_no", "admission_year", "funding", "form", "dept", "group", "year")})
    out["university"] = setting(c, "university")
    out["faculty"], out["specialty"] = h["faculty"], h["specialty"]
    return out


@R("PUT", "/api/me/prefs")
def me_prefs(req):
    c, u = req.db, req.user
    b = req.json()
    begin(c)
    prefs = J(row(c, "SELECT prefs FROM users WHERE id=?", (u["id"],))["prefs"], {}) or {}
    if isinstance(b.get("tours"), list):
        prefs["tours"] = sorted({str(x)[:60] for x in b["tours"]})[:120]
    if b.get("theme") in ("light", "dark"):
        prefs["theme"] = b["theme"]
    if norm_lang(b.get("lang")):
        prefs["lang"] = norm_lang(b.get("lang"))
    if isinstance(b.get("sidebar"), str) and b["sidebar"] in ("open", "collapsed"):
        prefs["sidebar"] = b["sidebar"]
    c.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs, ensure_ascii=False), u["id"]))
    return {"prefs": prefs}


# ---------------------------------------------------------------- notifications
@R("GET", "/api/badges")
def badges(req):
    c, u = req.db, req.user
    out = {"notifications": unread(c, u["id"])}
    aud = ("all", "students") if u["role"] == "student" else ("all", "teachers") if u["role"] == "teacher" else ("all", "students", "teachers")
    out["news"] = row(c, f"SELECT COUNT(*) n FROM news n WHERE status='published' AND audience IN ({','.join('?' * len(aud))}) "
                         "AND NOT EXISTS (SELECT 1 FROM news_reads r WHERE r.news_id=n.id AND r.user_id=?)", (*aud, u["id"]))["n"]
    if u["role"] == "student":
        out["requests"] = row(c, "SELECT COUNT(*) n FROM requests WHERE student_id=? AND status IN ('submitted','in_progress','returned')", (u["id"],))["n"]
        out["absences"] = row(c, "SELECT COUNT(*) n FROM attendance WHERE user_id=? AND status='absent'", (u["id"],))["n"]
        out["plan"] = row(c, "SELECT COUNT(*) n FROM interventions WHERE student_id=? AND status='open'", (u["id"],))["n"]
        out["work"] = classwork.to_do(c, u["id"])               # Task 50: "My work" still to hand in
        out["week"] = planner.badge(c, u["id"])                 # Task 54 (B-01): unmuted warnings of «Mənim həftəm»
    elif u["role"] == "teacher":
        out["questions"] = row(c, "SELECT COUNT(*) n FROM teacher_questions tq JOIN courses co ON co.id=tq.course_id WHERE co.teacher_id=? AND tq.status='open'", (u["id"],))["n"]
    elif u["role"] in ACTORS:
        out["office"] = waiting(c, u)                           # the leadership and the administrator act on no step (STAFF-9)
    from .r_radar import badge_count
    rb = badge_count(c, u)
    if rb is not None:
        out["radar"] = rb
    if u["role"] in messaging.INBOX:
        out["messages"] = messaging.unread(c, u)                # Task 52: unread direct messages and class conversations
    if u["role"] == "academic_office":
        out["reports"] = messaging.report_badge(c, u)           # Task 52 (MSG-13): the message reports it reviews
    if u["role"] in ("office", "admin"):
        out["support"] = row(c, "SELECT COUNT(*) n FROM support_tickets WHERE status='open'")["n"]
    else:
        out["support"] = row(c, "SELECT COUNT(*) n FROM support_tickets WHERE user_id=? AND status='waiting'", (u["id"],))["n"]
    return out


@R("GET", "/api/notifications")
def notifications(req):
    c, u = req.db, req.user
    items = rows(c, "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 40", (u["id"],))
    return {"items": items, "unread": unread(c, u["id"])}


@R("POST", "/api/notifications/read")
def notifications_read(req):
    c, u = req.db, req.user
    b = req.json()
    if b.get("all"):
        c.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (iso(now()), u["id"]))
    else:
        ids = b.ids("ids", 100)
        if ids:
            # bandit B608: placeholders only
            c.execute(f"UPDATE notifications SET read_at=? WHERE user_id=? AND id IN ({','.join('?' * len(ids))})", (iso(now()), u["id"], *ids))  # nosec B608
    return {"unread": unread(c, u["id"])}


# ---------------------------------------------------------------- guide
def guide_items(c, role):
    data = store._load("guide.json")
    return [a for a in data["articles"] if role in a["roles"]]


@R("GET", "/api/guide")
def guide(req):
    data = store._load("guide.json")
    return {"articles": guide_items(req.db, req.user["role"]), "faq": [f for f in data["faq"] if req.user["role"] in f["roles"]],
            "shortcuts": data["shortcuts"]}


@R("GET", "/api/guide/sign-in", auth=False)
def guide_sign_in(req):
    """The article about a student's first sign-in, for the sign-in page: the rest of the guide opens after it."""
    return next(a for a in store._load("guide.json")["articles"] if a["id"] == "student-sign-in")


# ---------------------------------------------------------------- search
def _hay(*parts):
    """Searchable text in all UI languages (content is stored in Azerbaijani)."""
    out = []
    for p in parts:
        if isinstance(p, dict):
            out.extend(str(v) for v in p.values())
        elif p:
            out.extend([str(p), str(tr(p, "en")), str(tr(p, "ru"))])
    return " ".join(out)


def _hit(text, words):
    t = engine.fold(text)
    return all(w in t for w in words)


@R("GET", "/api/search")
def search(req):
    c, u = req.db, req.user
    q = (req.query.get("q") or "").strip()
    words = [w for w in engine.fold(q).split() if len(w) >= 2]
    if not words:
        return {"results": []}
    out = []
    role = u["role"]
    if role in ("student",) + STAFF:
        for t in rows(c, "SELECT code, name, icon, description FROM request_types WHERE enabled=1 ORDER BY seq"):   # offered (Task 46)
            if _hit(_hay(t["name"], t["description"]), words):
                link = f"/student/services?new={t['code']}" if role == "student" else f"/office?type={t['code']}"
                out.append({"group": "E-xidmətlər", "title": t["name"], "sub": t["description"], "link": link, "icon": t["icon"]})
    for n in rows(c, "SELECT id, title, summary, kind FROM news WHERE status='published' AND (audience='all' OR audience=?) ORDER BY published_at DESC",
                  ("teachers" if role == "teacher" else "students",)):
        if _hit(_hay(n["title"], n["summary"]), words):
            out.append({"group": "Xəbərlər", "title": n["title"], "sub": n["summary"], "link": f"/news/{n['id']}", "icon": "news"})
    for a in store._load("achievements.json")["items"]:
        if _hit(_hay(a["title"], a["summary"], a["highlight"]), words):
            out.append({"group": "AzTU-nun nailiyyətləri", "title": a["title"], "sub": a["highlight"], "link": f"/achievements?id={a['id']}", "icon": a["icon"]})
    if role == "student":
        cs = rows(c, "SELECT co.* FROM courses co JOIN enrollments e ON e.course_id=co.id WHERE e.user_id=?", (u["id"],))
    elif role == "teacher":
        cs = rows(c, "SELECT * FROM courses WHERE teacher_id=?", (u["id"],))
    else:
        cs = rows(c, "SELECT * FROM courses")
    cids = {co["id"] for co in cs}
    for co in cs:
        if _hit(_hay(co["name"]) + " " + co["code"], words):
            out.append({"group": "Fənlər", "title": co["name"], "sub": co["code"], "icon": "book",
                        "link": f"/student/course/{co['id']}" if role == "student" else f"/teacher/course/{co['id']}"})
    if role in ("student", "teacher"):
        for h in engine.INDEX["chunks"].search(q, k=4, where=lambda m: m["course_id"] in cids):
            if h["score"] >= 1.5:
                link = f"/student/tutor/{h['course_id']}?q={urllib.parse.quote(h['heading'] + ' mövzusunu izah et')}&mode=explain" if role == "student" \
                    else f"/teacher/course/{h['course_id']}"
                # A section heading is course content: the same text in every language, never matched against the UI catalog
                heading = {lg: h["heading"] for lg in ("az", "en", "ru")}
                out.append({"group": "Fənn materialları", "title": heading, "sub": h["material"], "link": link, "icon": "file"})
    if role == "teacher":
        for m in rows(c, "SELECT m.id, m.title, t.title track FROM academy_modules m JOIN academy_tracks t ON t.key=m.track_key"):
            if _hit(_hay(m["title"], m["track"]), words):
                out.append({"group": "AI Akademiya", "title": m["title"], "sub": m["track"], "link": f"/teacher/academy/module/{m['id']}", "icon": "cap"})
        for t in rows(c, "SELECT key, name, summary FROM tools"):
            if _hit(_hay(t["summary"]) + " " + t["name"], words):
                out.append({"group": "Texnoloji həllər", "title": t["name"], "sub": t["summary"], "link": f"/teacher/tools?tool={t['key']}", "icon": "cpu"})
    for a in guide_items(c, role):
        if _hit(_hay(a["title"], a["summary"], " ".join(a.get("tags", []))), words):
            out.append({"group": "Bələdçi", "title": a["title"], "sub": a["summary"], "link": f"/guide/{a['id']}", "icon": "help"})
    return {"results": out[:24]}


# ---------------------------------------------------------------- files
@R("POST", "/api/files")
def upload_file(req):
    if not LIMITS["upload"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    b = req.json()
    try:
        data = base64.b64decode(b.text("content_b64"), validate=False)
    except ValueError:
        raise HTTPError(400, "Fayl oxunmadı") from None
    try:
        f = store.save_file(req.db, req.user["id"], b.text("filename", 160) or "fayl", data, b.text("accept") or "doc")
    except ValueError as ex:
        raise HTTPError(400, str(ex)) from None
    return {k: f[k] for k in ("id", "filename", "mime", "size")}


def file_access(req, fid):
    c, u = req.db, req.user
    f = row(c, "SELECT * FROM files WHERE id=?", (fid,))
    if not f or f["purpose"]:            # Task 50 (SA-01): a classwork file is served only by /api/classwork/files, to its readers
        raise HTTPError(404, "Fayl tapılmadı")
    r = row(c, "SELECT * FROM requests WHERE id=?", (f["request_id"],)) if f["request_id"] and u["role"] in ACTORS and u["role"] not in STAFF else None
    if r and may_read_request(c, u, r):            # a request's attachment, to the role a step of it is assigned to (Task 46)
        req.read_owner, req.read_object = f["owner_id"], f["id"]
        return f
    # the administrator opens a support ticket's screenshot, never a request's attachment (a medical certificate: DPIA D-07)
    if f["owner_id"] != u["id"] and u["role"] != "office" and (u["role"] != "admin" or f["request_id"]):
        raise HTTPError(403, "Bu fayla baxmaq icazəniz yoxdur")
    if f["owner_id"] != u["id"] and not serves(c, u, f["owner_id"]):     # another faculty's student: not even its existence
        raise HTTPError(404, "Fayl tapılmadı")
    req.read_owner, req.read_object = f["owner_id"], f["id"]          # audited when it is someone else's (Task 13)
    return f


@R("POST", "/api/files/{id:int}/link")
def file_link(req):
    if not LIMITS["link"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    f = file_access(req, req.params["id"])
    return {"url": f"/api/files/{f['id']}?k={make_key(req.db, 'file', f['id'], req.user['id'])}"}


@R("GET", "/api/files/{id:int}", audit_read="file")
def file_get(req):
    f = file_access(req, req.params["id"])
    data = (store.UPLOADS / f["path"]).read_bytes()
    fname = urllib.parse.quote(f["filename"])
    disp = "attachment" if req.query.get("download") == "1" else "inline"
    return Response(data, 200, f["mime"], [("Content-Disposition", f"{disp}; filename*=UTF-8''{fname}"),
                                           ("Cache-Control", "private, no-store")])


@R("GET", "/api/files/{id:int}/preview", slow=True, audit_read="file")   # a PDF can take its 15 s extraction limit
def file_preview(req):
    """Text preview rendered inside the app (works where the browser has no PDF viewer)."""
    f = file_access(req, req.params["id"])
    if not LIMITS["preview"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    data = (store.UPLOADS / f["path"]).read_bytes()
    out = {"id": f["id"], "filename": f["filename"], "mime": f["mime"], "size": f["size"], "created_at": f["created_at"], "pages": []}
    if f["mime"] == "application/pdf":
        out["kind"] = "pdf"
        # Uploaded PDFs are untrusted: parsed in a separate, time- and memory-limited process; failures fall back to "download".
        out["pages"] = [p for p in pdftext.extract_pages_isolated(data) if p.strip()]
    elif f["mime"].startswith("image/"):
        out["kind"] = "image"
    elif f["filename"].lower().endswith(".docx"):
        out["kind"] = "docx"
        try:
            out["pages"] = [engine.extract_text(f["filename"], data)]
        except Exception:
            out["pages"] = []
    else:
        out["kind"] = "other"
    return out
