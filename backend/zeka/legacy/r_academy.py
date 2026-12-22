"""Teacher academy, tech-solutions catalog and the syllabus assistant."""
from __future__ import annotations

import html
import json
import re

from . import docs, refs, store
from .syllabus_gen import NOT_TOPICS, build_syllabus  # noqa: F401  (the assistant's draft is syllabus content, not UI text)
from ..modules.syllabus.domain import VERBS  # noqa: F401  (the outcomes' verbs: the syllabus module's list)
from .common import R, course_access, ctx, make_key
from ..core import tenant
from ..core.i18n import S_, T3
from .store import J, audit, begin, iso, notify, now, row, rows, setting
from ..core.web import HTTPError, html_resp, to_int
from .qr import qr_svg

VOCAB = [S_("Sertifikat")]  # stored document titles look like "Sertifikat: <track>" and are translated part by part on display

e = html.escape


def _cert(c, uid, track):
    return row(c, "SELECT id, reg_no, verify_code, issued_at FROM documents WHERE kind='certificate' AND holder_id=? AND status='valid' AND data LIKE ?",
               (uid, f'%"track": "{track}"%'))


def recommended(prefs, tracks_progress):
    sa = (prefs or {}).get("self_assessment") or {}
    if not sa:
        return []
    cand = [k for k, _ in sorted(sa.items(), key=lambda kv: kv[1]) if tracks_progress.get(k, 0) < 100]
    return cand[:3]


@R("GET", "/api/academy", roles=("teacher",))
def academy(req):
    c, u = req.db, req.user
    prog = {r["module_id"]: r for r in rows(c, "SELECT * FROM academy_progress WHERE user_id=?", (u["id"],))}
    tracks, pct, hours, certs = [], {}, 0.0, []
    for t in rows(c, "SELECT * FROM academy_tracks ORDER BY seq"):
        mods = rows(c, "SELECT id, seq, title, minutes FROM academy_modules WHERE track_key=? ORDER BY seq", (t["key"],))
        done = 0
        for m in mods:
            p = prog.get(m["id"])
            m["status"], m["score"] = (p["status"], p["score"]) if p else ("todo", None)
            if p and p["status"] == "completed":
                done += 1
                hours += m["minutes"] / 60
        cert = _cert(c, u["id"], t["key"])
        if cert:
            certs.append({**cert, "track": t["title"]})
        pct[t["key"]] = round(100 * done / len(mods)) if mods else 0
        tracks.append({**t, "outcomes": J(t["outcomes"], []), "modules": mods, "done": done, "total": len(mods), "percent": pct[t["key"]],
                       "minutes": sum(m["minutes"] for m in mods), "certificate": cert,
                       "next": next((m["id"] for m in mods if m["status"] != "completed"), None)})
    prefs = J(u.get("prefs"), {}) or {}
    return {"tracks": tracks, "hours": round(hours, 1), "certificates": certs, "self_assessment": setting(c, "self_assessment", []),
            "assessment": prefs.get("self_assessment") or {}, "recommended": recommended(prefs, pct)}


@R("PUT", "/api/academy/assessment", roles=("teacher",))
def assessment(req):
    c, u = req.db, req.user
    keys = {t["key"] for t in rows(c, "SELECT key FROM academy_tracks")}
    vals = {k: to_int(v, "values", lo=1, hi=5) for k, v in req.json().obj("values").items() if k in keys and v not in (None, "")}
    begin(c)                                        # the theme or the notices may be saved at the same moment
    prefs = J(row(c, "SELECT prefs FROM users WHERE id=?", (u["id"],))["prefs"], {}) or {}
    prefs["self_assessment"] = vals
    c.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs, ensure_ascii=False), u["id"]))
    req.user["prefs"] = json.dumps(prefs)
    return academy(req)


@R("GET", "/api/academy/module/{id:int}", roles=("teacher",))
def module(req):
    c, u = req.db, req.user
    m = row(c, "SELECT * FROM academy_modules WHERE id=?", (req.params["id"],))
    if not m:
        raise HTTPError(404, "Modul tapılmadı")
    for k in ("paragraphs", "key_points", "phrases"):
        m[k] = J(m[k], [])
    m["quiz"] = [{"q": x["q"], "o": x["o"]} for x in J(m["quiz"], [])]
    m["progress"] = row(c, "SELECT * FROM academy_progress WHERE user_id=? AND module_id=?", (u["id"], m["id"]))
    m["track"] = row(c, "SELECT key, title, color, icon FROM academy_tracks WHERE key=?", (m["track_key"],))
    sib = rows(c, "SELECT id, seq, title FROM academy_modules WHERE track_key=? ORDER BY seq", (m["track_key"],))
    i = next(k for k, s in enumerate(sib) if s["id"] == m["id"])
    m["prev"] = sib[i - 1]["id"] if i > 0 else None
    m["next"] = sib[i + 1]["id"] if i + 1 < len(sib) else None
    m["count"] = len(sib)
    m["references"], m["references_checked"] = refs.for_module(m["track_key"], m["seq"]), refs.checked()
    return m


@R("POST", "/api/academy/module/{id:int}/complete", roles=("teacher",))
def complete(req):
    c, u = req.db, req.user
    m = row(c, "SELECT * FROM academy_modules WHERE id=?", (req.params["id"],))
    if not m:
        raise HTTPError(404, "Modul tapılmadı")
    quiz = J(m["quiz"], [])
    answers = req.json().array("answers")
    correct = sum(1 for i, x in enumerate(quiz) if i < len(answers) and answers[i] == x["a"])
    score = round(100 * correct / len(quiz)) if quiz else 100
    passed = score >= 50
    # The answer key is shown only after a pass; a failed attempt marks the right answers it already had and nothing else.
    key = [x["a"] if passed or (i < len(answers) and answers[i] == x["a"]) else None for i, x in enumerate(quiz)]
    result = {"passed": passed, "score": score, "correct": key, "certificate": None}
    if result["passed"]:
        c.execute("INSERT OR REPLACE INTO academy_progress(user_id,module_id,status,score,completed_at) VALUES(?,?,?,?,?)",
                  (u["id"], m["id"], "completed", score, iso(now())))
        t = row(c, "SELECT * FROM academy_tracks WHERE key=?", (m["track_key"],))
        total = row(c, "SELECT COUNT(*) n, SUM(minutes) mins FROM academy_modules WHERE track_key=?", (t["key"],))
        done = row(c, "SELECT COUNT(*) n FROM academy_progress p JOIN academy_modules am ON am.id=p.module_id WHERE p.user_id=? AND am.track_key=? "
                      "AND p.status='completed'", (u["id"], t["key"]))["n"]
        if done >= total["n"] and not _cert(c, u["id"], t["key"]):
            hours = round(total["mins"] / 60, 1)
            doc = store.issue_document(c, "certificate", u["id"], f"Sertifikat: {t['title']}",
                                       {"program": t["title"], "track": t["key"], "modules": total["n"], "hours": f"{hours:g}".replace(".", ",")}, u["id"], "SRT")
            result["certificate"] = {k: doc[k] for k in ("id", "reg_no", "verify_code")}
            notify(c, u["id"], "academy", T3("Sertifikat verildi: {track}", track=t["title"]), doc["reg_no"], "/teacher/academy")
            audit(c, u["id"], "certificate_issue", "academy", doc["reg_no"])
    return result


# ---------------------------------------------------------------- tools
def _price_tone(pricing: str) -> str:
    """Badge tone decided on the Azerbaijani source text, before the response is translated."""
    return "free" if re.search(r"(?i)pulsuz", pricing) else "paid" if re.search(r"(?i)ödənişli", pricing) else "other"


@R("GET", "/api/tools", roles=("teacher", "admin", "leader"))
def tools(req):
    c, u = req.db, req.user
    areas = setting(c, "tool_areas", {})
    mine = setting(c, "dept_areas", {}).get(u.get("dept") or "", [])
    items = [{**t, "areas": J(t["areas"], []), "use_cases": J(t["use_cases"], []), "steps": J(t["steps"], []), "price_tone": _price_tone(t["pricing"])}
             for t in rows(c, "SELECT * FROM tools ORDER BY seq")]
    cs = rows(c, "SELECT id, name, code, color FROM courses WHERE teacher_id=? ORDER BY id", (u["id"],))
    for co in cs:
        co["tools"] = [r["tool_key"] for r in rows(c, "SELECT tool_key FROM course_tools WHERE course_id=?", (co["id"],))]
    return {"tools": items, "areas": areas, "my_areas": mine, "courses": cs}


@R("POST", "/api/courses/{id:int}/tools", roles=("teacher",))
def course_tool(req):
    c, u = req.db, req.user
    co = course_access(req, req.params["id"], head=True)
    key = req.json().text("tool_key")
    if not row(c, "SELECT 1 FROM tools WHERE key=?", (key,)):
        raise HTTPError(400, "Alət tapılmadı")
    # the DELETE takes the write lock, so of two clicks at once the second sees what the first did
    on = not c.execute("DELETE FROM course_tools WHERE course_id=? AND tool_key=?", (co["id"], key)).rowcount
    if on:
        c.execute("INSERT INTO course_tools(course_id,tool_key,added_by,created_at) VALUES(?,?,?,?)", (co["id"], key, u["id"], iso(now())))
    return {"on": on, "tools": [r["tool_key"] for r in rows(c, "SELECT tool_key FROM course_tools WHERE course_id=?", (co["id"],))]}


# ---------------------------------------------------------------- syllabus assistant (syllabus_gen.py)


@R("POST", "/api/syllabus/{cid:int}/generate", roles=("teacher",))
def syllabus_generate(req):
    co = course_access(req, req.params["cid"])
    weeks = req.json().integer("weeks", int(tenant.load(req.db)["timetable"]["weeks_expected"]), 10, 18)
    from ..core.security import LIMITS
    if not LIMITS["ai"].hit(f"u{req.user['id']}"):          # SA-14: the assistant runs per request, limited like the tutor
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    audit(req.db, req.user["id"], "syllabus_generate", "course", co["code"])
    return build_syllabus(req.db, co, weeks)


@R("POST", "/api/syllabus/{cid:int}/link", roles=("teacher",))
def syllabus_link(req):
    co = course_access(req, req.params["cid"])
    from ..core.security import LIMITS
    if not LIMITS["link"].hit(f"u{req.user['id']}"):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    return {"url": f"/syllabus/{co['id']}?k={make_key(req.db, 'syl', co['id'], req.user['id'])}"}


def _num(v) -> str:
    return f"{float(v or 0):g}"


BLOOM_AZ = {"remember": "Xatırlama", "understand": "Anlama", "apply": "Tətbiq", "analyze": "Təhlil", "evaluate": "Qiymətləndirmə",
            "create": "Yaratma"}
AI_AZ = {"allowed": "İcazə verilir", "limited": "Məhdud: izah və məşq üçün", "forbidden": "Qadağandır"}
KIND_AZ = {"attendance": "Davamiyyət", "component": "Cari qiymətləndirmə", "exam": "İmtahan"}
STATUS_AZ = {"draft": "qaralama", "submitted": "təqdim olunub", "approved": "kafedra təsdiqləyib", "published": "dərc olunub",
             "returned": "geri qaytarılıb", "withdrawn": "geri götürülüb"}


# The printed syllabus is an official document: its labels are Azerbaijani whatever the page's language (C8), its content
# is the author's. Keys of the marks: what the page says a version is (SA-7).
PRINT = {"head": "Fənn proqramı (sillabus)", "faculty": "Fakültə", "department": "Kafedra", "term": "Semestr", "specialty": "İxtisas",
         "code": "Fənnin kodu", "credits": "Kredit", "teacher": "Müəllim", "limit": "Davamiyyət həddi", "prereq": "Prerekvizitlər",
         "workload": "İş yükü", "aim": "Fənnin məqsədi", "description": "Fənnin təsviri", "outcomes": "Təlim nəticələri",
         "plan": "Həftəlik plan", "assessment": "Qiymətləndirmə", "rules": "Qaydalar", "literature": "Ədəbiyyat", "main": "Əsas",
         "extra": "Əlavə", "approvals": "Təsdiq", "submit": "Hazırlayan", "approve": "Kafedra müdiri", "publish": "Dərc edən",
         "protocol": "kafedra iclasının protokolu № {no}, {date}", "verify": "Doğrulama kodu", "print": "Çap et / PDF kimi saxla",
         "unsaved": "Saxlanmamış ilk layihə", "made": "Zəka platformasında hazırlanıb", "version": "Versiya",
         "exam_min": "İmtahandan ən azı {n} bal toplanmalıdır.", "late": "Gecikmə", "ai": "Süni intellekt",
         "attendance": "Davamiyyət: buraxılmış saatlar ümumi saatların {n}%-ni keçərsə, tələbə imtahana buraxılmır.",
         "hours": "{total} saat: mühazirə {lecture}, məşğələ {seminar}, laboratoriya {lab}, sərbəst {independent}", "total": "Cəmi"}
COLS = {"outcomes": ("Kod", "Nəticə", "Bloom səviyyəsi", "Çərçivə bəndləri"), "plan": ("Həftə", "Mövzu", "Nəticələr", "Fəaliyyət"),
        "assessment": ("Komponent", "Növ", "Çəki", "Nəticələr")}
MARK = {"unsaved": "QARALAMA — saxlanmayıb", "draft": "QARALAMA — dərc olunmayıb", "withdrawn": "GERİ GÖTÜRÜLÜB",
        "replaced": "ƏVƏZLƏNİB: qüvvədə olan versiya {n}", "integrity": "Bütövlük yoxlaması keçmədi"}


def _row(cells, tag="td"):
    return "<tr>" + "".join(f"<{tag}>{x}</{tag}>" for x in cells) + "</tr>"


def _meta(pairs) -> str:
    """The header's facts two to a row; a fact the database does not hold is not printed (C10)."""
    cells = [(e(k), e(v)) for k, v in pairs if v not in (None, "")]
    return "".join("<tr>" + "".join(f"<th>{k}</th><td>{v}</td>" for k, v in cells[i:i + 2]) + "</tr>" for i in range(0, len(cells), 2))


def _approvals(view) -> str:
    """Who prepared, approved (with the meeting's protocol) and published the version, and when (S11, S14): the chain's
    own rows, never the version's columns."""
    v, steps, out = view["version"], view["steps"], []
    for action in ("submit", "approve", "publish"):
        st = steps.get(action)
        if not st:
            continue
        line = f"{e(st['who'] or '—')} · {e(docs.dmy(st['at']))}"
        if action == "approve" and v["protocol_no"]:
            line += " · " + e(PRINT["protocol"].format(no=v["protocol_no"], date=docs.dmy(v["protocol_date"])))
        out.append(f"<tr><th>{e(PRINT[action])}</th><td>{line}</td></tr>")
    return f'<h3>{e(PRINT["approvals"])}</h3><table class="meta approvals">{"".join(out)}</table>' if out else ""


@R("GET", "/syllabus/{cid:int}", roles=("student", "teacher", "dept_head", "office", "academic_office", "admin", "leader"))
def syllabus_page(req):
    """The printable syllabus (Task 23): within the reader's scope the asked version (``?v=``), else the latest one; out
    of it, and for a student, the published version only (SA-3); a course without a version prints its unsaved first draft
    for its head teacher only (SA-5). A published version whose digest holds carries its QR, verification code and the
    digest's start (SA-4). Every value is escaped: the syllabus is a teacher's text shown to leadership, to students and
    to anyone with a link. The one-time link (``/link``) stays the teacher's: staff open the page with their session
    (SA-7, a key would act in the person's primary role)."""
    from ..modules.syllabus import service as syllabus
    c = req.db
    status, view = syllabus.print_view(c, req.user, req.params["cid"], req.qint("v", None, lo=1))
    if status != "ok":
        raise HTTPError(404, view)
    co, d, v, mark = view["course"], view["data"], view["version"], view["mark"]
    uni, head = ctx(c)["university"], view["header"]

    def li(xs):
        return "".join(f"<li>{e(str(x))}</li>" for x in xs)
    w = d.get("workload", {})
    hours = {k: _num(w.get(k)) for k in ("lecture", "seminar", "lab", "independent")}
    work = PRINT["hours"].format(total=_num(sum(float(w.get(k) or 0) for k in hours)), **hours)
    tags = view["tags"]

    def tag(x):
        return f"{x['key'].upper()} {x['version']} · {x['code']} — {x['title'] or x['text']}"
    outcomes = "".join(_row([e(o["id"]), e(o["text"]), e(BLOOM_AZ.get(o["bloom"], o["bloom"])),
                             "<br>".join(e(tag(x)) for x in tags.get(o["id"], [])) or "—"]) for o in d.get("outcomes", []))
    plan = "".join(_row([e(str(p["week"])), e(p["topic"]), e(", ".join(p.get("outcomes", []))), e(p.get("activity", ""))]) for p in d.get("plan", []))
    ass = "".join(_row([e(a["name"]), e(KIND_AZ.get(a["kind"], a["kind"])), e(_num(a["weight"])), e(", ".join(a.get("outcomes", [])) or "—")])
                  for a in d.get("assessment", []))   # F8
    r, lit = d.get("rules", {}), d.get("literature", [])
    # a registry course by its code and name (the audit of 2026-11-23); the free text of an older version as written
    pre = [" · ".join(filter(None, (x["code"], x.get("name")))) if isinstance(x, dict) else str(x) for x in d.get("prerequisites", [])]
    state = (" · ".join((f"{PRINT['version']} {v['version']}", STATUS_AZ.get(v["status"], v["status"]), docs.dmy(v["created_at"]))) if v
             else PRINT["unsaved"])
    note = MARK[mark].format(n=view["replaced_by"]) if mark in MARK else ""
    special = ", ".join(f"{x['code']} {x['name']}" for x in head.get("specialties", []))
    rules = [PRINT["attendance"].format(n=_num(r.get("attendance_limit")))]
    if r.get("late_policy"):
        rules.append(f"{PRINT['late']}: {r['late_policy']}")
    rules.append(f"{PRINT['ai']}: {AI_AZ.get(r.get('ai_policy', ''), '')}" + (f" — {r['ai_note']}" if r.get("ai_note") else ""))
    exam_min = f'<p>{e(PRINT["exam_min"].format(n=_num(view["exam_min"])))}</p>' if float(view["exam_min"] or 0) > 0 else ""
    qr = ""
    if view["verify"]:
        url = f"{ctx(c)['base_url']}/verify/syllabus/{view['verify']['code']}"       # the deployment's address, never Host
        qr = (f'<div class="sign"><div class="muted">{e(url)}<br>SHA-256: {e(view["verify"]["sha"])}…</div><div class="qr">{qr_svg(url, scale=3)}'
              f'<small>{e(PRINT["verify"])}<br><b>{e(view["verify"]["code"])}</b></small></div></div>')
    top = ("" if mark == "unsaved" else
           f'<header class="doc-head"><img class="crest" src="/static/img/brand/icon.png" alt="{e(uni["short"])}">'
           f'<div><div class="org">{e(docs.az_upper(uni["name"]))}</div><div class="sub">{e(PRINT["head"])} · {e(state)}</div></div></header>')
    t = PRINT
    body = f"""<div class="toolbar no-print"{' hidden' if req.query.get('embed') == '1' else ''}><button id="print-btn">{e(t['print'])}</button></div>
<div class="paper syllabus">{top}{f'<p class="mark">{e(note)}</p>' if note else ''}
<h1>{e(co['name'])}</h1>
<table class="meta">{_meta([(t['faculty'], head.get('faculty')), (t['department'], head.get('department')), (t['term'], head.get('term')),
                            (t['specialty'], special), (t['code'], co['code']), (t['credits'], str(co['credits'] or '')),
                            (t['teacher'], view['teacher']), (t['limit'], _num(r.get('attendance_limit')) + '%'),
                            (t['prereq'], ', '.join(pre) or '—'), (t['workload'], work)])}</table>
{f"<h3>{e(t['aim'])}</h3><p>{e(d['aim'])}</p>" if d.get('aim') else ''}
{f"<h3>{e(t['description'])}</h3><p>{e(d['description'])}</p>" if d.get('description') else ''}
<h3>{e(t['outcomes'])}</h3><table class="grades outcomes">{_row(map(e, COLS['outcomes']), 'th')}{outcomes}</table>
<h3>{e(t['plan'])}</h3><table class="grades plan">{_row(map(e, COLS['plan']), 'th')}{plan}</table>
<h3>{e(t['assessment'])}</h3><table class="grades assess">{_row(map(e, COLS['assessment']), 'th')}{ass}{_row([e(t['total']), '', '100', ''], 'th')}</table>{exam_min}
<h3>{e(t['rules'])}</h3><ul>{li(rules)}</ul>
<h3>{e(t['literature'])}</h3><p><b>{e(t['main'])}</b></p><ul>{li(x['title'] for x in lit if x['kind'] == 'main') or '<li>—</li>'}</ul>
<p><b>{e(t['extra'])}</b></p><ul>{li(x['title'] for x in lit if x['kind'] == 'extra') or '<li>—</li>'}</ul>
{_approvals(view) if v else ''}{qr}
<footer class="doc-foot">{' · '.join(e(x) for x in (t['made'], state, note, docs.stamp()) if x)}</footer></div>"""
    return html_resp(docs.page(f"Sillabus · {co['name']}", body))


@R("GET", "/verify/syllabus/{code}", auth=False)
def syllabus_verify(req):
    """The public check of a printed syllabus's QR (C12, SA-6): the client's limit first, then the code's shape (a code
    of another shape never reaches the database), then the published version; unknown and malformed codes get the same
    404 page. Reads only: nothing is written for a valid code, nothing is indexed or cached."""
    from ..core.security import LIMITS
    from ..modules.syllabus import service as syllabus
    if not LIMITS["verify"].hit(req.ip):
        raise HTTPError(429, "Çox sayda sorğu. Bir az sonra yenidən cəhd edin.")
    info = syllabus.verified(req.db, str(req.params["code"]))
    return html_resp(docs.render_syllabus_verify(info, ctx(req.db), req.lang), 200 if info else 404,
                     [("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex, nofollow")])
