"""The official look of a teaching document: ``/teaching-doc/{id}[?v=]`` (Task 53, batch C: C-25; D-33..D-37, F12, F17).

Who reads which text (SA-C03, SA-C10, SA-C16): a student only the live (published) version, never another by ``?v=``; a
teacher of the course any version, or with no ``?v=`` the working copy; a department head covering the course a
version submitted or later, by default the newest of them. A submitted or later version prints only what the version
holds (its title page was frozen at the submission), never the working copy's title page.

The page is Azerbaijani whatever the reader's language (an official document, C8): the title page (ministry, university,
faculty, department, kind, title, course, authors, reviewers, the department's approval and its protocol, city, year), a
table of contents of links, numbered sections, tables («Cədvəl n»), figures («Şəkil n») and formulas («(n)»), ``[n]``
citations of a reference list (the syllabus's main and additional literature as it writes them, then the course
materials the text cites), the figures' sources, the AI disclosure (F17: the model's or the offline assistant's, sticky:
SA-C13) and the stamp of what the version is («LAYİHƏ», «GERİ GÖTÜRÜLÜB», «ƏVƏZLƏNİB»). No QR (D-36).

Every value is escaped (SA-C21): a block's text is escaped first, then only a Markdown subset is drawn (bold, italic,
code, lists, line breaks), never a link; a formula is its TeX in ``data-tex`` that ``doc-math.js`` draws with the tutor's
own whitelisted MathML (F12), shown as text without a script; a figure is only ``/api/teaching-docs/files/{int}``.
"""
from __future__ import annotations

import html
import re

from ...legacy import docs
from ...legacy.store import J, setting
from ..learning import service as learning
from ..syllabus import service as syllabus
from . import domain, repo, service

e = html.escape

KIND = {"lab_work": "Laboratoriya işi", "lecture_notes": "Mühazirə konspekti", "guide": "Metodik vəsait"}
L = {"ministry": "Azərbaycan Respublikası Elm və Təhsil Nazirliyi", "faculty": "Fakültə", "department": "Kafedra", "course": "Fənn",
     "author": "Müəllif", "authors": "Müəlliflər", "reviewers": "Rəyçilər", "toc": "Mündəricat", "refs": "İstifadə olunmuş ədəbiyyat və mənbələr",
     "main": "Əsas ədəbiyyat", "extra": "Əlavə ədəbiyyat", "material": "İstifadə olunan kurs materialları", "figures": "Şəkillərin mənbələri",
     "table": "Cədvəl", "figure": "Şəkil", "lab_no": "№", "print": "Çap et / PDF kimi saxla", "made": "Zəka platformasında hazırlanıb",
     "version": "versiya", "published": "dərc tarixi", "work": "işçi nüsxə", "saved": "saxlanıb",
     "approved": "Kafedranın iclasında bəyənilib: protokol № {no}, {date}", "approved_head": "Kafedra müdiri təsdiqləyib: {who}, {date}",
     "own": "Müəllifin öz işi", "from_course": "Kurs materialından", "third": "İcazə ilə istifadə olunur",
     "rights": "Üçüncü tərəfə məxsus şəkillər müəllif hüquqları sahiblərinin icazəsi ilə istifadə olunur.",
     "licence": "Lisenziya", "gap": "Materialda yoxdur: müəllim yazmalıdır", "criterion": "Meyar", "levels": "Səviyyələr və ballar",
     "total": "Cəmi", "points": "bal"}
DISCLOSE = {"llm": ("Bu sənədin hazırlanmasında generativ süni intellekt modelindən istifadə olunub; mətn müəllif tərəfindən yoxlanılıb "
                    "və təsdiq edilib."),
            "assisted": ("Bu sənədin hazırlanmasında avtomatik köməkçi kurs materiallarından çıxarışlar təklif edib; mətn müəllif "
                         "tərəfindən yoxlanılıb və təsdiq edilib.")}
MARK = {"draft": "LAYİHƏ", "retracted": "GERİ GÖTÜRÜLÜB", "replaced": "ƏVƏZLƏNİB: qüvvədə olan versiya {n}"}


# ---------------------------------------------------------------- what is printed, for whom
def _reader(c, user, did: int, vid: int | None) -> tuple[dict, dict | None, dict]:
    """(document, version or None for the working copy, its course) the caller may print; 404 otherwise, the same 404."""
    if user["role"] == "student":
        d = repo.doc_head(c, did)
        v = repo.live(c, did) if d and vid is None and learning.enrolled(c, user, d["course_id"]) else None
        if v is None:
            raise service._gone()
        return d, v, repo.course(c, d["course_id"])
    ctx = service.reach(c, user, did, work=vid is None and user["role"] == "teacher")
    if vid is not None:
        v = service._readable_version(c, ctx, vid)
        return ctx["doc"], repo.version(c, did, v["id"]), ctx["course"]
    if ctx["role"] == "teacher":
        return ctx["doc"], None, ctx["course"]
    newest = repo.versions(c, did, True)[0]           # a department head reaches a document only once a version is submitted
    return ctx["doc"], repo.version(c, did, newest["id"]), ctx["course"]


def _mark(c, did: int, v: dict | None) -> str:
    if v is None or v["status"] not in ("published", "retracted"):
        return MARK["draft"]
    if v["status"] == "retracted":
        return MARK["retracted"]
    live = repo.live_head(c, did)
    return "" if live and live["id"] == v["id"] else MARK["replaced"].format(n=live["version"] if live else "—")


# ---------------------------------------------------------------- a block's text: escaped, then a Markdown subset
_CODE, _BOLD = re.compile(r"`([^`]+)`"), re.compile(r"\*\*([^*]+)\*\*")
_ITALIC = re.compile(r"(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,!?:;]|$)")


def _inline(text: str) -> str:
    x = e(text)
    x = _CODE.sub(r"<code>\1</code>", x)
    x = _BOLD.sub(r"<strong>\1</strong>", x)
    return _ITALIC.sub(r"\1<em>\2</em>", x)


def md(text: str) -> str:
    """mdLite's subset on the server, without links (SA-C21): paragraphs, line breaks, «- » and «1. » lists, fenced code."""
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []
    kind = ""

    def flush():
        nonlocal kind
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
            para.clear()
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{kind}>")
            items.clear()
    code: list[str] | None = None
    for line in (text or "").split("\n"):
        if line.startswith("```"):
            if code is None:
                flush()
                code = []
            else:
                out.append(f"<pre><code>{e(chr(10).join(code))}</code></pre>")
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        line = line.rstrip()
        if not line.strip():
            flush()
            continue
        m = re.match(r"^\s*(?:[-*]|(\d+)[.)])\s+(.*)", line)
        if m:
            if para:
                flush()
            want = "ol" if m.group(1) else "ul"
            if items and kind != want:
                flush()
            kind = want
            items.append(m.group(2))
            continue
        if items:
            flush()
        para.append(line)
    if code is not None:
        out.append(f"<pre><code>{e(chr(10).join(code))}</code></pre>")
    flush()
    return "".join(out)


# ---------------------------------------------------------------- the page
def page(c, user, did: int, vid: int | None) -> str:
    d, v, co = _reader(c, user, did, vid)
    if v is None:
        data, meta = J(d["work"], {"sections": []}), service._meta(d)
        llm, assisted = bool(d["llm"]), bool(d["assisted"])
    else:
        data, meta = J(v["data"], {"sections": []}), J(v["meta"], {})
        llm, assisted = bool(v["llm"]), bool(v["assisted"])
    ids = meta.get("authors", [])
    named = repo.names(c, ids) if "author_names" not in meta else {}
    names = meta.get("author_names") or [named[a] for a in ids if a in named]          # the title page's order
    head = repo.print_head(c, co["id"])
    uni = setting(c, "university") or {}
    lit = (syllabus.version_data(c, meta.get("syllabus_version_id")) or {}).get("literature", [])
    refs = domain.references(lit, data)
    by_material = {r["text"]: r["n"] for r in refs if r["kind"] == "material"}
    nums = domain.numbers(data)
    mark = _mark(c, did, v)
    steps = repo.steps(c, v["id"]) if v else []
    approve = next((s for s in steps if s["action"] == "approve"), None)
    published = next((s for s in steps if s["action"] == "publish"), None)

    counter = {"table": 0, "figure": 0, "formula": 0}
    figures: list[tuple[int, dict]] = []

    def cite(b: dict) -> str:
        n = by_material.get((b.get("cite") or {}).get("material"))
        return f" [{n}]" if n else ""

    def block(b: dict) -> str:
        t = b["type"]
        if t == "text":                       # the citation closes the paragraph it backs, as a printed manual writes it
            return f'<div class="txt">{md(b["text"] + cite(b))}</div>' if b["text"] else ""
        if t == "gap":
            return f'<p class="gap">[{e(L["gap"])}]</p>' if mark else ""
        if t == "outcomes":
            return '<ul class="outcomes">' + "".join(f"<li><b>{e(o['id'])}</b> — {e(o['text'])}</li>" for o in b["items"]) + "</ul>"
        if t == "table":
            counter["table"] += 1
            rows = b["rows"]
            head_row = f"<thead><tr>{''.join(f'<th>{e(x)}</th>' for x in rows[0])}</tr></thead>" if b["header"] and rows else ""
            body = rows[1:] if b["header"] else rows
            cap = " ".join(x for x in (f"{L['table']} {counter['table']}.", b["caption"]) if x)
            return (f'<table class="grades tbl"><caption>{e(cap + cite(b))}</caption>{head_row}<tbody>'
                    + "".join("<tr>" + "".join(f"<td>{e(x)}</td>" for x in r) + "</tr>" for r in body) + "</tbody></table>")
        if t == "formula":
            if not b["tex"]:
                return ""
            counter["formula"] += 1
            cap = f'<div class="fcap">{e(b["caption"])}</div>' if b["caption"] else ""
            return (f'<div class="formula"><span class="tex" data-tex="{e(b["tex"])}">{e(b["tex"])}</span>'
                    f'<span class="fno">({counter["formula"]}){e(cite(b))}</span></div>{cap}')
        if t == "figure":
            counter["figure"] += 1
            figures.append((counter["figure"], b))
            cap = " ".join(x for x in (f"{L['figure']} {counter['figure']}.", b["caption"]) if x)
            return (f'<figure><img src="/api/teaching-docs/files/{int(b["file_id"])}" alt="{e(b["alt"])}">'
                    f"<figcaption>{e(cap)}</figcaption></figure>")
        if t == "questions":
            return '<ol class="questions">' + "".join(f"<li>{e(q['text'])}</li>" for q in b["items"] if q["text"]) + "</ol>" + (f'<p class="refline">{e(cite(b).strip())}</p>' if cite(b) else "")
        if t == "rubric":
            rows = "".join(f"<tr><td>{e(cr['title'])}</td><td>" + "; ".join(f"{e(lv['title'])} — {domain.points(lv['points'])} {L['points']}" for lv in cr["levels"])
                           + "</td></tr>" for cr in b["criteria"])
            return (f'<table class="grades rubric"><thead><tr><th>{e(L["criterion"])}</th><th>{e(L["levels"])}</th></tr></thead>'
                    f'<tbody>{rows}<tr><th>{e(L["total"])}</th><th>{domain.points(b["max_score"])} {L["points"]}</th></tr></tbody></table>')
        return ""

    sections = []
    toc = []
    for s in data.get("sections", []):
        tag = "h2" if s["level"] == 1 else "h3"
        sid = e(s["id"])
        toc.append(f'<li class="l{s["level"]}"><a href="#s-{sid}">{e(nums[s["id"]])}. {e(s["title"])}</a></li>')
        sections.append(f'<section id="s-{sid}"><{tag}>{e(nums[s["id"]])}. {e(s["title"])}</{tag}>' + "".join(block(b) for b in s["blocks"]) + "</section>")

    def ref_list(kind: str, label: str) -> str:
        xs = [r for r in refs if r["kind"] == kind]
        if not xs:
            return ""
        return f'<h3>{e(label)}</h3><ol start="{xs[0]["n"]}">' + "".join(f'<li id="ref-{r["n"]}">{e(r["text"])}</li>' for r in xs) + "</ol>"
    references = ref_list("main", L["main"]) + ref_list("extra", L["extra"]) + ref_list("material", L["material"])

    def source(b: dict) -> str:
        if b["rights"] == "own":
            return L["own"]
        if b["rights"] == "course":
            return " · ".join(x for x in (L["from_course"], b["source"]) if x)
        parts = [b["credit"], b["source"], f"{L['licence']}: {b['licence']}" if b["licence"] else "", L["third"]]
        return " · ".join(x for x in parts if x)
    fig_src = ""
    if figures:
        third = any(b["rights"] == "third" for _, b in figures)
        fig_src = (f'<section class="figsrc"><h2>{e(L["figures"])}</h2><ol>'
                   + "".join(f"<li>{e(L['figure'])} {n}. {e(b['caption'])} — {e(source(b))}</li>" for n, b in figures) + "</ol>"
                   + (f'<p class="muted">{e(L["rights"])}</p>' if third else "") + "</section>")

    approval = ""
    stands = v if v and v["status"] in ("approved", "published", "retracted") else None        # returned or withdrawn since: no approval
    if stands and stands["protocol_no"]:
        approval = L["approved"].format(no=stands["protocol_no"], date=docs.dmy(stands["protocol_date"]))
    elif stands and approve:
        approval = L["approved_head"].format(who=approve["who"] or "—", date=docs.dmy(approve["at"]))
    reviewers = "".join(f"<li>{e(', '.join(x for x in (r['name'], r['degree'], r['place']) if x))}</li>" for r in meta.get("reviewers", []))
    kind = KIND.get(meta.get("kind") or d["kind"], "")
    if meta.get("kind") == "lab_work" and meta.get("lab_no"):
        kind = f"{kind} {L['lab_no']} {meta['lab_no']}"
    city = meta.get("city") or uni.get("city") or ""
    year = meta.get("year") or (d["work_at"] if v is None else v["created_at"])[:4]        # a title page names its year
    disclose = DISCLOSE["llm"] if llm else DISCLOSE["assisted"] if assisted else ""
    state = (f"{L['work']} · {docs.dmy(d['work_at'])}" if v is None else
             " · ".join(x for x in (f"{L['version']} {v['version']}",
                                    f"{L['published']} {docs.dmy(published['at'])}" if published else f"{L['saved']} {docs.dmy(v['created_at'])}",
                                    f"SHA-256: {v['digest'][:12]}…") if x))
    title = meta.get("title") or d["title"]
    body = f"""<div class="toolbar no-print"><button id="print-btn">{e(L['print'])}</button></div>
<article class="paper tdoc">{f'<p class="mark">{e(mark)}</p>' if mark else ''}
<header class="title-page">
<div class="ministry">{e(docs.az_upper(L['ministry']))}</div>
<div class="org">{e(docs.az_upper(uni.get('name', '')))}</div>
{f'<div class="unit">{e(head["faculty"])}</div>' if head.get('faculty') else ''}
{f'<div class="unit">{e(L["department"])}: {e(head["department"])}</div>' if head.get('department') else ''}
<div class="kind">{e(kind)}</div>
<h1>{e(title)}</h1>
<div class="course">{e(L['course'])}: {e(co['code'])} · {e(co['name'])}</div>
<dl class="people">{f"<dt>{e(L['authors' if len(names) > 1 else 'author'])}</dt><dd>{e(', '.join(names))}</dd>" if names else ''}
{f"<dt>{e(L['reviewers'])}</dt><dd><ul>{reviewers}</ul></dd>" if reviewers else ''}</dl>
{f'<p class="approval">{e(approval)}</p>' if approval else ''}
<div class="place">{e(' — '.join(str(x) for x in (city, year) if x))}</div>
</header>
<nav class="toc" aria-labelledby="toc-h"><h2 id="toc-h">{e(L['toc'])}</h2><ol>{''.join(toc)}</ol></nav>
<div class="tbody">{''.join(sections)}</div>
{f'<section class="refs"><h2>{e(L["refs"])}</h2>{references}</section>' if references else ''}
{fig_src}
{f'<p class="disclosure">{e(disclose)}</p>' if disclose else ''}
<footer class="doc-foot">{' · '.join(e(x) for x in (L['made'], state, mark, docs.stamp()) if x)}</footer></article>
<script type="module" src="/static/js/doc-math.js"></script>"""
    return docs.page(f"{KIND.get(d['kind'], '')} · {title}", body)
