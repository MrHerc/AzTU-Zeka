"""The syllabus assistant's first draft (2026-12-04): Azerbaijani syllabus content built from the course's own data,
not UI text (the generated sentences are data the teacher edits, like a lecture's text)."""
from __future__ import annotations

import re

from . import engine, refs
from ..core import tenant
from ..modules.syllabus.domain import VERBS
from .store import iso, now, row, rows, setting


# ---------------------------------------------------------------- syllabus assistant
# Offline, from the course's own data only (lecture materials, the registry, Forma №3, the timetable, the university's
# settings); a field with no source stays empty for the teacher. Sources: Anderson & Krathwohl (eds), A Taxonomy for
# Learning, Teaching, and Assessing (Longman, 2001), pp. 67-68 (one measurable verb per outcome, by level); Biggs & Tang,
# Teaching for Quality Learning at University (constructive alignment: every outcome taught and assessed); ABET Criteria
# 3 and 5 and ENAEE EUR-ACE (measurable outcomes mapped to topics and assessment); EQF, Council Recommendation 2017/C
# 189/03; Cabinet of Ministers resolution no. 348 of 24.12.2013 (credit system: the attendance limit, hours per credit and
# the 15-week term are tenant settings, not constants, since the clause was not verified).
_FOLD = str.maketrans("əöüşçğı", "eouscgi", "\u0307")
PREFIX = re.compile(r"^\s*(Mühazirə|Mövzu|Dərs|Lecture|Topic|Lesson|Unit|Лекция|Тема)\s*\d+\s*[.:—–-]?\s*", re.I)

# chunk headings that are a lecture's scaffolding, not a week's topic (matched folded, by start)
NOT_TOPICS = ("giriş", "əsas anlayışlar", "key vocabulary", "xülasə", "summary", "lecture summary", "nəticə", "yoxlama sualları",
              "özünüyoxlama", "tipik səhvlər", "nümunə", "məsələ nümunəsi", "misal", "məsələlər", "tapşırıqlar", "exercises", "example",
              "ədəbiyyat", "mündəricat", "təkrar", "tətbiq sahələri", "tətbiqlər", "ümumi məlumat", "təriflər", "terminlər", "təsvir")

# Bloom level -> verbs: the syllabus module's list, which its checks read too (C15)
LEVELS = ("understand", "apply", "analyze", "evaluate", "create")
# verb -> {kind of lecture: its sentence}, built on the lecture's title ({t}) alone and ending on the verb: one verb per
# outcome, no formula or glossary-term frame (S13). A lecture's kind: "formula" (it gives formulas), "code" (program
# code), "lang" (a language course's unit), "text" (none of these); "*" is any kind. A verb with no sentence for the
# lecture's kind is skipped for the next verb of the level.
FRAMES: dict[str, dict[str, str]] = {
    "izah edir": {"*": "{t} mövzusunu izah edir"},
    "şərh edir": {"*": "{t} mövzusunu şərh edir"},
    "xülasə edir": {"*": "{t} mövzusunu xülasə edir"},
    "tətbiq edir": {"text": "{t} üzrə qaydaları tapşırıqlarda tətbiq edir"},
    "həll edir": {"formula": "{t} üzrə məsələləri həll edir"},
    "hesablayır": {"formula": "{t} üzrə kəmiyyətləri hesablayır"},
    "istifadə edir": {"lang": "{t} mövzusunun ifadələrindən texniki mətndə istifadə edir"},
    "ölçür": {"formula": "{t} üzrə kəmiyyətləri laboratoriyada ölçür"},
    "modelləşdirir": {"code": "{t} üzrə məsələni proqram kodu ilə modelləşdirir"},
    "proqramlaşdırır": {"code": "{t} üzrə tapşırıqları proqramlaşdırır"},
    "təhlil edir": {"formula": "{t} üzrə hesablamaların nəticələrini təhlil edir", "code": "{t} üzrə proqramın işini addım-addım təhlil edir"},
    "ayırd edir": {"lang": "{t} mövzusunun oxşar ifadələrini bir-birindən ayırd edir"},
    "araşdırır": {"formula": "{t} üzrə bir kəmiyyətin dəyişməsinin nəticəyə təsirini araşdırır"},
    "diaqnostika edir": {"code": "{t} üzrə proqram kodundakı səhvləri diaqnostika edir"},
    "yoxlayır": {"formula": "{t} üzrə alınan nəticələri yoxlayır", "code": "{t} üzrə proqramın nəticələrini test nümunələri ilə yoxlayır",
                 "lang": "{t} mövzusu üzrə texniki mətnin dil düzgünlüyünü yoxlayır", "text": "{t} üzrə tapşırıqların qaydalara uyğunluğunu yoxlayır"},
    "qiymətləndirir": {"formula": "{t} üzrə alınan nəticələrin dəqiqliyini qiymətləndirir"},
    "əsaslandırır": {"formula": "{t} üzrə məsələnin həll ardıcıllığını əsaslandırır"}}
LAB_REPORT = "Laboratoriya işlərinin nəticələrini hesabat şəklində tərtib edir"
PRACTICE = "məsələ həlli"
REVIEW = "Yekun təkrar"
UNIT_OF = {"Mühazirə": "lecture", "Məşğələ": "seminar", "Seminar": "seminar", "Laboratoriya": "lab"}
SESSION = {"lecture": "Mühazirə", "seminar": "Məşğələ"}
QUOTED = re.compile(r"[“«\"]([^”»\"\n]{2,30})[”»\"]")


def fold(s: str) -> str:
    return engine.az_lower(s).translate(_FOLD)


_NOT = tuple(fold(x) for x in NOT_TOPICS)


def _title(s: str) -> str:
    """A lecture or heading title without its "Mühazirə N." prefix, its "(2)" chunk counter or a bilingual (…) part."""
    s = PREFIX.sub("", s or "")
    return " ".join(re.sub(r"\s*\([^)]*\)", "", s).split()).strip(" .:—–-")


def _ord(n: int) -> str:
    """The Azerbaijani ordinal suffix of a number (5-ci, 3-cü, 6-cı, 9-cu)."""
    last = n % 10 or (n % 100) // 10 * 10
    return {1: "ci", 2: "ci", 3: "cü", 4: "cü", 5: "ci", 6: "cı", 7: "ci", 8: "ci", 9: "cu", 10: "cu", 20: "ci", 30: "cu",
            40: "cı", 50: "ci", 60: "cı", 70: "ci", 80: "ci", 90: "cı"}.get(last, "ci")


def _lectures(c, mats) -> list[dict]:
    out = []
    for m in mats:
        title = _title(m["title"])
        chunks = rows(c, "SELECT heading, text FROM chunks WHERE material_id=? ORDER BY seq", (m["id"],))
        subs: list[dict] = []
        for ch in chunks:
            h = _title(re.sub(r"\s*\(\d+\)$", "", ch["heading"] or ""))
            if not h or fold(h).startswith(_NOT) or fold(h) == fold(title):
                continue
            if subs and subs[-1]["h"] == h:
                subs[-1]["text"] += "\n" + ch["text"]
            else:
                subs.append({"h": h, "text": ch["text"] or ""})
        out.append({"title": title or m["title"], "text": m["text"], "formulas": engine.formulas(m["text"]),
                    "code": bool(engine.code_blocks(m["text"])), "subs": subs, "chunks": len(chunks)})
    return out


def _kind(lec: dict, english: bool) -> str:
    """Which sentences the lecture's own data supports (``FRAMES``): a language unit's, a program's, a formula's or none."""
    return "lang" if english else "code" if lec["code"] else "formula" if lec["formulas"] else "text"


def _sentence(verb: str, title: str, kind: str) -> str | None:
    frame = FRAMES.get(verb, {}).get(kind) or FRAMES.get(verb, {}).get("*")
    return frame.format(t=title) if frame else None


def _phrases(desc: str) -> list[str]:
    return [p.strip(" .") for p in re.split(r"[,.;]", desc or "") if len(p.strip(" .")) >= 3]


def _outcomes(co, lecs: list[dict], labs: bool, english: bool) -> list[dict]:
    """5-6 outcomes, one verb each, rising through Bloom's levels, each built from one lecture's title (``lec``: the
    lecture's index), and the lab report over the weeks that hold a lab work (``lec`` "lab"). No lectures: the registry
    description's phrases at the understand level (``lec``: the phrase's week); nothing is invented."""
    if not lecs:
        said = ("izah edir", "şərh edir", "xülasə edir")
        return [{"text": p[:1].upper() + p[1:] + " mövzusunu " + said[k], "bloom": "understand", "lec": k}
                for k, p in enumerate(_phrases(co.get("description") or "")[:len(said)])]
    n = len(lecs)
    pick = sorted({round(i * (n - 1) / 3) for i in range(4)}) if n > 4 else list(range(n))
    plan: list[tuple[str, int]] = []
    if lecs[0]["formulas"] and not lecs[0]["code"] and not english:
        plan.append(("understand", 0))       # the first lecture explained too, since its own outcome is an applied one
    for k, i in enumerate(pick):
        if i == n - 1 and n > 1:
            level = "evaluate"
        elif k == 0:
            level = "apply" if lecs[i]["code"] or lecs[i]["formulas"] else "understand"
        else:
            level = "analyze" if k >= len(pick) - 2 else "apply"
        plan.append((level, i))
    have = {lv for lv, _ in plan}
    if "apply" not in have:
        plan.append(("apply", pick[min(1, len(pick) - 1)]))
    if "analyze" not in have and n > 1:
        plan.append(("analyze", pick[-2] if len(pick) > 1 else 0))
    count: dict[str, int] = {}
    res: list[dict] = []
    verbs_used: set[str] = set()
    for level, li in plan:
        lec = lecs[li]
        if count.get(level, 0) >= 2:
            continue
        kind = _kind(lec, english)
        verbs = VERBS[level]
        if level == "apply" and kind == "code":
            verbs = ("proqramlaşdırır", "modelləşdirir")
        title = lec["title"].split(":")[0].strip()      # "Kinematika: yerdəyişmə, ..." -> its head
        if english:      # an English title is cited, never a bare noun of an Azerbaijani sentence
            title = "«" + title + "»"
        text: str | None = None
        for v in verbs[count.get(level, 0):] + verbs:
            if v in verbs_used or (v == "ölçür" and not labs):
                continue
            text = _sentence(v, title, kind)
            if text:
                verbs_used.add(v)
                break
        if not text:
            continue
        count[level] = count.get(level, 0) + 1
        res.append({"text": text[:1].upper() + text[1:], "bloom": level, "lec": li})
    if n > 1 and labs:
        res.append({"text": LAB_REPORT, "bloom": "create", "lec": "lab"})
    order = {lv: k for k, lv in enumerate(LEVELS)}
    return sorted(res, key=lambda o: order[o["bloom"]])[:6] if len(res) <= 6 else _cap(res, order)


def _cap(res: list[dict], order: dict) -> list[dict]:
    """At most six outcomes: the lab report kept, then one per level before a second of any level."""
    seen: set[str] = set()
    first = [o for o in res if o["lec"] == "lab" or not (o["bloom"] in seen or seen.add(o["bloom"]))]  # type: ignore[func-returns-value]
    rest = [o for o in res if o not in first]
    return sorted((first + rest)[:6], key=lambda o: order[o["bloom"]])


def _work(text: str, english: bool) -> str:
    """What a session of practice does, from the week's own text: its formulas, its program code, the phrases a language
    unit quotes; else plain tasks."""
    if english:
        quoted = list(dict.fromkeys(QUOTED.findall(text)))[:2]
        return ", ".join("«" + x + "»" for x in quoted) + " ifadələri ilə tapşırıqlar" if quoted else "tapşırıqlar"
    if engine.code_blocks(text):
        return "proqramlaşdırma tapşırıqları"
    formulas = [" ".join(x.split()) for x in engine.formulas(text)][:2]
    return PRACTICE + " (" + "; ".join(formulas) + ")" if formulas else "tapşırıqlar"


def _reference(r: dict) -> str:
    """A verified reference (``refs``) as a literature entry: authors, work (part), publisher, address."""
    work = r["work"] + (" (" + r["part"] + ")" if r["part"] else "")
    return ". ".join(x for x in (r["authors"], work, r["publisher"], r["url"]) if x)


def _weeks(lecs: list[dict], teach: int, practice: bool) -> list[tuple[int | None, list[str], list[str]]]:
    """(lecture, sub-topics, chunk texts) for each teaching week, in the lectures' order, each topic once: a lecture's
    sub-topic headings split it over weeks; too many merge two to a week; too few weeks give the lecture with the most
    chunks a problem-solving week over that lecture (with seminar or lab hours) and leave the rest empty for the teacher."""
    units: list[list[tuple[int | None, list[str], list[str]]]] = [[(i, [s["h"]], [s["text"]]) for s in L["subs"]] or [(i, [], [L["text"]])] for i, L in enumerate(lecs)]
    flat = [u for us in units for u in us]
    while len(flat) > teach:
        # merge the neighbouring pair of one lecture with the fewest sub-topics in total
        best = min((k for k in range(len(flat) - 1) if flat[k][0] == flat[k + 1][0]), default=None,
                   key=lambda k: (len(flat[k][1]) + len(flat[k + 1][1]), k))
        if best is None:
            break
        a, b = flat[best], flat[best + 1]
        flat[best:best + 2] = [(a[0], a[1] + b[1], a[2] + b[2])]
    extra = teach - len(flat)
    if extra > 0 and practice:
        # a problem-solving week only for a lecture with formulas or code: practice over it, not a new lecture topic
        for i in sorted((i for i in range(len(lecs)) if lecs[i]["formulas"] or lecs[i]["code"]), key=lambda i: (-lecs[i]["chunks"], i))[:extra]:
            last = max(k for k, u in enumerate(flat) if u[0] == i)
            flat.insert(last + 1, (i, [PRACTICE], []))
    flat += [(None, [], [])] * (teach - len(flat))
    return flat[:teach] if len(flat) > teach else flat


def build_syllabus(c, co, weeks=None):
    from ..modules.syllabus import service as syllabus      # Forma №3 hours (Task 16) through the module's service
    rules = tenant.load(c)                    # Task 17: the university's scheme and attendance limit
    grading = rules["grading"]
    tt = rules.get("timetable") or {}
    weeks = int(weeks or tt.get("weeks_expected") or 15)
    per_credit = float(rules["syllabus"]["hours_per_credit"])
    teacher = row(c, "SELECT full_name, title FROM users WHERE id=?", (co["teacher_id"],))
    weekly = rows(c, "SELECT kind, COUNT(*) n FROM timetable WHERE course_id=? GROUP BY kind", (co["id"],))
    hours = syllabus.imported(c, co["id"])
    if not hours:
        pair = float(tt.get("pair_hours") or 2)
        for w in weekly:
            k = UNIT_OF.get(w["kind"])
            if k:
                hours[k] = hours.get(k, 0.0) + w["n"] * pair * weeks
    hours = {k: v for k, v in hours.items() if v > 0}
    contact = sum(hours.values())
    total = (co["credits"] or 0) * per_credit
    labs, practice = bool(hours.get("lab")), bool(hours.get("lab") or hours.get("seminar"))
    english = co["code"].startswith(("İNG", "ING"))
    # the current versions (Task 22) of the uploaded lectures: a published teaching document is not one (Task 53, F6)
    mats = rows(c, "SELECT id, title, text FROM materials m WHERE course_id=? AND doc_id IS NULL AND NOT EXISTS (SELECT 1 FROM materials n "
                   "WHERE n.replaces_id=m.id) ORDER BY id", (co["id"],))
    lecs = _lectures(c, mats)
    outcomes = _outcomes(co, lecs, labs, english)

    # colloquia: the scheme's own components only, k-th of n in week round(k * weeks / (n + 1)), never the last week. A
    # colloquium is an activity of its teaching week, which keeps its topic (C13): every week but the last teaches.
    colloq = [x["name"] for x in grading["components"] if re.search("kollokvium|colloq", fold(x["name"]))]
    at: dict[int, str] = {}
    for k, name in enumerate(colloq, start=1):
        w = min(max(round(k * weeks / (len(colloq) + 1)), 2), weeks - 1)
        while w in at and w < weeks - 1:
            w += 1
        if w >= 1:
            at.setdefault(w, name)
    teach = weeks - 1
    slots = _weeks(lecs, teach, practice) if lecs else []
    if not lecs:   # no materials: the registry description's phrases, else empty topics for the teacher
        phrases = _phrases(co.get("description") or "")
        slots = [(i, [phrases[i][:1].upper() + phrases[i][1:]], []) if i < len(phrases) else (None, [], []) for i in range(teach)]
    # the week's own hours: each kind's sessions spread evenly over the teaching weeks, a week holds the kinds that reach it
    pair = float(tt.get("pair_hours") or 2)
    sessions = {k: min(teach, round(hours.get(k, 0) / pair)) for k in ("lecture", "seminar", "lab")}

    def held(kind: str, ti: int) -> bool:
        return (ti + 1) * sessions[kind] // teach > ti * sessions[kind] // teach

    plan, labs_placed, prev = [], 0, 1
    for w in range(1, weeks + 1):
        if w == weeks:
            plan.append({"week": w, "topic": REVIEW, "activity": "Konsultasiya və imtahana hazırlıq", "lec": None})
            continue
        ti = w - 1
        lec_i, subs, texts = slots[ti] if ti < len(slots) else (None, [], [])
        L = lecs[lec_i] if lecs and lec_i is not None else None
        practice_week = subs == [PRACTICE]
        if L is None:
            topic = subs[0] if subs else ""
        elif practice_week:     # the title's head, as the outcomes name it ("Kinematika: yerdəyişmə, ..." -> "Kinematika")
            topic = L["title"].split(":")[0].strip() + " üzrə " + PRACTICE
        else:   # the week's own sub-topics, never under the lecture's title; a lecture held in one week is its title
            topic = L["title"] if not subs or all(s[0] != lec_i for k, s in enumerate(slots) if k != ti) else "; ".join(subs)
        acts, lab = [], False
        if topic:
            kinds = [k for k in ("lecture", "seminar") if held(k, ti)]
            if practice_week and kinds:     # the week's sessions solve the lecture's problems: no new lecture topic
                acts.append(" və ".join(SESSION[k] for k in kinds).capitalize() + ": " + _work(L["text"] if L else "", english))
            else:
                acts += ["Mühazirə"] if "lecture" in kinds else []
                acts += ["Məşğələ: " + _work("\n".join(texts), english)] if "seminar" in kinds else []
            if held("lab", ti):
                labs_placed, lab = labs_placed + 1, True
                acts.append("Laboratoriya işi № " + str(labs_placed))
        if w in at:     # the topics taught since the previous colloquium's week, this week's own not yet
            last = str(w - 1) + "-" + _ord(w - 1)
            span = str(prev) + "–" + last + " həftələrdə keçilmiş mövzular" if prev < w - 1 else last + " həftədə keçilmiş mövzu"
            acts.append(at[w] + (": " + span if prev < w else ""))
            prev = w
        plan.append({"week": w, "topic": topic, "activity": ". ".join(acts), "lec": lec_i, "colloq": at.get(w), "lab": lab})
    tl = [r["name"] for r in rows(c, "SELECT t.name FROM course_tools ct JOIN tools t ON t.key=ct.tool_key WHERE ct.course_id=? ORDER BY t.name",
                                  (co["id"],))]
    desc = (co.get("description") or "").strip()
    if desc and not desc.endswith("."):
        desc += "."
    return {
        "course": {"name": co["name"], "code": co["code"], "credits": co["credits"], "teacher": teacher["full_name"] if teacher else "",
                   "teacher_title": teacher["title"] if teacher else "", "semester": setting(c, "university")["semester"],
                   "prereq": co.get("prereq") or "", "language": "İngilis dili" if english else "Azərbaycan dili"},
        "description": desc,       # the registry's: the topics are the plan's, the credits and hours the header's
        "workload": {"total": total, "contact": contact, "independent": max(total - contact, 0), "weeks": weeks,
                     "pairs": sum(w["n"] for w in weekly), "hours": hours} if co.get("credits") else {},
        "outcomes": outcomes,
        "plan": plan,
        "assessment": [[x["name"], x["max"]] for x in grading["components"]] + [[grading["exam"]["name"], grading["exam"]["max"]]],
        # the course's verified references (content/references.json) offered as extra literature; lecture titles are no
        # bibliography, and a course without references keeps an empty list for the teacher
        "materials": list(dict.fromkeys(_reference(r) for r in refs.for_course(co["code"]))),
        "tools": tl,
        "policies": [],
        "generated_at": iso(now()),
    }
