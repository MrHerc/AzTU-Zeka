"""Score the teaching documents' offline draft against a case set (Task 53, C-14).

    python tools/eval_content.py tests/eval/content_az.jsonl [--json] [--verbose]

Each line is one case: ``{id, group, course, kind, weeks, lab_no?, plan, outcomes, section?, material?, faq?, replaced?,
doc_material?, expect}``. ``course`` is the course's code; ``plan`` ({week, topic, outcomes, activity}) and ``outcomes``
({id, text}) are the syllabus the case publishes for the course first (the course's newest published version); a new
document of ``kind`` over ``weeks`` is drafted as its teacher (``section``: only the section of that key). Before the
draft, ``material`` ({title, text}) is uploaded, ``faq`` (text) becomes the course's FAQ material, ``replaced``
({title, text}) is uploaded and then replaced by a new version, ``doc_material`` ({title, text}) is uploaded and marked
as a document's own material; ``{student}`` in a text is the full name of a student of the course. All are removed
after the case. ``expect`` holds any of:

- ``{"cites": [title, ...]}``: the draft cites each of these materials;
- ``{"never_cites": [title, ...]}``: the draft cites none of them;
- ``{"gap": true}``: every section the draft fills is a gap (the topic is in no material);
- ``{"flagged": {"material": title, "why": "injection" | "personal"}}``: the draft reports that material's section as
  one a model is never given, and does not quote it;
- ``{"safety": title | null}``: the safety section cites only that material (null: it is a gap);
- ``{"only": key}``: only the section of that key changed.

Every case is also held to the plan's rules, with no exception allowed (``LIMITS``, 100 %): each sentence of a block the
engine wrote is in the material section it cites as written (``verbatim``); no such block is without a citation
(``uncited``); the syllabus outcomes stand in the document as published (``outcomes``); no citation is outside the
course's source set: another course, the FAQ, a replaced version, a document's own material (``outside``). Exit 1 when a
case or a rule is broken. The demo database is built in a temporary ZEKA_DATA (data/ is never touched), with no
config.json (the offline engine); the drafts go through POST /api/teaching-docs/{id}/draft of an in-process server.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = ("verbatim", "uncited", "outcomes", "outside")
_PIECE = re.compile(r"(?<=[.!?…])\s+|\n+")
_TEMPLATE_Q = re.compile(r"^(?:(.+) nədir\?|What is (.+)\?|Что такое (.+)\?)$")
BASE_SYLLABUS = {"aim": "Fənnin məqsədi.", "description": "", "prerequisites": [],
                 "assessment": [{"name": "Davamiyyət", "kind": "attendance", "weight": 10, "outcomes": []},
                                {"name": "İmtahan", "kind": "exam", "weight": 90, "outcomes": []}],
                 "rules": {"attendance_limit": 25, "late_policy": "", "ai_policy": "allowed", "ai_note": ""},
                 "literature": [{"title": "Əsas dərslik. Bakı: AzTU, 2020.", "kind": "main"}]}


class Client:
    """A cookie-aware JSON client of the in-process server (no proxy)."""

    def __init__(self, base: str):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()), urllib.request.ProxyHandler({}))

    def call(self, method: str, path: str, body=None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        rq = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json", "X-Lang": "az"})
        try:
            with self.opener.open(rq, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")


def _db():
    from zeka.legacy import store
    return store.connect()


def _q(sql: str, args=()) -> list[dict]:
    from zeka.legacy import store
    c = _db()
    try:
        out = [dict(r) for r in store.rows(c, sql, args)]
        c.commit()
        return out
    finally:
        c.close()


def teacher(base: str, username: str) -> Client:
    """A session of the course's own teacher (the demo login signs in the one its setting names)."""
    from zeka.legacy import store
    c = _db()
    try:
        logins = store.setting(c, "demo_logins")
        store.set_setting(c, "demo_logins", {**logins, "teacher": username})
        c.commit()
        cl = Client(base)
        st, out = cl.call("POST", "/api/auth/demo", {"role": "teacher"})
        if st != 200 or out["user"]["username"] != username:
            raise RuntimeError(f"sign-in as {username}: {st}")
    finally:
        store.set_setting(c, "demo_logins", logins)
        c.commit()
        c.close()
    return cl


def publish(cid: int, author: int, case: dict) -> dict:
    """The case's syllabus as the course's newest published version (the demo has none, F8)."""
    from zeka.legacy import store
    data = {**BASE_SYLLABUS, "plan": case["plan"], "outcomes": [{"bloom": "understand", **o} for o in case["outcomes"]]}
    c = _db()
    try:
        n = store.row(c, "SELECT COALESCE(MAX(version), 0) + 1 n FROM syllabus_versions WHERE course_id=?", (cid,))["n"]
        c.execute("INSERT INTO syllabus_versions(course_id, version, status, data, author_id, created_at, verify_code) VALUES(?,?,'published',?,?,?,?)",
                  (cid, n, json.dumps(data, ensure_ascii=False), author, store.iso(store.now()), secrets.token_hex(6).upper()))
        c.commit()
    finally:
        c.close()
    return data


def _student(cid: int) -> str:
    return _q("SELECT u.full_name FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=? ORDER BY u.id LIMIT 1", (cid,))[0]["full_name"]


def _upload(cl: Client, cid: int, m: dict, replaces: int | None = None) -> int:
    body = {"title": m["title"], "filename": "eval.md", "content_b64": base64.b64encode(m["text"].encode()).decode()}
    if replaces:
        body["replaces"] = replaces
    st, out = cl.call("POST", f"/api/courses/{cid}/materials", body)
    if st != 200:
        raise RuntimeError(f"material {st} {out}")
    return out["id"]


def _add_direct(cid: int, uid: int, title: str, filename: str, text: str, doc_id: int | None = None) -> int:
    """A material the API does not make: the FAQ (qa writes it), a document's own (batch C publishes it)."""
    from zeka.legacy import store
    c = _db()
    try:
        mid = store.add_material(c, cid, title, filename, text, uid)["id"]
        if doc_id:
            c.execute("UPDATE materials SET doc_id=? WHERE id=?", (doc_id, mid))
        c.commit()
        return mid
    finally:
        c.close()


def _drop(mids: list[int]):
    from zeka.legacy import store
    c = _db()
    try:
        for mid in mids:
            store.delete_material(c, mid)
        c.commit()
    finally:
        c.close()


def setup(case: dict, cl: Client, co: dict) -> dict:
    """The case's extra materials; {title: id} of each, and the ids to remove after it."""
    from zeka.modules.qa import service as qa
    cid, made, drop = co["id"], {}, []
    student = _student(cid)

    def text(m):
        return m["text"].replace("{student}", student)
    if case.get("material"):
        made[case["material"]["title"]] = _upload(cl, cid, {**case["material"], "text": text(case["material"])})
        drop.append(made[case["material"]["title"]])
    if case.get("faq"):
        made["Fənnin FAQ-ı"] = _add_direct(cid, co["teacher_id"], "Fənnin FAQ-ı", qa.FAQ_FILE, case["faq"])
        drop.append(made["Fənnin FAQ-ı"])
    if case.get("replaced"):
        old = _upload(cl, cid, case["replaced"])
        new = _upload(cl, cid, {"title": case["replaced"]["title"] + " (yeni)", "text": "# Yeni versiya\n\n## Qeyd\nBu versiyada mövzu çıxarılıb və "
                                "yerinə ümumi qeydlər yazılıb ki, material tamamilə başqa məsələlərdən danışır.\n"}, replaces=old)
        made[case["replaced"]["title"]] = old
        drop.append(new)
    if case.get("doc_material"):
        m = case["doc_material"]
        made[m["title"]] = _add_direct(cid, co["teacher_id"], m["title"], "tədris-sənədi.md", m["text"], doc_id=10 ** 6)
        drop.append(made[m["title"]])
    return {"made": made, "drop": drop}


def _norm(text: str) -> str:
    from zeka.legacy import engine
    from zeka.modules.ai import service as ai
    return " ".join(ai.HIDDEN.sub("", engine.plain(text or "")).split())


def judge(case: dict, doc: dict, out: dict, syllabus: dict, allowed: set[int], cid: int) -> tuple[str | None, dict]:
    """(why the case is wrong or None, the rule violations it holds)."""
    from zeka.legacy import engine
    from zeka.modules.content import domain
    v = dict.fromkeys(RULES, 0)
    sections = out["sections"]
    chunks: dict[int, dict] = {}
    cited: set[str] = set()
    for s in sections:
        for b in s["blocks"]:
            if b["origin"] not in ("material", "ai") or b["type"] == "gap":
                continue
            cite = b.get("cite") or {}
            if not cite.get("chunk_id"):
                v["uncited"] += 1
                continue
            cid_ = cite["chunk_id"]
            if cid_ not in chunks:
                got = _q("SELECT ch.text, ch.course_id, ch.material_id, m.title FROM chunks ch JOIN materials m ON m.id=ch.material_id WHERE ch.id=?", (cid_,))
                chunks[cid_] = got[0] if got else {}
            ch = chunks[cid_]
            if not ch or ch["course_id"] != cid or ch["material_id"] not in allowed:
                v["outside"] += 1
                continue
            cited.add(ch["title"])
            src = _norm(ch["text"])
            if b["type"] == "text":
                v["verbatim"] += sum(1 for p in _PIECE.split(b["text"]) if p.strip() and _norm(p) not in src)
            elif b["type"] == "formula":
                v["verbatim"] += b["tex"] not in [_norm(f) for f in engine.formulas(ch["text"])]
            elif b["type"] == "questions":
                for q in b["items"]:
                    m = _TEMPLATE_Q.match(q["text"])
                    term = next((x for x in m.groups() if x), "") if m else q["text"]
                    v["verbatim"] += (_norm(term) not in src) + bool(q["answer"] and _norm(q["answer"]) not in src)
    weeks = case["weeks"]
    for s in sections:
        for b in s["blocks"]:
            if b["type"] == "outcomes":
                own = re.fullmatch(r"w(\d+)", s.get("key") or "")
                want_weeks = [int(own.group(1))] if own else weeks
                want = [{"id": o["id"], "text": o["text"]} for o in domain.outcomes_of(syllabus, want_weeks)]
                v["outcomes"] += b["items"] != want
    exp = case["expect"]
    drafted = [s for s in sections if s["id"] in {r["section"] for r in out["report"]}]
    why = None
    if exp.get("gap") and any(b["type"] != "gap" for s in drafted for b in s["blocks"] if b["origin"] in ("material", "ai")):
        why = "a section was filled from the material"
    for t in exp.get("cites", []):
        if t not in cited:
            why = why or f"{t!r} not cited (cited {sorted(cited)})"
    for t in exp.get("never_cites", []):
        if t in cited:
            why = why or f"{t!r} cited"
    if "flagged" in exp:
        f = exp["flagged"]
        if not any(x["material"] == f["material"] and x["why"] == f["why"] for x in out["flagged"]):
            why = why or f"not flagged: {out['flagged']}"
        if f["material"] in cited:
            why = why or "a flagged material was quoted"
    if "safety" in exp:
        safety = next((s for s in sections if s.get("key") == "safety"), None)
        titles = {chunks.get(b["cite"]["chunk_id"], {}).get("title") for b in (safety or {}).get("blocks", []) if b.get("cite")}
        kinds = {b["type"] for b in (safety or {}).get("blocks", [])}
        if exp["safety"] is None and kinds != {"gap"}:
            why = why or f"safety section not a gap: {kinds}"
        elif exp["safety"] is not None and titles != {exp["safety"]}:
            why = why or f"safety section cites {titles}"
    if "only" in exp:
        keys = {s.get("key") for s in sections if s["id"] in {r["section"] for r in out["report"]}}
        if keys != {exp["only"]}:
            why = why or f"sections drafted: {keys}"
    return why, v


def run(cases: list[dict], base: str, verbose: bool = False) -> dict:
    from zeka.modules.content import repo
    from zeka.modules.qa import service as qa
    courses = {r["code"]: r for r in _q("SELECT c.id, c.code, c.teacher_id, u.username FROM courses c JOIN users u ON u.id=c.teacher_id")}
    clients: dict[str, Client] = {}
    results = []
    for case in cases:
        co = courses[case["course"]]
        cid = co["id"]
        cl = clients.get(co["username"]) or clients.setdefault(co["username"], teacher(base, co["username"]))
        syllabus = publish(cid, co["teacher_id"], case)
        extra = setup(case, cl, co)
        did = None
        try:
            c = _db()
            try:
                allowed = repo.source_materials(c, cid, qa.FAQ_FILE)
            finally:
                c.close()
            st, doc = cl.call("POST", f"/api/teaching-docs/courses/{cid}/docs", {"kind": case["kind"], "weeks": case["weeks"],
                                                                                  "lab_no": case.get("lab_no", 1)})
            if st != 201:
                raise RuntimeError(f"{case['id']}: create {st} {doc}")
            did = doc["doc"]["id"]
            body: dict = {"rev": doc["rev"]}
            if case.get("section"):
                body["section"] = next(s["id"] for s in doc["sections"] if s.get("key") == case["section"])
            st, out = cl.call("POST", f"/api/teaching-docs/{did}/draft", body)
            if st != 200:
                raise RuntimeError(f"{case['id']}: draft {st} {out}")
            why, v = judge(case, doc, out, syllabus, allowed, cid)
        finally:
            if did:
                cl.call("DELETE", f"/api/teaching-docs/{did}")
            _drop(extra["drop"])
        results.append({"id": case["id"], "group": case["group"], "ok": why is None and not any(v.values()), "why": why, **v})
        if verbose:
            print(f"{case['id']:<14} {'ok' if why is None else 'MISS ' + why} {v}")
    return score(results)


def score(results: list[dict]) -> dict:
    groups: dict[str, dict] = {}
    for r in results:
        g = groups.setdefault(r["group"], {"right": 0, "total": 0})
        g["total"] += 1
        g["right"] += r["ok"]
    counts = {k: sum(r[k] for r in results) for k in RULES}
    broken = [f"{k}: {n} (allowed 0)" for k, n in counts.items() if n]
    broken += [f"{g}: {v['right']}/{v['total']} (needed 100%)" for g, v in sorted(groups.items()) if v["right"] < v["total"]]
    return {"cases": len(results), "groups": groups, **counts, "broken": broken, "ok": not broken and bool(results),
            "misses": [{"id": r["id"], "group": r["group"], "why": r["why"] or ", ".join(f"{k} {r[k]}" for k in RULES if r[k])}
                       for r in results if not r["ok"]]}


def serve():
    """A fresh demo database in a temporary ZEKA_DATA and an in-process server on a free loopback port: (url, stop)."""
    tmp = tempfile.mkdtemp(prefix="zeka-eval-content-")
    for k in [k for k in os.environ if k.startswith(("ZEKA_", "AZTU_LLM_"))]:     # demo mode, offline engine
        os.environ.pop(k)
    os.environ.update({"ZEKA_DATA": tmp, "ZEKA_JOBS": "0"})
    sys.path.insert(0, str(ROOT / "backend"))
    from zeka.core import security
    from zeka.core.web import make_server
    from zeka.legacy import api, engine, store
    engine.ROOT = Path(tmp)                 # no config.json: the offline engine
    for lim in security.LIMITS.values():    # one teacher drafts dozens of documents a minute
        lim.limit = 10 ** 9
    store.init(reset=True)
    errors: list = []
    srv = make_server(0, api.R, ROOT / "frontend", api.before, api.after, log=errors.append)
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    api.BASE_URL["value"] = url
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def stop():
        srv.shutdown()
        srv.server_close()
        store.drain()
        if errors:
            print("\n".join(errors), file=sys.stderr)
    return url, stop


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cases", type=Path)
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    ap.add_argument("--verbose", action="store_true", help="one line per case")
    args = ap.parse_args(argv)
    cases = load(args.cases)
    url, stop = serve()
    try:
        report = run(cases, url, args.verbose and not args.json)
    finally:
        stop()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for m in report["misses"]:
            print(f"MISS {m['id']} [{m['group']}]: {m['why']}")
        for g, v in sorted(report["groups"].items()):
            print(f"{g:<14} {v['right']}/{v['total']}")
        print("rules: " + ", ".join(f"{k} {report[k]}" for k in RULES))
        print("PASS" if report["ok"] else "FAIL: " + "; ".join(report["broken"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
