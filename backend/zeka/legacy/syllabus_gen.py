"""The syllabus assistant's first draft (2026-12-04): Azerbaijani syllabus content built from the course's own data,
not UI text (the generated sentences are data the teacher edits, like a lecture's text)."""
from __future__ import annotations

import re

from . import engine
from ..core import tenant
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
PREFIX = re.compile(r"^\s*(Mühazirə|Lecture|Unit|Лекция)\s*\d+\s*[.:—–-]?\s*", re.I)

# chunk headings that are a lecture's scaffolding, not a week's topic (matched folded, by start)
NOT_TOPICS = ("giriş", "əsas anlayışlar", "key vocabulary", "xülasə", "summary", "lecture summary", "nəticə", "yoxlama sualları",
              "özünüyoxlama", "tipik səhvlər", "nümunə", "məsələ nümunəsi", "misal", "məsələlər", "tapşırıqlar", "exercises", "example",
              "ədəbiyyat", "mündəricat", "təkrar", "tətbiq sahələri", "tətbiqlər", "ümumi məlumat", "təriflər", "terminlər", "təsvir")

# Bloom level -> verbs (3rd person, present); remember never makes an outcome of its own
VERBS = {"understand": ("izah edir", "şərh edir", "təsnif edir", "müqayisə edir", "xülasə edir", "əlaqələndirir"),
         "apply": ("hesablayır", "həll edir", "tətbiq edir", "istifadə edir", "ölçür", "modelləşdirir", "proqramlaşdırır"),
         "analyze": ("təhlil edir", "ayırd edir", "araşdırır", "diaqnostika edir", "strukturlaşdırır"),
         "evaluate": ("qiymətləndirir", "əsaslandırır", "yoxlayır", "seçir"),
         "create": ("layihələndirir", "tərtib edir", "işləyib hazırlayır", "qurur", "yaradır")}
LEVELS = ("understand", "apply", "analyze", "evaluate", "create")
# a verb's sentence: {o} the object, {f} a formula of the lecture (apply only)
FRAMES = {
    "izah edir": "{o} mövzusunun qanunauyğunluqlarını izah edir", "şərh edir": "{o} mövzusunun terminlərini şərh edir",
    "təsnif edir": "{o} mövzusunda öyrənilən halları təsnif edir", "müqayisə edir": "{o} mövzusunda öyrənilən halları müqayisə edir",
    "xülasə edir": "{o} mövzusunu xülasə edir", "əlaqələndirir": "{o} mövzusunun terminlərini bir-biri ilə əlaqələndirir",
    "hesablayır": "{o} üzrə kəmiyyətləri {f} hesablayır", "həll edir": "{o} üzrə məsələləri {f} həll edir",
    "tətbiq edir": "{o} üzrə məsələlərdə {f} tətbiq edir", "istifadə edir": "{o} üzrə məsələlərdə {f} istifadə edir",
    "ölçür": "{o} üzrə kəmiyyətləri laboratoriyada ölçür", "modelləşdirir": "{o} üzrə məsələni proqram kodu ilə modelləşdirir",
    "proqramlaşdırır": "{o} üzrə alqoritmi proqramlaşdırır",
    "təhlil edir": "{o} üzrə məsələlərin həll nəticələrini təhlil edir", "ayırd edir": "{o} üzrə halları bir-birindən ayırd edir",
    "araşdırır": "{o} üzrə kəmiyyətlər arasındakı asılılığı araşdırır", "diaqnostika edir": "{o} üzrə həllərdəki səhvləri diaqnostika edir",
    "strukturlaşdırır": "{o} üzrə məsələnin həll addımlarını strukturlaşdırır",
    "qiymətləndirir": "{o} üzrə həllərin düzgünlüyünü qiymətləndirir", "əsaslandırır": "{o} üzrə seçilən həll üsulunu əsaslandırır",
    "yoxlayır": "{o} üzrə alınan nəticələrin düzgünlüyünü yoxlayır", "seçir": "{o} üzrə məsələ üçün həll üsulunu seçir",
    "layihələndirir": "{o} üzrə laboratoriya işinin gedişini layihələndirir", "tərtib edir": "{o} üzrə laboratoriya işinin planını tərtib edir",
    "işləyib hazırlayır": "{o} üzrə laboratoriya işinin metodikasını işləyib hazırlayır", "qurur": "{o} üzrə laboratoriya qurğusunu qurur",
    "yaradır": "{o} üzrə laboratoriya işinin hesabatını yaradır"}
# a formula's phrase by the apply verb (the formula itself, written as in the lecture)
FORMULA = {"hesablayır": "{f} düsturu ilə", "həll edir": "{f} düsturu ilə", "tətbiq edir": "{f} düsturunu", "istifadə edir": "{f} düsturundan"}
UNIT_OF = {"Mühazirə": "lecture", "Məşğələ": "seminar", "Seminar": "seminar", "Laboratoriya": "lab"}


def fold(s: str) -> str:
    return engine.az_lower(s).translate(_FOLD)


_NOT = tuple(fold(x) for x in NOT_TOPICS)


def _title(s: str) -> str:
    """A lecture or heading title without its "Mühazirə N." prefix, its "(2)" chunk counter or a bilingual (…) part."""
    s = PREFIX.sub("", s or "")
    return " ".join(re.sub(r"\s*\([^)]*\)", "", s).split()).strip(" .:—–-")


def _case(s: str, text: str) -> str:
    """The phrase inside a sentence: its first letter lowered unless it is an acronym (RC) or a proper name, which the
    lecture writes capitalised after a lowercase word (Om, Kirxhof)."""
    if not s or s[:2].isupper() or not s[0].isupper():
        return s
    w = s.split()[0]
    if re.search(r"[a-zəöüşçğı,] " + re.escape(w) + r"\b", text):
        return s
    return engine.az_lower(s[:1]) + s[1:]


def _and(xs: list[str]) -> str:
    return ", ".join(xs[:-1]) + " və " + xs[-1] if len(xs) > 1 else (xs[0] if xs else "")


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
        out.append({"title": title or m["title"], "text": m["text"], "terms": [t for t, _ in engine.glossary(m["text"])],
                    "formulas": engine.formulas(m["text"]), "code": bool(engine.code_blocks(m["text"])), "subs": subs, "chunks": len(chunks)})
    return out


def _outcomes(co, lecs: list[dict], labs: bool, english: bool) -> list[dict]:
    """5-6 outcomes, one verb each, rising through Bloom's levels, each built from one lecture's title, terms and formulas
    (``lec``: the lecture's index; None for the closing outcome over the course). No lectures: the registry description's
    phrases at the understand and apply levels; nothing more is invented."""
    if not lecs:
        parts = [p.strip(" .") for p in (co.get("description") or "").split(",") if len(p.strip(" .")) >= 3][:4]
        out: list[dict] = []
        for k, p in enumerate(parts):
            level = "understand" if k < 2 else "apply"
            verb = VERBS[level][k % 2] if level == "understand" else ("həll edir", "tətbiq edir")[k % 2]
            text = ("{} mövzusunu {}" if level == "understand" else "{} üzrə məsələləri {}").format(_case(p, ""), verb)
            out.append({"text": text[:1].upper() + text[1:], "bloom": level, "lec": None})
        return out
    n = len(lecs)
    pick = sorted({round(i * (n - 1) / 3) for i in range(4)}) if n > 4 else list(range(n))
    used_terms: set[str] = set()
    plan: list[tuple[str, int | None]] = []
    if not lecs[0]["code"] and (lecs[0]["formulas"] or n == 1 or pick[0] == n - 1) and lecs[0]["terms"]:
        plan.append(("understand", 0))       # the first lecture's definitions, when its own outcome is a higher level
    for k, i in enumerate(pick):
        if i == n - 1:
            level = "evaluate"
        elif k >= len(pick) / 2:
            level = "analyze"
        elif lecs[i]["code"] or lecs[i]["formulas"]:
            level = "apply"
        else:
            level = "understand"
        plan.append((level, i))
    plan.append(("create" if labs else "evaluate", None))
    count: dict[str, int] = {}
    res: list[dict] = []
    verbs_used: set[str] = set()
    for level, li in plan:
        lec = lecs[li if li is not None else n - 1]
        if count.get(level, 0) >= 2:
            continue
        verbs = VERBS[level]
        if level == "apply" and lec["code"]:
            verbs = ("proqramlaşdırır", "modelləşdirir")
        verb = next((v for v in verbs[count.get(level, 0):] + verbs if v not in verbs_used and (lec["formulas"] or v not in FORMULA or
                                                                                               level != "apply")), verbs[0])
        if level == "apply" and verb == "ölçür" and not labs:
            verb = next(v for v in VERBS["apply"] if v not in verbs_used and v != "ölçür")
        verbs_used.add(verb)
        count[level] = count.get(level, 0) + 1
        title = lec["title"]
        terms = [t for t in lec["terms"] if fold(t) not in fold(title) and fold(t) not in used_terms
                 and not (english and t.isascii())][:2]
        used_terms.update(fold(t) for t in terms)
        obj = _case(title, lec["text"]) + (" ({})".format(_and([_case(t, lec["text"]) for t in terms])) if terms else "")
        f = ""
        if level == "apply" and verb in FORMULA and lec["formulas"]:
            f = FORMULA[verb].format(f=lec["formulas"][0])
        text = " ".join(FRAMES[verb].format(o=obj, f=f).split())
        res.append({"text": text[:1].upper() + text[1:], "bloom": level, "lec": li})
    order = {lv: k for k, lv in enumerate(LEVELS)}
    return sorted(res, key=lambda o: order[o["bloom"]])


def _weeks(lecs: list[dict], teach: int, practice: bool) -> list[tuple[int | None, list[str], list[str]]]:
    """(lecture, sub-topics, chunk texts) for each teaching week, in the lectures' order, each topic once: a lecture's
    sub-topic headings split it over weeks; too many merge two to a week; too few weeks give the lecture with the most
    chunks a problem-solving week (with seminar or lab hours) and leave the rest empty for the teacher."""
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
        for i in sorted(range(len(lecs)), key=lambda i: (-lecs[i]["chunks"], i))[:extra]:
            last = max(k for k, u in enumerate(flat) if u[0] == i)
            flat.insert(last + 1, (i, ["məsələ həlli"], []))
    flat += [(None, [], [])] * (teach - len(flat))
    return flat[:teach] if len(flat) > teach else flat


def build_syllabus(c, co, weeks=None):
    from ..modules.syllabus import service as syllabus      # Forma №3 hours (Task 16) through the module's service
    rules = tenant.load(c)                    # Task 17: the university's scheme and attendance limit
    grading = rules["grading"]
    tt = rules.get("timetable") or {}
    weeks = int(weeks or tt.get("weeks_expected") or 15)
    per_credit = float(rules.get("hours_per_credit") or 30)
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
    mats = rows(c, "SELECT id, title, text FROM materials m WHERE course_id=? AND NOT EXISTS (SELECT 1 FROM materials n "
                   "WHERE n.replaces_id=m.id) ORDER BY id", (co["id"],))      # the current versions (Task 22)
    lecs = _lectures(c, mats)
    outcomes = _outcomes(co, lecs, labs, english)

    # colloquia: the scheme's own components only, k-th of n at round(k * weeks / (n + 1)), never the last week
    colloq = [x["name"] for x in grading["components"] if re.search("kollokvium|colloq", fold(x["name"]))]
    at: dict[int, str] = {}
    for k, name in enumerate(colloq, start=1):
        w = min(max(round(k * weeks / (len(colloq) + 1)), 2), weeks - 1)
        while w in at and w < weeks - 1:
            w += 1
        at.setdefault(w, name)
    teach_weeks = [w for w in range(1, weeks) if w not in at]
    slots = _weeks(lecs, len(teach_weeks), practice) if lecs else []
    if not lecs:   # no materials: the registry description's phrases, else empty topics for the teacher
        phrases = [p.strip(" .") for p in re.split(r"[,.;]", co.get("description") or "") if len(p.strip(" .")) >= 3]
        slots = [(None, [phrases[i][:1].upper() + phrases[i][1:]] if i < len(phrases) else [], []) for i in range(len(teach_weeks))]
    plan, labs_placed, prev = [], 0, 0
    sessions = min(len(teach_weeks), round(hours.get("lab", 0) / float(tt.get("pair_hours") or 2))) if labs else 0
    for w in range(1, weeks + 1):
        if w in at:
            a, b = prev + 1, w - 1
            plan.append({"week": w, "topic": at[w], "activity": f"Kollokvium: {a}–{b}-{_ord(b)} həftələrin mövzuları", "lec": None,
                         "colloq": at[w]})
            prev = w
            continue
        if w == weeks:
            plan.append({"week": w, "topic": "Təkrar və yekun sual-cavab", "activity": "", "lec": None})
            continue
        ti = teach_weeks.index(w)
        lec_i, subs, texts = slots[ti] if ti < len(slots) else (None, [], [])
        L = lecs[lec_i] if lec_i is not None else None
        if L is None:
            topic = subs[0] if subs else ""
        else:
            whole = all(s[0] != lec_i for k, s in enumerate(slots) if k != ti)
            topic = L["title"] if whole or not subs else f"{L['title']}: {'; '.join(subs)}"
        acts = []
        if hours.get("lecture") and topic:
            f = [" ".join(x.split()) for t in texts for x in engine.formulas(t)][:3]
            acts.append("Mühazirə: " + topic + ("; düsturlar: " + ", ".join(f) if f else ""))
        nth = sum(1 for s in slots[:ti] if s[0] == lec_i) if L else 0     # this lecture's n-th week: its own terms
        terms = [t for x in texts for t, _ in engine.glossary(x)][:2] or (L["terms"][2 * nth:2 * nth + 2] if L else [])
        if hours.get("seminar") and (terms or (L and subs)):
            what = _and([_case(t, L['text'] if L else '') for t in terms]) if terms else _case(subs[-1], L["text"] if L else "")
            acts.append(f"Seminar: {what} üzrə məsələlər")
        if sessions and (ti + 1) * sessions // len(teach_weeks) > ti * sessions // len(teach_weeks) and (terms or topic):
            labs_placed += 1
            acts.append("Laboratoriya işi {}: {}".format(labs_placed, _case(terms[0] if terms else subs[-1] if subs else topic, L["text"] if L else "")))
        plan.append({"week": w, "topic": topic, "activity": ". ".join(acts), "lec": lec_i})
    tl = [r["name"] for r in rows(c, "SELECT t.name FROM course_tools ct JOIN tools t ON t.key=ct.tool_key WHERE ct.course_id=? ORDER BY t.name",
                                  (co["id"],))]
    titles = list(dict.fromkeys(L["title"] for L in lecs))
    desc = (co.get("description") or "").strip()
    if desc and not desc.endswith("."):
        desc += "."
    facts = "{:g} kredit ({:g} saat auditoriya).".format(co["credits"], contact) if co.get("credits") and contact else ""
    topics = "Mühazirələr: {}.".format("; ".join(titles)) if titles else ""
    return {
        "course": {"name": co["name"], "code": co["code"], "credits": co["credits"], "teacher": teacher["full_name"] if teacher else "",
                   "teacher_title": teacher["title"] if teacher else "", "semester": setting(c, "university")["semester"],
                   "prereq": co.get("prereq") or "", "language": "İngilis dili" if english else "Azərbaycan dili"},
        "description": " ".join(x for x in (desc, facts, topics) if x),
        "workload": {"total": total, "contact": contact, "independent": max(total - contact, 0), "weeks": weeks,
                     "pairs": sum(w["n"] for w in weekly), "hours": hours} if co.get("credits") else {},
        "outcomes": outcomes,
        "plan": plan,
        "assessment": [[x["name"], x["max"]] for x in grading["components"]] + [[grading["exam"]["name"], grading["exam"]["max"]]],
        "materials": titles,
        "tools": tl,
        "policies": [],
        "generated_at": iso(now()),
    }
