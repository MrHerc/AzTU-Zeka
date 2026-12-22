"""A course's teaching documents (Task 53, docs/plans/content/): rules only, no I/O.

A document is a list of sections, each a list of blocks: ``{"sections": [{id, key, title, level, blocks: [...]}]}``. A
block is ``{id, type, origin, checked, edited, cite?, ...its content}``. The content is the teacher's; ``origin``
(syllabus, material, ai, template, teacher), ``cite`` (the material section a sentence came from), ``checked`` and
``edited`` are the server's (SA-C13): ``merge`` rebuilds a client's body from a whitelist and takes those four from the
stored copy, ``edited`` from the difference of the content. A block of origin material, ai or template is marked until
the teacher edits or confirms it (D-11); ``gate`` lists what stops a submission. ``to_markdown`` is what a published
document becomes as a course material (its headings are the server's own: a block's text never opens a section, SA-C23).
"""
from __future__ import annotations

import copy
import difflib
import hashlib
import json
import re
import secrets

from ...core.i18n import E, Lit

KINDS = ("lab_work", "lecture_notes", "guide")
TYPES = ("text", "table", "formula", "figure", "questions", "rubric", "gap", "outcomes")
ORIGINS = ("syllabus", "material", "ai", "template", "teacher")
MARKED = ("material", "ai", "template")              # marked until the teacher edits or confirms the block (D-11)
SERVER_ONLY = ("gap", "outcomes")                    # the server writes these; a client keeps, moves or removes them
RIGHTS = ("own", "course", "third")                  # whose figure it is (D-24)

MAX_SECTIONS, MAX_BLOCKS, MAX_BYTES = 60, 500, 512 * 1024
TEXT_MAX, TITLE_MAX, CAPTION_MAX, CELL_MAX, FORMULA_MAX = 20000, 200, 300, 1000, 2000
TABLE_ROWS, TABLE_COLS = 30, 12
QUESTIONS_MAX, CRITERIA_MAX, LEVELS_MAX = 50, 20, 10
FIGURES_MAX = 40                                      # figure files a document holds (SA-C20)
LECTURE_WEEKS, GUIDE_WEEKS = 15, 19                   # what fits in 60 sections (4 a week; 3 a chapter and 3 more)
REVIEWERS_MAX, AUTHORS_MAX, META_MAX = 6, 10, 120
ID = re.compile(r"^[a-z0-9]{1,16}$", re.ASCII)
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
PHONE = re.compile(r"\+?\d[\d\s().-]{6,}\d")
DIFF_DETAIL = 4000                                    # a changed block's text is compared word by word up to this size
DIFF_BUDGET = 60000                                   # ... and up to this much text in one comparison (SA-C35)
GAP_TEXT = "materialda yoxdur: müəllim yazmalıdır"
_HEAD = re.compile(r"^(\s*)#", re.M)
_LATEX_CMD = re.compile(r"\\([A-Za-z]+)")

# ---------------------------------------------------------------- the three kinds' templates (decisions, section 2)
LAB = (("aim", "İşin məqsədi"), ("theory", "Qısa nəzəri məlumat"), ("equipment", "Avadanlıq və proqram təminatı"),
       ("safety", "Təhlükəsizlik texnikası qaydaları"), ("procedure", "İşin yerinə yetirilmə qaydası"),
       ("tables", "Ölçmə nəticələri cədvəlləri"), ("calculations", "Hesablamalar"), ("questions", "Nəzarət sualları"),
       ("report", "Hesabata tələblər"), ("assessment", "Qiymətləndirmə"))
LAB_REQUIRED = ("aim", "safety", "procedure", "assessment")
LECTURE = (("text", "Əsas mətn"), ("concepts", "Əsas anlayışlar"), ("selfcheck", "Özünüyoxlama sualları"))
GUIDE_FIXED = ("preface", "intro", "glossary")
REPORT_TEXT = ("Hesabat aşağıdakı ardıcıllıqla tərtib olunur:\n1. Titul vərəqi: işin nömrəsi və adı, tələbənin adı, qrupu, tarix.\n"
               "2. İşin məqsədi.\n3. Qısa nəzəri məlumat və istifadə olunan düsturlar.\n4. Qurğunun sxemi və ya istifadə olunan "
               "avadanlığın siyahısı.\n5. Ölçmə nəticələri cədvəli.\n6. Hesablamalar və ölçmə xətalarının qiymətləndirilməsi.\n"
               "7. Qrafiklər (lazım olduqda).\n8. Nəticə.")
TABLE_ROWS_TEMPLATE = [["№", "Ölçülən kəmiyyət", "Vahid", "Qiymət"], ["1", "", "", ""], ["2", "", "", ""], ["3", "", "", ""]]
RUBRIC_TEMPLATE = {"max_score": 10.0, "criteria": [
    {"title": "İşin yerinə yetirilməsi və ölçmələr", "text": "", "levels": [
        {"title": "Tam və düzgün", "points": 4.0, "text": ""}, {"title": "Qismən", "points": 2.0, "text": ""},
        {"title": "Yerinə yetirilməyib", "points": 0.0, "text": ""}]},
    {"title": "Hesablamalar və nəticələr", "text": "", "levels": [
        {"title": "Düzgün və əsaslandırılmış", "points": 3.0, "text": ""}, {"title": "Xətalarla", "points": 1.5, "text": ""},
        {"title": "Yoxdur", "points": 0.0, "text": ""}]},
    {"title": "Hesabatın tərtibi", "text": "", "levels": [
        {"title": "Tələblərə uyğun", "points": 1.0, "text": ""}, {"title": "Natamam", "points": 0.5, "text": ""},
        {"title": "Yoxdur", "points": 0.0, "text": ""}]},
    {"title": "Nəzarət suallarına cavab", "text": "", "levels": [
        {"title": "Hamısına düzgün", "points": 2.0, "text": ""}, {"title": "Qismən", "points": 1.0, "text": ""},
        {"title": "Cavab yoxdur", "points": 0.0, "text": ""}]}]}


def new_id(taken: set[str]) -> str:
    """A section's or block's id: never all digits (the router reads a path part of digits as a number, so «01287451»
    would reach a route as 1287451 and name no block)."""
    while True:
        x = secrets.token_hex(4)
        if x not in taken and not x.isdigit():
            taken.add(x)
            return x


def _block(taken: set[str], type_: str, origin: str, **content) -> dict:
    return {"id": new_id(taken), "type": type_, "origin": origin, "checked": False, "edited": False, **content}


def _section(taken: set[str], key: str | None, title: str, blocks: list | None = None, level: int = 1) -> dict:
    return {"id": new_id(taken), "key": key, "title": title, "level": level, "blocks": blocks or []}


def outcomes_of(syllabus: dict, weeks: list[int]) -> list[dict]:
    """The syllabus outcomes the weeks serve, code and text as published (D-5: never reworded); all of them when the weeks
    name none."""
    served = {o for p in syllabus.get("plan", []) if p.get("week") in weeks for o in p.get("outcomes", [])}
    return [{"id": o["id"], "text": o["text"]} for o in syllabus.get("outcomes", []) if not served or o["id"] in served]


def week_topics(syllabus: dict) -> dict[int, str]:
    return {p["week"]: p["topic"] for p in syllabus.get("plan", []) if isinstance(p, dict) and "week" in p}


def lab_weeks(syllabus: dict) -> list[int]:
    """F1: the weeks whose activity names a laboratory work: offered first, any week may be chosen."""
    return [p["week"] for p in syllabus.get("plan", []) if "laborator" in (p.get("activity") or "").lower()]


def _span(weeks: list[int]) -> str:
    return f"{weeks[0]}–{weeks[-1]}" if weeks == list(range(weeks[0], weeks[-1] + 1)) else ", ".join(map(str, weeks))


def default_title(kind: str, weeks: list[int], topics: dict[int, str], course_name: str, lab_no: int | None) -> str:
    if kind == "lab_work":
        out = f"Laboratoriya işi № {lab_no}. {topics.get(weeks[0], '')}"
    elif kind == "lecture_notes":
        out = f"Mühazirə konspekti. {topics.get(weeks[0], '')}" if len(weeks) == 1 else f"Mühazirə konspekti. Həftə {_span(weeks)}"
    else:
        out = f"{course_name}: metodik vəsait"
    return out.strip()[:TITLE_MAX]


def template(kind: str, weeks: list[int], syllabus: dict) -> dict:
    """The empty document of a kind (decisions, section 2): its sections, the syllabus outcomes as written (origin
    syllabus) and the template's own blocks (a measurement table, the report requirements, a rubric: marked until the
    teacher edits or confirms them). Nothing else: the draft (batch B) fills the sections from the materials."""
    taken: set[str] = set()
    topics = week_topics(syllabus)
    out: list[dict] = []
    if kind == "lab_work":
        for key, title in LAB:
            blocks = []
            if key == "aim":
                blocks = [_block(taken, "outcomes", "syllabus", items=outcomes_of(syllabus, weeks))]
            elif key == "tables":
                blocks = [_block(taken, "table", "template", caption="Ölçmə nəticələri", header=True,
                                 rows=[list(r) for r in TABLE_ROWS_TEMPLATE])]
            elif key == "report":
                blocks = [_block(taken, "text", "template", text=REPORT_TEXT)]
            elif key == "assessment":
                blocks = [_block(taken, "rubric", "template", **copy.deepcopy(RUBRIC_TEMPLATE))]
            out.append(_section(taken, key, title, blocks))
    elif kind == "lecture_notes":
        for w in weeks:
            out.append(_section(taken, f"w{w}", f"Mövzu {w}. {topics.get(w, '')}".strip()[:TITLE_MAX],
                                [_block(taken, "outcomes", "syllabus", items=outcomes_of(syllabus, [w]))]))
            out += [_section(taken, f"w{w}.{key}", title, level=2) for key, title in LECTURE]
    else:
        out.append(_section(taken, "preface", "Ön söz"))
        out.append(_section(taken, "intro", "Giriş", [_block(taken, "outcomes", "syllabus", items=outcomes_of(syllabus, weeks))]))
        for i, w in enumerate(weeks, 1):
            out.append(_section(taken, f"ch{w}", f"Fəsil {i}. {topics.get(w, '')}".strip()[:TITLE_MAX]))
            out.append(_section(taken, f"ch{w}.summary", "Xülasə", level=2))
            out.append(_section(taken, f"ch{w}.questions", "Suallar", level=2))
        out.append(_section(taken, "glossary", "Lüğət"))
    return {"sections": out}


def required(kind: str, weeks: list[int]) -> dict[str, str]:
    """The sections a submission needs, by key, and the name a missing one is listed with (decisions, section 2)."""
    if kind == "lab_work":
        names = dict(LAB)
        return {k: names[k] for k in LAB_REQUIRED}
    if kind == "lecture_notes":
        return {f"w{w}.text": f"Mövzu {w}: əsas mətn" for w in weeks}
    return {"intro": "Giriş"}


def create_input(body: dict, syllabus: dict) -> tuple[dict | None, dict | None]:
    """A new document's kind, weeks and lab number, checked against the published syllabus: (clean, None) or (None, why)."""
    kind = body.get("kind")
    if kind not in KINDS:
        return None, E("Sənədin növünü seçin")
    known = set(week_topics(syllabus))
    raw = body.get("weeks")
    if not isinstance(raw, list) or not raw or not all(isinstance(w, int) and not isinstance(w, bool) for w in raw):
        return None, E("Sillabusdan həftə seçin")
    weeks = sorted(set(raw))
    if any(w not in known for w in weeks):
        return None, E("Sillabusda belə həftə yoxdur")
    most = {"lab_work": 1, "lecture_notes": LECTURE_WEEKS, "guide": GUIDE_WEEKS}[kind]
    if len(weeks) > most:
        return None, (E("Laboratoriya işi bir həftəyə aiddir") if kind == "lab_work"
                      else E("Bir sənəddə ən çox {n} həftə ola bilər", n=most))
    lab_no = body.get("lab_no")
    if kind == "lab_work":
        if not isinstance(lab_no, int) or isinstance(lab_no, bool) or not 1 <= lab_no <= 99:
            return None, E("Laboratoriya işinin nömrəsi 1 ilə 99 arasında olmalıdır")
    else:
        lab_no = None
    return {"kind": kind, "weeks": weeks, "lab_no": lab_no}, None


# ---------------------------------------------------------------- a client's body, rebuilt from a whitelist (SA-C34)
class Refused(Exception):
    def __init__(self, message: dict, where: str):
        super().__init__(message)
        self.message, self.where = message, where


def _text(v, hi: int, where: str, hidden: re.Pattern, lo: int = 0) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise Refused(E("Yanlış dəyər: {field}", field=where), where)
    v = v.replace("\r\n", "\n").replace("\r", "\n").strip()
    if hidden.search(v):
        raise Refused(E("Mətndə gizli və ya istiqamət simvolu var"), where)
    if not lo <= len(v) <= hi:
        raise Refused(E("Mətnin uzunluğu {lo}–{hi} simvol olmalıdır", lo=lo, hi=hi) if lo else E("Mətn ən çox {n} simvol ola bilər", n=hi), where)
    return v


def points(x: float) -> str:
    """A number of points as Azerbaijani writes it: 4, 1,5."""
    return f"{x:g}".replace(".", ",")


def title_input(v, hidden: re.Pattern) -> str:
    return _text(v, TITLE_MAX, "title", hidden, lo=3)


def _num(v, lo: float, hi: float, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not lo <= v <= hi:
        raise Refused(E("Dəyər {lo} ilə {hi} arasında olmalıdır", lo=points(lo), hi=points(hi)), where)
    return round(float(v), 2)


def _list(v, hi: int, where: str) -> list:
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > hi:
        raise Refused(E("Siyahıda ən çox {n} element ola bilər", n=hi), where)
    return v


def _content(t: str, b: dict, w: str, hidden: re.Pattern, latex: frozenset) -> dict:
    """A block's content by its type, every value checked and nothing else kept."""
    if t == "text":
        return {"text": _text(b.get("text"), TEXT_MAX, f"{w}.text", hidden)}
    if t == "table":
        rows = _list(b.get("rows"), TABLE_ROWS, f"{w}.rows")
        if not rows:
            raise Refused(E("Cədvəldə ən azı bir sətir olmalıdır"), f"{w}.rows")
        cells = [[_text(x, CELL_MAX, f"{w}.rows.{i}.{j}", hidden) for j, x in enumerate(_list(r, TABLE_COLS, f"{w}.rows.{i}"))]
                 for i, r in enumerate(rows)]
        cols = max(1, *(len(r) for r in cells))
        return {"caption": _text(b.get("caption"), CAPTION_MAX, f"{w}.caption", hidden), "header": b.get("header") is True,
                "rows": [r + [""] * (cols - len(r)) for r in cells]}
    if t == "formula":
        tex = _text(b.get("tex"), FORMULA_MAX, f"{w}.tex", hidden)
        bad = sorted({m for m in _LATEX_CMD.findall(tex) if m not in latex})
        if bad:
            raise Refused(E("Düsturda icazə verilməyən əmr var: {cmd}", cmd=Lit("\\" + bad[0])), f"{w}.tex")
        return {"tex": tex, "caption": _text(b.get("caption"), CAPTION_MAX, f"{w}.caption", hidden)}
    if t == "figure":
        fid = b.get("file_id")
        if isinstance(fid, bool) or not isinstance(fid, int) or not 1 <= fid < 2 ** 62:
            raise Refused(E("Şəkil faylı seçilməyib"), f"{w}.file_id")
        rights = b.get("rights") or ""
        if rights not in ("", *RIGHTS):
            raise Refused(E("Yanlış dəyər: {field}", field=f"{w}.rights"), f"{w}.rights")
        return {"file_id": fid, "caption": _text(b.get("caption"), CAPTION_MAX, f"{w}.caption", hidden),
                "alt": _text(b.get("alt"), 500, f"{w}.alt", hidden), "rights": rights,
                "credit": _text(b.get("credit"), META_MAX, f"{w}.credit", hidden),
                "source": _text(b.get("source"), 500, f"{w}.source", hidden),
                "licence": _text(b.get("licence"), META_MAX, f"{w}.licence", hidden), "permission": b.get("permission") is True}
    if t == "questions":
        items = _list(b.get("items"), QUESTIONS_MAX, f"{w}.items")
        out = []
        for i, q in enumerate(items):
            if not isinstance(q, dict):
                raise Refused(E("Yanlış dəyər: {field}", field=f"{w}.items.{i}"), f"{w}.items.{i}")
            out.append({"text": _text(q.get("text"), CELL_MAX, f"{w}.items.{i}.text", hidden),
                        "answer": _text(q.get("answer"), FORMULA_MAX, f"{w}.items.{i}.answer", hidden)})
        return {"items": out}
    if t == "rubric":
        crits = []
        for i, cr in enumerate(_list(b.get("criteria"), CRITERIA_MAX, f"{w}.criteria")):
            cw = f"{w}.criteria.{i}"
            if not isinstance(cr, dict):
                raise Refused(E("Yanlış dəyər: {field}", field=cw), cw)
            levels = []
            for j, lv in enumerate(_list(cr.get("levels"), LEVELS_MAX, f"{cw}.levels")):
                lw = f"{cw}.levels.{j}"
                if not isinstance(lv, dict):
                    raise Refused(E("Yanlış dəyər: {field}", field=lw), lw)
                levels.append({"title": _text(lv.get("title"), TITLE_MAX, f"{lw}.title", hidden),
                               "points": _num(lv.get("points", 0), 0, 1000, f"{lw}.points"),
                               "text": _text(lv.get("text"), CELL_MAX, f"{lw}.text", hidden)})
            crits.append({"title": _text(cr.get("title"), TITLE_MAX, f"{cw}.title", hidden),
                          "text": _text(cr.get("text"), CELL_MAX, f"{cw}.text", hidden), "levels": levels})
        return {"max_score": _num(b.get("max_score", 10), 0.5, 1000, f"{w}.max_score"), "criteria": crits}
    raise Refused(E("Yanlış dəyər: {field}", field=f"{w}.type"), f"{w}.type")


def _own(block: dict) -> dict:
    """A stored block's content: everything but the server's own fields."""
    return {k: v for k, v in block.items() if k not in ("id", "type", "origin", "checked", "edited", "cite")}


def blocks_of(work: dict) -> dict[str, dict]:
    return {b["id"]: b for s in work.get("sections", []) for b in s.get("blocks", [])}


def merge(raw, stored: dict, hidden: re.Pattern, latex: frozenset, need: dict[str, str] | None = None) -> dict:
    """A client's sections as the server keeps them. ``stored``: the working copy the client edited. A block or section
    the stored copy has keeps its origin, citation, confirmation and key; ``edited`` turns on when its content changed; a
    gap may become text (that is writing it: the teacher's own block); any other change of type, a duplicate id or a new block of a type only the
    server writes is refused. A new section may take the key of a required one (``need``) the body no longer holds: a
    deleted mandatory section comes back this way; any other key is dropped. Raises Refused(message, where): ``where`` is the field's path in the body as sent."""
    if not isinstance(raw, list):
        raise Refused(E("Yanlış dəyər: {field}", field="sections"), "sections")
    if len(raw) > MAX_SECTIONS:
        raise Refused(E("Sənəddə ən çox {n} bölmə ola bilər", n=MAX_SECTIONS), "sections")
    old_blocks = blocks_of(stored)
    old_sections = {s["id"]: s for s in stored.get("sections", [])}
    taken = set(old_blocks) | set(old_sections)
    seen: set[str] = set()
    held = {old_sections[s["id"]]["key"] for s in raw if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"] in old_sections}
    sections, count = [], 0
    for i, s in enumerate(raw):
        sw = f"sections.{i}"
        if not isinstance(s, dict):
            raise Refused(E("Yanlış dəyər: {field}", field=sw), sw)
        sid = _id(s.get("id"), taken, seen, sw)
        level = s.get("level", 1)
        if level not in (1, 2) or isinstance(level, bool):
            raise Refused(E("Yanlış dəyər: {field}", field=f"{sw}.level"), f"{sw}.level")
        blocks = []
        for j, b in enumerate(_list(s.get("blocks"), MAX_BLOCKS, f"{sw}.blocks")):
            bw = f"{sw}.blocks.{j}"
            if not isinstance(b, dict):
                raise Refused(E("Yanlış dəyər: {field}", field=bw), bw)
            blocks.append(_merge_block(b, old_blocks, taken, seen, bw, hidden, latex))
        count += len(blocks)
        if count > MAX_BLOCKS:
            raise Refused(E("Sənəddə ən çox {n} blok ola bilər", n=MAX_BLOCKS), f"{sw}.blocks")
        old = old_sections.get(sid)
        key = old["key"] if old else s.get("key")
        if not old:
            key = key if isinstance(key, str) and key in (need or {}) and key not in held else None
            held.add(key)
        sections.append({"id": sid, "key": key,
                         "title": _text(s.get("title"), TITLE_MAX, f"{sw}.title", hidden, lo=1), "level": level, "blocks": blocks})
    out = {"sections": sections}
    if size(out) > MAX_BYTES:
        raise Refused(E("Sənəd çox böyükdür (maks. {n} KB)", n=MAX_BYTES // 1024), "sections")
    return out


def _id(v, taken: set[str], seen: set[str], where: str) -> str:
    """A client's id: kept when well-formed (a new block may bring the id its page gave it), a fresh one when absent."""
    if v is None:
        x = new_id(taken)
    elif isinstance(v, str) and ID.fullmatch(v) and (v in taken or not v.isdigit()):    # a new one never all digits (new_id)
        x = v
    else:
        raise Refused(E("Yanlış dəyər: {field}", field=f"{where}.id"), f"{where}.id")
    if x in seen:
        raise Refused(E("Təkrarlanan id: {id}", id=Lit(x)), f"{where}.id")
    seen.add(x)
    return x


def _merge_block(b: dict, old_blocks: dict, taken: set[str], seen: set[str], w: str, hidden, latex) -> dict:
    bid = _id(b.get("id"), taken, seen, w)
    t = b.get("type")
    old = old_blocks.get(bid)
    if t not in TYPES:
        raise Refused(E("Yanlış dəyər: {field}", field=f"{w}.type"), f"{w}.type")
    if old is None:
        if t in SERVER_ONLY:
            raise Refused(E("Bu bloku yalnız sistem yaradır"), f"{w}.type")
        return {"id": bid, "type": t, "origin": "teacher", "checked": False, "edited": False, **_content(t, b, w, hidden, latex)}
    if t != old["type"] and not (old["type"] == "gap" and t == "text"):
        raise Refused(E("Blokun növü dəyişdirilə bilməz"), f"{w}.type")
    if t != old["type"]:                   # nothing of the material is in a gap: the head must not read it as «from the material»
        return {"id": bid, "type": t, "origin": "teacher", "checked": False, "edited": False, **_content(t, b, w, hidden, latex)}
    content = _own(old) if t in SERVER_ONLY else _content(t, b, w, hidden, latex)
    out = {"id": bid, "type": t, "origin": old["origin"], "checked": bool(old.get("checked")),
           "edited": bool(old.get("edited")) or content != _own(old)}
    if old.get("cite"):
        out["cite"] = old["cite"]
    return out | content


def figure_ids(work: dict) -> list[int]:
    return list(dict.fromkeys(b["file_id"] for b in blocks_of(work).values() if b["type"] == "figure"))


def confirm(work: dict, bid: str) -> dict | None:
    """The working copy with a marked block confirmed («Təsdiq edirəm», D-11); None when there is no such marked block."""
    b = blocks_of(work).get(bid)
    if not b or b["origin"] not in MARKED or b["type"] in SERVER_ONLY:
        return None
    b["checked"] = True
    return work


def marked(b: dict) -> bool:
    """Still carries its origin's mark: written by the engine, a model or the template and neither edited nor confirmed."""
    return b["origin"] in MARKED and not b.get("checked") and not b.get("edited")


def size(work: dict) -> int:
    return len(canonical(work).encode("utf-8"))


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(data: dict, meta: dict) -> str:
    """SHA-256 of a version's text and title page (SA-C12)."""
    return hashlib.sha256(canonical({"data": data, "meta": meta}).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- the title page (SA-C08)
def meta_input(body: dict, hidden: re.Pattern) -> dict:
    """The title page's fields from a client: raises Refused. ``authors`` are user ids the service checks."""
    title = _text(body.get("title"), TITLE_MAX, "title", hidden, lo=3)
    authors = _list(body.get("authors"), AUTHORS_MAX, "authors")
    if not all(isinstance(a, int) and not isinstance(a, bool) and a > 0 for a in authors):
        raise Refused(E("Yanlış dəyər: {field}", field="authors"), "authors")
    reviewers = []
    for i, r in enumerate(_list(body.get("reviewers"), REVIEWERS_MAX, "reviewers")):
        if not isinstance(r, dict):
            raise Refused(E("Yanlış dəyər: {field}", field=f"reviewers.{i}"), f"reviewers.{i}")
        x = {k: _text(r.get(k), META_MAX, f"reviewers.{i}.{k}", hidden, lo=3 if k == "name" else 0) for k in ("name", "degree", "place")}
        if any(EMAIL.search(v) or PHONE.search(v) for v in x.values()):
            raise Refused(E("Rəyçi sahələrinə e-poçt və ya telefon yazılmır"), f"reviewers.{i}")
        reviewers.append(x)
    year = body.get("year")
    if year is not None and (isinstance(year, bool) or not isinstance(year, int) or not 2000 <= year <= 2100):
        raise Refused(E("Yanlış dəyər: {field}", field="year"), "year")
    return {"title": title, "authors": list(dict.fromkeys(authors)), "reviewers": reviewers,
            "city": _text(body.get("city"), 80, "city", hidden), "year": year}


# ---------------------------------------------------------------- the gate (decisions, section 4; batch C adds warnings)
def _item(code: str, where: str, text: dict, level: str = "block", **more) -> dict:
    return {"id": code, "level": level, "where": where, "text": text, **more}


def _lost(kind: str, key: str, name: str, work: dict) -> dict:
    """What puts a deleted required section back («Bölməni qaytar»): its key, its template title and level, and the
    section it goes after (None: first)."""
    lab = [k for k, _ in LAB]
    before = lab[:lab.index(key)] if kind == "lab_work" else [key.split(".")[0]] if kind == "lecture_notes" else ["preface"]
    after = [s["id"] for s in work.get("sections", []) if s.get("key") in before]
    tail = key.split(".")[-1]
    return {"key": key, "title": dict(LECTURE)[tail] if kind == "lecture_notes" else name, "level": 2 if "." in key else 1,
            "after": after[-1] if after else None}


def _filled(b: dict) -> bool:
    if b["type"] in SERVER_ONLY:
        return False
    if b["type"] == "text":
        return bool(b["text"])
    if b["type"] == "table":
        return any(c for r in b["rows"] for c in r)
    if b["type"] == "formula":
        return bool(b["tex"])
    if b["type"] in ("questions",):
        return any(q["text"] for q in b["items"])
    return True


def rubric_problem(b: dict) -> dict | None:
    """The classwork rule (its domain.rubric_input): each criterion named with named levels, the highest levels adding up
    to the maximum."""
    crits = b.get("criteria") or []
    if not crits or any(not c["title"] or not c["levels"] or any(not lv["title"] for lv in c["levels"]) for c in crits):
        return E("Rubrikanın hər meyarının və səviyyəsinin adı olmalıdır")
    total = round(sum(max(lv["points"] for lv in c["levels"]) for c in crits), 2)
    if abs(total - b["max_score"]) > 0.005:
        return E("Meyarların ən yüksək səviyyələrinin cəmi ({sum}) maksimum bala ({max}) bərabər olmalıdır", sum=total, max=b["max_score"])
    return None


def gate(kind: str, work: dict, need: dict[str, str]) -> list[dict]:
    """What stops a submission, an approval and a publication of this text (D-11, decisions section 4): a gap, a marked
    block, a required section missing or empty, a figure without its name, alt text or source, a lab work's rubric. Each
    item's ``where`` names the section or the block by id."""
    items: list[dict] = []
    keys = {s["key"]: s for s in work.get("sections", []) if s.get("key")}
    nums = numbers(work)
    for key, name in need.items():
        s = keys.get(key)
        if s is None:
            items.append(_item("missing", "sections", E("Məcburi bölmə yoxdur: {name}", name=Lit(name)), section=_lost(kind, key, name, work)))
        elif not any(_filled(b) or b["type"] == "gap" for b in s["blocks"]):      # a gap is listed as itself
            items.append(_item("empty", f"sections.{s['id']}", E("Məcburi bölmə boşdur: {name}", name=Lit(s["title"]))))
    if kind == "guide" and not any(s["level"] == 1 and s.get("key") not in GUIDE_FIXED and any(_filled(b) for b in s["blocks"])
                                   for s in work.get("sections", [])):
        items.append(_item("no_chapter", "sections", E("Vəsaitdə ən azı bir dolu fəsil olmalıdır")))
    for s in work.get("sections", []):
        for b in s["blocks"]:
            where = f"sections.{s['id']}.blocks.{b['id']}"
            at = {"no": nums[s["id"]], "title": Lit(s["title"])}
            if b["type"] == "gap":
                items.append(_item("gap", where, E("{no}. {title}: materialda yoxdur, müəllim yazmalıdır", **at)))
            elif marked(b):
                items.append(_item("marked", where, E("{no}. {title}: avtomatik yazılmış blok təsdiqlənməyib", **at)))
            if b["type"] == "figure" and (not b["caption"] or not b["alt"] or not b["rights"] or b["rights"] == "third" and not (
                    b["credit"] and b["source"] and b["licence"] and b["permission"])):
                items.append(_item("figure", where, E("Şəklin adı, alt mətni və mənbəyi yazılmalıdır")))
    if kind == "lab_work":
        rubrics = [(s, b) for s in work.get("sections", []) if s.get("key") == "assessment" for b in s["blocks"] if b["type"] == "rubric"]
        if not rubrics:
            items.append(_item("rubric", "sections", E("Qiymətləndirmə bölməsində rubrika olmalıdır")))
        for s, b in rubrics:
            if (p := rubric_problem(b)) is not None:
                items.append(_item("rubric", f"sections.{s['id']}.blocks.{b['id']}", p))
    return items


# ---------------------------------------------------------------- comparing two versions (SA-C35)
def diff(a: dict, b: dict) -> list[dict]:
    """Section by section (by id, in ``b``'s order, then those only ``a`` has), block by block: added, removed, changed,
    moved or same. A block added, removed or changed, its content as text (``_as_text``), up to DIFF_DETAIL characters a side and within DIFF_BUDGET in
    all, comes with its word-level changes; a bigger one only says what happened to it."""
    sa, sb = {s["id"]: s for s in a.get("sections", [])}, {s["id"]: s for s in b.get("sections", [])}
    ba, bb = blocks_of(a), blocks_of(b)
    home_a = {x["id"]: s["id"] for s in a.get("sections", []) for x in s["blocks"]}
    budget = [DIFF_BUDGET]
    out = []
    for s in b.get("sections", []):
        old = sa.get(s["id"])
        blocks = []
        for x in s["blocks"]:
            y = ba.get(x["id"])
            if y is None:
                blocks.append({"id": x["id"], "type": x["type"], "status": "added", **_detail(None, x, budget)})
            else:
                same = _own(x) == _own(y) and x["type"] == y["type"]
                blocks.append({"id": x["id"], "type": x["type"], "status": "same" if same and home_a[x["id"]] == s["id"]
                               else "moved" if same else "changed", **({} if same else _detail(y, x, budget))})
        if old:
            blocks += [{"id": x["id"], "type": x["type"], "status": "removed", **_detail(x, None, budget)} for x in old["blocks"] if x["id"] not in bb]
        status = "added" if old is None else "changed" if (old["title"], old["level"]) != (s["title"], s["level"]) or any(
            x["status"] != "same" for x in blocks) else "same"
        out.append({"id": s["id"], "title": s["title"], "status": status, **({"before": old["title"]} if old and old["title"] != s["title"] else {}),
                    "blocks": blocks})
    for s in a.get("sections", []):
        if s["id"] not in sb:
            out.append({"id": s["id"], "title": s["title"], "status": "removed", "blocks": []})
    return out


def _as_text(b: dict | None) -> str:
    """A block of any type as the comparison shows it: its content in lines."""
    if b is None:
        return ""
    t = b["type"]
    if t == "formula":
        out = [b["tex"], b["caption"]]
    elif t == "table":
        out = [b["caption"], *(" | ".join(r) for r in b["rows"])]
    elif t == "figure":
        out = [f"#{b['file_id']}", b["caption"], b["alt"], b["credit"], b["source"], b["licence"]]
    elif t == "questions":
        out = [x for i, q in enumerate(b["items"], 1) for x in (f"{i}. {q['text']}", q["answer"])]
    elif t == "rubric":
        out = [points(b["max_score"])]
        for i, c in enumerate(b["criteria"], 1):
            out += [f"{i}. {c['title']}", c["text"], *(f"- {lv['title']}: {points(lv['points'])} {lv['text']}" for lv in c["levels"])]
    elif t == "outcomes":
        out = [f"{o['id']} {o['text']}" for o in b["items"]]
    else:
        out = [b.get("text", "")]
    return "\n".join(x.strip() for x in out if x and x.strip())


def _detail(old: dict | None, new: dict | None, budget: list[int]) -> dict:
    x, y = _as_text(old), _as_text(new)
    if len(x) > DIFF_DETAIL or len(y) > DIFF_DETAIL or len(x) + len(y) > budget[0]:
        return {}
    budget[0] -= len(x) + len(y)
    wa, wb = x.split(" "), y.split(" ")
    parts = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
        if op == "equal":
            parts.append({"op": "same", "text": " ".join(wa[i1:i2])})
        else:
            if i2 > i1:
                parts.append({"op": "del", "text": " ".join(wa[i1:i2])})
            if j2 > j1:
                parts.append({"op": "add", "text": " ".join(wb[j1:j2])})
    return {"parts": [p for p in parts if p["text"]]}


# ---------------------------------------------------------------- numbering, Markdown, references
def numbers(work: dict) -> dict[str, str]:
    """A section's number in print and in the material: 1, 2, 2.1, 2.2, 3."""
    out, top, sub = {}, 0, 0
    for s in work.get("sections", []):
        if s["level"] == 1 or top == 0:
            top, sub = top + 1, 0
            out[s["id"]] = str(top)
        else:
            sub += 1
            out[s["id"]] = f"{top}.{sub}"
    return out


def _safe(text: str) -> str:
    """A block's text in Markdown: a line opening with # stays text (SA-C23): only the server's headings open sections."""
    return _HEAD.sub(r"\1\\#", "\n".join(text.splitlines()))        # every break the chunker cuts lines at (U+2028 too)


def _cell(text: str) -> str:
    return _safe(" ".join(text.split())).replace("|", "\\|")


def to_markdown(title: str, work: dict) -> str:
    """The document as a course material: ``# title``, then ``## n. section`` for every section, then its blocks. Gaps,
    notes and marks never go in (the material is what a student reads)."""
    nums = numbers(work)
    lines = [f"# {' '.join(title.split())}", ""]
    tables = figures = formulas = 0
    for s in work.get("sections", []):
        lines += [f"## {nums[s['id']]}. {' '.join(s['title'].split())}", ""]
        for b in s["blocks"]:
            t = b["type"]
            if t == "text" and b["text"]:
                lines += [_safe(b["text"]), ""]
            elif t == "outcomes":
                lines += [f"- {_cell(o['text'])} ({o['id']})" for o in b["items"]] + [""]      # never «Code — text»: that is a term's line
            elif t == "table":
                tables += 1
                rows = b["rows"]
                lines += [_safe(f"Cədvəl {tables}. {b['caption']}".strip()), ""]
                head = rows[0] if b["header"] else [""] * len(rows[0])
                body = rows[1:] if b["header"] else rows
                lines += ["| " + " | ".join(_cell(c) for c in head) + " |", "|" + "---|" * len(head)]
                lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in body] + [""]
            elif t == "formula" and b["tex"]:
                formulas += 1
                lines += [f"$$ {' '.join(b['tex'].split())} $$ ({formulas})", ""]
            elif t == "figure":
                figures += 1
                lines += [_safe(f"Şəkil {figures}. {b['caption']}".strip()), ""]
            elif t == "questions":
                lines += [f"{i}. {_cell(q['text'])}" for i, q in enumerate(b["items"], 1) if q["text"]] + [""]
            elif t == "rubric":
                lines += [f"- {_cell(c['title'])}: {points(max((lv['points'] for lv in c['levels']), default=0))}" for c in b["criteria"]] + [""]
    return "\n".join(lines).rstrip() + "\n"


def cited(work: dict) -> list[str]:
    """The course materials the document's blocks cite, in the order of their first citation."""
    return list(dict.fromkeys(b["cite"]["material"] for b in blocks_of(work).values() if isinstance(b.get("cite"), dict) and b["cite"].get("material")))


def references(literature: list[dict], work: dict) -> list[dict]:
    """D-34: the numbered list: the syllabus's main literature, its additional literature (as the syllabus writes them),
    then the course materials the document cites. [{n, kind: main|extra|material, text}]"""
    out = [(x["kind"], x["title"]) for k in ("main", "extra") for x in literature if x.get("kind") == k]
    out += [("material", m) for m in cited(work)]
    return [{"n": i, "kind": k, "text": t} for i, (k, t) in enumerate(out, 1)]



# ---------------------------------------------------------------- warnings (C-29: none of them stops a submission)
def warnings(kind: str, work: dict, outcomes: list[dict], reviewers: list, syllabus_changed: bool, alive: set[int],
             open_notes: int) -> list[dict]:
    """What the teacher should look at, never a block (decisions, section 4): a newer syllabus published since the
    document was made (D-5); a citation whose passage is no longer in the course's source set (its material replaced or
    removed; or copied from another course, F20); a syllabus outcome of the document's weeks in no outcomes block; a guide
    with fewer than two reviewers (D-30); open review notes. ``alive``: the cited passages still in the source set."""
    items: list[dict] = []
    if syllabus_changed:
        items.append(_item("syllabus", "meta", E("Fənnin sillabusunun yeni versiyası dərc olunub: sənədi ona görə yoxlayın"), "warning"))
    for s in work.get("sections", []):
        for b in s["blocks"]:
            c = b.get("cite")
            if not isinstance(c, dict) or not c.get("material"):
                continue
            where = f"sections.{s['id']}.blocks.{b['id']}"
            if c.get("chunk_id") is None:
                items.append(_item("copied", where, E("Mənbə bu fəndə tapılmadı: köçürülmüş mətni yoxlayın"), "warning"))
            elif c["chunk_id"] not in alive:
                items.append(_item("source", where, E("İstinad olunan material əvəz olunub və ya silinib: mənbəni yoxlayın"), "warning"))
    present = {o["id"] for b in blocks_of(work).values() if b["type"] == "outcomes" for o in b.get("items", [])}
    missing = [o["id"] for o in outcomes if o["id"] not in present]
    if missing:
        items.append(_item("outcome", "sections", E("Sillabusun bu nəticələri heç bir bölmədə yoxdur: {codes}", codes=Lit(", ".join(missing))),
                           "warning"))
    if kind == "guide" and len(reviewers) < 2:
        items.append(_item("reviewers", "meta.reviewers", E("Metodik vəsaitin adətən ən azı iki rəyçisi olur"), "warning"))
    if open_notes:
        items.append(_item("notes", "notes", E("Həll olunmamış rəy qeydləri var: {n}", n=open_notes), "warning"))
    return items


def cited_chunks(work: dict) -> list[int]:
    """The passages the document's blocks cite, in the order of their first citation."""
    return list(dict.fromkeys(b["cite"]["chunk_id"] for b in blocks_of(work).values()
                              if isinstance(b.get("cite"), dict) and isinstance(b["cite"].get("chunk_id"), int)))


# ---------------------------------------------------------------- an earlier document copied (C-28, D-7, F20)
def _moved(title: str, key: str, old: int, new: int, topics: tuple[dict, dict]) -> str:
    """A week's section title on another week: «Mövzu 3. …» becomes «Mövzu 5. …», and a topic written as the earlier
    syllabus had it becomes the new one's; the teacher's own words stay."""
    was, now = topics[0].get(old, ""), topics[1].get(new, "")
    if key.startswith("w"):
        title = re.sub(r"^(Mövzu )(\d+)(?=\.)", lambda m: f"{m[1]}{new if int(m[2]) == old else m[2]}", title)
    if was and title.endswith(was):
        title = title.removesuffix(was) + now
    return title.strip()[:TITLE_MAX]


def copied(work: dict, syllabus: dict, weeks: list[int], old_weeks: list[int], old_syllabus: dict) -> dict:
    """An earlier document's text as a new course's draft: a citation keeps its material and section as text, never its
    passage (another course's), and its block is marked again until the teacher confirms it; an outcomes block holds the
    new syllabus's outcomes of its section's weeks, as written. The n-th earlier week becomes the n-th new one: a
    lecture's and a chapter's sections take its key and name (Refused when the numbers of weeks differ)."""
    if len(weeks) != len(old_weeks):
        raise Refused(E("Həftələrin sayı əvvəlki sənəddəki kimi olmalıdır: {n}", n=len(old_weeks)), "weeks")
    to = dict(zip(old_weeks, weeks, strict=True))
    topics = (week_topics(old_syllabus), week_topics(syllabus))
    out = copy.deepcopy(work)
    for s in out.get("sections", []):
        m = re.match(r"^(w|ch)(\d+)(.*)$", s.get("key") or "")
        if m and (old := int(m.group(2))) in to:
            s["key"] = f"{m.group(1)}{to[old]}{m.group(3)}"
            if not m.group(3):
                s["title"] = _moved(s["title"], s["key"], old, to[old], topics)
        for b in s["blocks"]:
            if isinstance(b.get("cite"), dict):
                b["cite"] = {**b["cite"], "chunk_id": None}
                b["checked"] = b["edited"] = False
            if b["type"] == "outcomes":
                b["items"] = outcomes_of(syllabus, section_weeks(s, weeks))
    return out


def adopted(work: dict, syllabus: dict, weeks: list[int]) -> dict:
    """The working copy on a newer published syllabus («Yeni sillabusa uyğunlaşdır»): every outcomes block refilled as the
    syllabus writes them; the teacher's text stays."""
    for s in work["sections"]:
        for b in s["blocks"]:
            if b["type"] == "outcomes":
                b["items"] = outcomes_of(syllabus, section_weeks(s, weeks))
    return work


# ---------------------------------------------------------------- a lab work's rubric for an assignment (C-26, F14)
def _top(levels: list[dict]) -> int:
    return max(range(len(levels)), key=lambda i: levels[i]["points"])


def scaled_rubric(b: dict, maximum: float) -> dict:
    """{criteria} of a rubric block for an assignment of ``maximum`` points: each level's points times maximum over the
    block's own maximum, to the hundredth; the rounding's remainder goes to the top level of the criterion with the most
    points, so the top levels add up to the maximum exactly (classwork's rule)."""
    k = maximum / b["max_score"]
    crits = [{"title": c["title"], "text": c["text"], "levels": [{"title": lv["title"], "points": round(lv["points"] * k, 2), "text": lv["text"]}
                                                                 for lv in c["levels"]]} for c in b["criteria"]]
    tops = [_top(c["levels"]) for c in crits]
    rest = round(maximum - sum(c["levels"][t]["points"] for c, t in zip(crits, tops, strict=True)), 2)
    if rest and crits:
        i = max(range(len(crits)), key=lambda i: crits[i]["levels"][tops[i]]["points"])
        top = crits[i]["levels"][tops[i]]
        top["points"] = round(top["points"] + rest, 2)
    return {"criteria": crits}


# ---------------------------------------------------------------- drafting (batch B: C-11, C-13)
NO_DRAFT = ("aim", "tables", "report", "assessment", "preface", "intro")   # the syllabus's, the template's or the author's own
SAFETY_WORDS = ("tehlukesiz", "safety", "безопасн")                     # SA-C14, letters folded
DRAFT_BLOCKS = 12                    # blocks a draft writes into one section
_FOLD = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ş": "s", "ç": "c", "ğ": "g", "İ": "i", "I": "i"})
_URLISH = re.compile(r"://|\bwww\.|\]\(|!\[|[<>]|[^\s@\[\]()]+@[^\s@\[\]()]+\.[A-Za-z]{2,}")
_CITES = re.compile(r"\s*\[(\d{1,3})\]")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_BEFORE_MARK = re.compile(r"\s+([.!?,;:])")
_LIST_MARK = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")
SUPPORT = 0.6                        # a model's sentence: this share of its concepts in the passage it cites (F3)


def fold(text: str) -> str:
    return (text or "").translate(_FOLD).lower().translate(_FOLD)


def is_safety(section: dict) -> bool:
    """SA-C14: the safety section by its key, or any section whose title names safety (az/en/ru): only a material's own
    safety passage or a gap fills it, never a model."""
    return section.get("key") == "safety" or any(w in fold(section.get("title") or "") for w in SAFETY_WORDS)


def draft_mode(section: dict) -> str | None:
    """How a draft fills a section, or None when it does not: text, equipment, procedure, calculations, questions,
    concepts, summary, glossary, safety or custom (a section the teacher added: searched by its title)."""
    if is_safety(section):
        return "safety"
    key = section.get("key")
    if key is None:
        return "custom"
    tail = key.split(".")[-1]
    if key in NO_DRAFT or re.fullmatch(r"w\d+", key):
        return None
    if re.fullmatch(r"ch\d+", key) or key == "theory" or tail == "text":
        return "text"
    return {"equipment": "equipment", "procedure": "procedure", "calculations": "calculations", "questions": "questions",
            "selfcheck": "questions", "concepts": "concepts", "summary": "summary", "glossary": "glossary"}.get(tail)


def template_name(section: dict) -> str:
    """A section's name as its kind's template writes it (SA-C26: a title the teacher typed never goes to a model)."""
    key = section.get("key") or ""
    tail = key.split(".")[-1]
    if key in dict(LAB):
        return dict(LAB)[key]
    if re.fullmatch(r"w\d+\.\w+", key) and tail in dict(LECTURE):
        return dict(LECTURE)[tail]
    if re.fullmatch(r"ch\d+", key):
        return "Fəsil"
    return {"summary": "Xülasə", "questions": "Suallar", "glossary": "Lüğət"}.get(tail, "Əlavə bölmə")


def section_weeks(section: dict, weeks: list[int]) -> list[int]:
    """The syllabus weeks a section is about: a lecture's or a chapter's own week, else the document's."""
    m = re.match(r"^(?:w|ch)(\d+)", section.get("key") or "")
    return [int(m.group(1))] if m and int(m.group(1)) in weeks else list(weeks)


def redrafted(block: dict) -> bool:
    """A block a new draft replaces: a gap, or one the engine or a model wrote that nobody edited or confirmed. A
    teacher's, an edited, a confirmed, the syllabus's and the template's blocks stay where they are (C-11)."""
    return block["type"] == "gap" or (block["origin"] in ("material", "ai") and marked(block))


def fits(block: dict, hidden: re.Pattern, latex: frozenset) -> bool:
    """Whether a block the server writes would pass the client's own check on the next save."""
    try:
        _content(block["type"], block, "b", hidden, latex)
    except Refused:
        return False
    return True


def put_section(work: dict, sid: str, blocks: list[dict]) -> tuple[dict, int]:
    """The working copy with a section's replaceable blocks dropped and ``blocks`` added below the ones that stay; and
    how many blocks it now has in all. ``work`` is changed in place and returned."""
    total = 0
    for s in work["sections"]:
        if s["id"] == sid:
            s["blocks"] = [b for b in s["blocks"] if not redrafted(b)] + blocks
        total += len(s["blocks"])
    return work, total


def taken_ids(work: dict) -> set[str]:
    return set(blocks_of(work)) | {s["id"] for s in work.get("sections", [])}


def block(taken: set[str], type_: str, origin: str, cite: dict | None = None, **content) -> dict:
    out = _block(taken, type_, origin, **content)
    if cite:
        out["cite"] = cite
    return out


def gap(taken: set[str]) -> dict:
    """D-12: the honest answer of a section the material says nothing about."""
    return _block(taken, "gap", "material", text=GAP_TEXT)


def numbers_of(text: str) -> set[str]:
    return {n.replace(",", ".") for n in _NUMBER.findall(text or "")}


def strict(text: str, sources: list[str], keys) -> tuple[list[tuple[str, int]] | None, str | None]:
    """A model's section after ``check_output`` (F3, SA-C25), stricter: no link, address, image, HTML or e-mail; every
    sentence carries a citation of a passage that was sent; at least SUPPORT of its concepts (``keys``) and every number
    it states are in the passages it cites. ([(sentence without its citations, the first passage it cites)], None) or
    (None, why)."""
    if _URLISH.search(text):
        return None, "link"
    out: list[tuple[str, int]] = []
    for raw in _SENTENCE.split(text):
        s = _LIST_MARK.sub("", raw.strip())
        if not s:
            continue
        cites = [int(n) for n in _CITES.findall(s)]
        if not cites or any(not 1 <= n <= len(sources) for n in cites):
            return None, "citation"
        bare = _BEFORE_MARK.sub(r"\1", " ".join(_CITES.sub(" ", s).split()))
        if not bare or bare.startswith("#"):
            return None, "citation"
        cited = "\n".join(sources[n - 1] for n in dict.fromkeys(cites))
        if not numbers_of(bare) <= numbers_of(cited):
            return None, "number"
        ks = keys(bare)
        if ks and len(ks & keys(cited)) < SUPPORT * len(ks):
            return None, "support"
        out.append((bare, cites[0]))
    return (out, None) if out else (None, "citation")
