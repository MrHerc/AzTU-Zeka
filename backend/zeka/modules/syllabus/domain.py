"""The structured syllabus (tasks/todo.md, Task 23). No I/O.

A syllabus is data, not prose: learning outcomes with their Bloom level, the weekly plan that names the outcomes it
serves, the assessment with its weights, the rules (attendance limit, late work, use of AI), prerequisites, literature
and the workload. ``validate`` keeps only the known fields, coerced to their types, and refuses a syllabus that breaks
the university's rules: the weights add up to 100, the exam weighs what the university's scheme says, and the
attendance limit may only be lowered (``core/tenant.py``). Every save is a new version; the service never edits one.
"""
from __future__ import annotations

import copy
import math
import re

from ...core.i18n import E, Lit, S_

BLOOM = ("remember", "understand", "apply", "analyze", "evaluate", "create")
KINDS = ("attendance", "component", "exam")
AI_POLICIES = ("allowed", "limited", "forbidden")
LITERATURE = ("main", "extra")
WORKLOAD = ("lecture", "seminar", "lab", "independent")
UNIT_WORKLOAD = {"lecture": "lecture", "seminar": "seminar", "lab": "lab"}      # teaching unit kind -> workload field
OUTCOME_ID = re.compile(r"^N[1-9][0-9]?$", re.ASCII)
AZ_UPPER = str.maketrans({"i": "İ", "ı": "I"})           # Python raises i to I
# Bloom level -> measurable verbs (3rd person, present; Anderson & Krathwohl 2001, pp. 67-68); remember makes no outcome
# of its own. The syllabus assistant writes its outcomes with these, the checks read them (C15: a warning, not a block).
VERBS = {"understand": ("izah edir", "şərh edir", "təsnif edir", "müqayisə edir", "xülasə edir", "əlaqələndirir"),
         "apply": ("tətbiq edir", "həll edir", "hesablayır", "istifadə edir", "ölçür", "modelləşdirir", "proqramlaşdırır"),
         "analyze": ("təhlil edir", "ayırd edir", "araşdırır", "diaqnostika edir", "strukturlaşdırır"),
         "evaluate": ("yoxlayır", "qiymətləndirir", "əsaslandırır", "seçir"),
         "create": ("layihələndirir", "tərtib edir", "işləyib hazırlayır", "qurur", "yaradır")}
# verbs whose result cannot be observed (C15): an outcome says what the student does, not what the student knows
UNMEASURABLE = ("bilir", "başa düşür", "anlayır", "öyrənir", "tanış olur", "mənimsəyir", "təsəvvür əldə edir")
# what the checks find and whether it stops a submission and a publication (C2) or only warns the reviewer
CHECK_LEVELS = {"untaught": "block", "unassessed": "block", "placeholder": "block", "rule": "block",
                "hours_credit": "warn", "weeks_cover": "warn", "verb_unmeasurable": "warn", "verb_double": "warn", "verb_level": "warn",
                "bloom_tag": "warn", "no_main_book": "warn", "forma3": "warn", "note": "warn", "open_notes": "warn"}
# a syllabus's sections, in the order the editor, the difference of two versions and a reviewer's note name them
SECTIONS = ("aim", "description", "outcomes", "plan", "assessment", "rules", "prerequisites", "literature", "workload")
SECTION_LABEL = {"aim": S_("Fənnin məqsədi"), "description": S_("Fənnin təsviri"), "outcomes": S_("Təlim nəticələri"),
                 "plan": S_("Həftəlik plan"), "assessment": S_("Qiymətləndirmə"), "rules": S_("Qaydalar"),
                 "prerequisites": S_("Prerekvizitlər"), "literature": S_("Ədəbiyyat"), "workload": S_("İş yükü, saat")}


def _text(v, lo: int, hi: int) -> str | None:
    s = " ".join(str(v).split()) if isinstance(v, str) else None
    return s if s is not None and lo <= len(s) <= hi else None


def _number(v, lo: float, hi: float) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        return None
    return float(v)


def _int(v, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def validate(data, rules: dict) -> tuple[dict, dict | None]:
    """(the clean syllabus, None) or ({}, the reason). ``rules``: the university's settings (tenant.load)."""
    clean, problem, _ = validate_where(data, rules)
    return clean, problem


def validate_where(data, rules: dict) -> tuple[dict, dict | None, str | None]:
    """``validate`` with the path of the field a refusal is about (``outcomes.2.text``, ``rules.attendance_limit``,
    ``aim``): the editor marks that field. A path holds only section names, field names and 0-based positions in the
    list as sent, never a value."""
    if not isinstance(data, dict):
        return {}, E("Sillabus məlumatı düzgün deyil"), None
    description = data.get("description")
    if description is not None and not isinstance(description, str):
        return {}, E("Fənnin təsviri mətn olmalıdır"), "description"
    # paragraphs stay (Checkpoint D, PY-5): spaces are tidied per line, more than one blank line becomes one
    lines = [" ".join(line.split()) for line in (description or "").splitlines()]
    desc = "\n".join(lines).strip()
    while "\n\n\n" in desc:
        desc = desc.replace("\n\n\n", "\n\n")
    if len(desc) > 4000:
        return {}, E("Fənnin təsviri ən çox 4000 simvoldur"), "description"
    aim = _text(data.get("aim") or "", 0, 1000)
    if aim is None:
        return {}, E("Fənnin məqsədi ən çox 1000 simvoldur"), "aim"
    out: dict = {"aim": aim, "description": desc}
    own = rules.get("syllabus") or {}

    outcomes = data.get("outcomes")
    if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 20:
        return {}, E("Təlim nəticələrinin sayı 1 ilə 20 arasında olmalıdır"), "outcomes"
    if len(outcomes) < int(own.get("min_outcomes", 1)):
        return {}, E("Sillabusda ən azı {n} təlim nəticəsi olmalıdır", n=int(own["min_outcomes"])), "outcomes"
    out["outcomes"] = []
    for i, o in enumerate(outcomes):
        oid = o.get("id") if isinstance(o, dict) else None
        text = _text(o.get("text"), 10, 500) if isinstance(o, dict) else None
        bloom = o.get("bloom") if isinstance(o, dict) else None
        bad = ("id" if not (isinstance(oid, str) and OUTCOME_ID.fullmatch(oid)) else "text" if text is None
               else "bloom" if bloom not in BLOOM else None)
        if bad:
            return {}, E("Hər nəticənin kodu (N1, N2 …), 10–500 simvolluq mətni və Bloom səviyyəsi olmalıdır"), f"outcomes.{i}.{bad}"
        out["outcomes"].append({"id": oid, "text": text, "bloom": bloom})
    ids = [o["id"] for o in out["outcomes"]]
    if len(set(ids)) != len(ids):
        return {}, E("Nəticə kodları təkrarlanmamalıdır"), f"outcomes.{_second(ids)}.id"

    plan = data.get("plan")
    if not isinstance(plan, list) or not 1 <= len(plan) <= 30:
        return {}, E("Həftəlik plan 1 ilə 30 həftə arasında olmalıdır"), "plan"
    out["plan"] = []
    for i, p in enumerate(plan):
        week = _int(p.get("week"), 1, 30) if isinstance(p, dict) else None
        topic = _text(p.get("topic"), 3, 300) if isinstance(p, dict) else None
        serves = p.get("outcomes", []) if isinstance(p, dict) else None
        activity = _text(p.get("activity") or "", 0, 500) if isinstance(p, dict) else None
        bad = ("week" if week is None else "topic" if topic is None else "activity" if activity is None
               else "outcomes" if not isinstance(serves, list) else None)
        if bad or not isinstance(serves, list):
            return {}, E("Hər həftənin nömrəsi (1–30) və 3–300 simvolluq mövzusu olmalıdır"), f"plan.{i}.{bad}"
        if any(x not in ids for x in serves):
            return {}, E("Həftə {n} sillabusda olmayan nəticəyə istinad edir", n=week), f"plan.{i}.outcomes"
        out["plan"].append({"week": week, "topic": topic, "outcomes": list(dict.fromkeys(serves)), "activity": activity})
    weeks = [p["week"] for p in out["plan"]]
    if len(set(weeks)) != len(weeks):
        return {}, E("Həftə nömrələri təkrarlanmamalıdır"), f"plan.{_second(weeks)}.week"
    out["plan"].sort(key=lambda p: p["week"])

    grading = rules["grading"]
    items = data.get("assessment")
    if not isinstance(items, list) or not 2 <= len(items) <= 15:
        return {}, E("Qiymətləndirmədə 2 ilə 15 arasında komponent olmalıdır"), "assessment"
    out["assessment"] = []
    for i, a in enumerate(items):
        name = _text(a.get("name"), 2, 100) if isinstance(a, dict) else None
        kind = a.get("kind") if isinstance(a, dict) else None
        weight = _number(a.get("weight"), 0.5, 100) if isinstance(a, dict) else None
        assesses = a.get("outcomes", []) if isinstance(a, dict) else None
        bad = ("name" if name is None else "kind" if kind not in KINDS else "weight" if weight is None
               else "outcomes" if not isinstance(assesses, list) else None)
        if bad or name is None or weight is None or not isinstance(assesses, list):
            return {}, E("Hər komponentin adı, növü və 0,5–100 arasında çəkisi olmalıdır"), f"assessment.{i}.{bad}"
        if any(x not in ids for x in assesses):
            return {}, E("«{name}» komponenti sillabusda olmayan nəticəyə istinad edir", name=Lit(name)), f"assessment.{i}.outcomes"
        out["assessment"].append({"name": name, "kind": kind, "weight": round(weight, 2), "outcomes": list(dict.fromkeys(assesses))})
    names = [a["name"] for a in out["assessment"]]
    if len(set(names)) != len(names):
        return {}, E("Komponent adları təkrarlanmamalıdır"), f"assessment.{_second(names)}.name"
    exams = [i for i, a in enumerate(out["assessment"]) if a["kind"] == "exam"]
    if len(exams) != 1 or sum(1 for a in out["assessment"] if a["kind"] == "attendance") > 1:
        return {}, E("Qiymətləndirmədə bir imtahan və ən çox bir davamiyyət komponenti olur"), "assessment"
    if out["assessment"][exams[0]]["weight"] != float(grading["exam"]["max"]):
        return {}, E("İmtahanın çəkisi universitetin qaydasına görə {n} olmalıdır", n=grading["exam"]["max"]), f"assessment.{exams[0]}.weight"
    total = round(sum(a["weight"] for a in out["assessment"]), 2)
    if total != 100:
        return {}, E("Çəkilərin cəmi 100 olmalıdır, indi {n}", n=f"{total:g}"), "assessment"

    raw = data.get("rules")
    r: dict = raw if isinstance(raw, dict) else {}
    ceiling = float(rules["attendance"]["limit_percent"])
    limit = _number(r.get("attendance_limit"), 1, 100)
    if limit is None:
        return {}, E("Davamiyyət həddini faizlə yazın"), "rules.attendance_limit"
    if limit > ceiling:
        return {}, E("Sillabusun davamiyyət həddi universitetin həddindən ({n}%) yuxarı ola bilməz", n=f"{ceiling:g}"), "rules.attendance_limit"
    ai = r.get("ai_policy")
    if ai not in AI_POLICIES:
        return {}, E("AI siyasətini seçin"), "rules.ai_policy"
    late, note = _text(r.get("late_policy") or "", 0, 1000), _text(r.get("ai_note") or "", 0, 1000)
    if late is None or note is None:
        return {}, E("Qayda mətni 1000 simvoldan uzun olmamalıdır"), "rules.late_policy" if late is None else "rules.ai_note"
    out["rules"] = {"attendance_limit": limit, "late_policy": late, "ai_policy": ai, "ai_note": note}

    # a prerequisite is a course of the registry, kept by its code ({"code": ...}; the service checks that it exists);
    # the free text of a version saved before the registry link stays readable and may stay in a new one
    pre = data.get("prerequisites") or []
    if not isinstance(pre, list) or len(pre) > 20:
        return {}, E("Ən çox 20 prerekvizit göstərilə bilər, hər biri 200 simvola qədər"), "prerequisites"
    out["prerequisites"] = []
    for i, x in enumerate(pre):
        if not isinstance(x, dict) and _text(x, 1, 200) is None:
            return {}, E("Ən çox 20 prerekvizit göstərilə bilər, hər biri 200 simvola qədər"), f"prerequisites.{i}"
        code = _text(x.get("code"), 1, 40) if isinstance(x, dict) else None
        if isinstance(x, dict) and code is None:
            return {}, E("Prerekvizit fənnin kodu düzgün deyil"), f"prerequisites.{i}.code"
        item = {"code": code} if code else _text(x, 1, 200)
        if item not in out["prerequisites"]:
            out["prerequisites"].append(item)

    lit = data.get("literature") or []
    if not isinstance(lit, list) or len(lit) > 50:
        return {}, E("Ədəbiyyat siyahısında ən çox 50 mənbə ola bilər"), "literature"
    out["literature"] = []
    for i, x in enumerate(lit):
        title = _text(x.get("title"), 3, 500) if isinstance(x, dict) else None
        if title is None or x.get("kind") not in LITERATURE:
            return {}, E("Hər mənbənin 3–500 simvolluq adı və növü (əsas və ya əlavə) olmalıdır"), f"literature.{i}.{'title' if title is None else 'kind'}"
        out["literature"].append({"title": title, "kind": x["kind"]})
    titles = [x["title"] for x in out["literature"]]
    if len(set(titles)) != len(titles):                  # the diff keys sources by title (audit SYL-D2)
        return {}, E("Ədəbiyyat siyahısında eyni adlı iki mənbə ola bilməz"), f"literature.{_second(titles)}.title"
    if len(titles) < int(own.get("min_literature", 0)):
        return {}, E("Ədəbiyyat siyahısında ən azı {n} mənbə olmalıdır", n=int(own["min_literature"])), "literature"

    raw = data.get("workload")
    w: dict = raw if isinstance(raw, dict) else {}
    out["workload"] = {}
    for k in WORKLOAD:
        v = _number(w.get(k, 0), 0, 2000)
        if v is None:
            return {}, E("İş yükü saatları 0 ilə 2000 arasında olmalıdır"), f"workload.{k}"
        out["workload"][k] = round(v, 2)
    return out, None, None


def _second(xs: list) -> int:
    """The position of the first value already seen earlier in ``xs``."""
    seen: set = set()
    for i, x in enumerate(xs):
        if x in seen:
            return i
        seen.add(x)
    return 0


def prefixes(q: str) -> list[str]:
    """The forms a typed start of a course's code or name is looked up in: as typed, with a capital first and in capitals
    (a code), each the Azerbaijani way (i -> İ, RİY-1101) and the English way (INF-101). Fewer than 2 letters: none."""
    q = " ".join(q.split())[:100]
    if len(q) < 2:
        return []
    az = q.translate(AZ_UPPER)
    return list(dict.fromkeys((q, az[0].upper() + q[1:], q[0].upper() + q[1:], az.upper(), q.upper())))


def prereq_codes(data: dict) -> list[str]:
    """The registry codes among a syllabus's prerequisites."""
    return [x["code"] for x in data.get("prerequisites", []) if isinstance(x, dict)]


def copied(data: dict, imported: dict[str, float], ceiling: float) -> dict:
    """A first draft from another course's published syllabus: its outcomes, plan, assessment, rules, prerequisites and
    literature; the contact hours are this course's Forma №3 hours when it has them, and an attendance limit above the
    university's limit of today comes down to it (the copy is checked like any save)."""
    out = copy.deepcopy(data)
    if imported:
        out["workload"] = {**out.get("workload", {}), **{k: float(imported.get(k, 0)) for k in UNIT_WORKLOAD.values()}}
    out.setdefault("rules", {})["attendance_limit"] = min(float(out["rules"].get("attendance_limit") or ceiling), ceiling)
    return out


def exam_defaults(data: dict) -> dict:
    """What a published syllabus sets for a new exam of its course (plan A12, Task 25): the exam component's name as the
    title, its weight (the course's grading already takes it) and the outcomes it assesses. The duration, the form and a
    question count per outcome are not in a syllabus, and exam questions carry no outcome: the teacher sets those."""
    exam = next((a for a in data.get("assessment", []) if a.get("kind") == "exam"), None)
    if not exam:
        return {}
    outcomes = {o["id"]: o for o in data.get("outcomes", [])}
    return {"title": exam["name"], "weight": exam["weight"],
            "outcomes": [outcomes[i] for i in exam.get("outcomes", []) if i in outcomes]}


# the overview of a term (the academic office, the dean's office, a department head, leadership): a course's state is
# its latest version's; a published syllabus whose author works on a new version is still in force (``revising``)
OVERVIEW = ("none", "content", "draft", "submitted", "approved", "published", "revising")


def overview_state(latest_status: str | None, published: int | None = None, waits: bool = False) -> str:
    """A course with no version has none, or ``content`` while its head, told it needs content for a draft, has added
    none (Q-1); a returned version is back with its author, as a draft is; a draft or a return after a publication is
    ``revising``: the published version is still the course's."""
    if not latest_status:
        return "content" if waits else "none"
    if latest_status in ("draft", "returned"):
        return "revising" if published else "draft"
    return latest_status


def workload_from_units(units: list[dict]) -> dict[str, float]:
    """Contact hours of a term by kind from the course's teaching units (Forma №3, Task 16). A student sits in one
    lecture stream and one group, so a kind's hours are those of its largest unit, not the sum over groups."""
    out: dict[str, float] = {}
    for u in units:
        k = UNIT_WORKLOAD.get(u.get("kind") or "")
        if k and u.get("hours"):
            out[k] = max(out.get(k, 0.0), round(float(u["hours"]), 2))
    return out


def workload_diff(workload: dict, imported: dict) -> list[dict]:
    """The kinds whose hours differ from Forma №3: shown to the department head on approval (Task 23, Task 25)."""
    return [{"kind": k, "imported": imported[k], "syllabus": workload.get(k, 0)} for k in WORKLOAD
            if k in imported and round(float(workload.get(k, 0)), 2) != round(float(imported[k]), 2)]


_FOLD = str.maketrans("əöüşçğıİI", "eouscgiii", "̇")


def _fold(s: str) -> str:
    return str(s).translate(_FOLD).lower()


NO_TOPIC = "Mühazirə materiallarında bu həftənin mövzusu yoxdur"
PLACEHOLDERS = frozenset({NO_TOPIC})      # every text a draft ever put in a week with no topic (a changed NO_TOPIC stays here)


def _links(outcomes: list[dict], plan: list[dict], lec_of: dict[str, int | str | None], teach: list[int]) -> None:
    """Rule of constructive alignment (Biggs & Tang): an outcome is taught in its lecture's weeks (one with no lecture in
    the last lecture's), the lab report (``lec_of`` "lab") in the weeks that hold a lab work, never in the review week; a
    colloquium's week teaches its own topic too (C13); every teaching week with a topic serves a lecture's outcome."""
    week_lec = {p["week"]: p.get("lec") for p in plan if p["week"] in teach}
    lecs = [x for x in week_lec.values() if isinstance(x, int)]
    last = max(lecs) if lecs else None
    by_week = {p["week"]: p for p in plan}
    lab = {o["id"] for o in outcomes if lec_of.get(o["id"]) == "lab"}
    for o in outcomes:
        lec = lec_of.get(o["id"])
        if lec == "lab":
            weeks = [w for w in teach if by_week[w].get("lab")]
        else:
            lec = last if lec is None else lec
            weeks = [w for w, x in week_lec.items() if lec is not None and x == lec] or (
                [max(w for w, x in week_lec.items() if isinstance(x, int) and isinstance(lec, int) and x <= lec)]
                if any(isinstance(x, int) and isinstance(lec, int) and x <= lec for x in week_lec.values()) else [])
        if not weeks and teach:
            weeks = [teach[min(outcomes.index(o) * len(teach) // len(outcomes), len(teach) - 1)]]   # no lecture data: spread
        for w in weeks:
            by_week[w]["outcomes"].append(o["id"])

    def taught(w: int) -> list[str]:
        return [x for x in by_week[w]["outcomes"] if x not in lab]

    for w in teach:                      # a week whose lecture has no outcome serves the nearest earlier one; an empty week none
        if not taught(w) and by_week[w]["topic"].strip():
            earlier = [x for x in teach if x < w and taught(x)]
            later = [x for x in teach if x > w and taught(x)]
            src = earlier[-1] if earlier else later[0] if later else None
            if src is not None:
                by_week[w]["outcomes"].insert(0, taught(src)[-1])


def _assess(grading: dict, outcomes: list[dict], plan: list[dict], labs: bool, practical: frozenset = frozenset()) -> list[dict]:
    """Each component of the university's scheme as it is, with the outcomes it assesses by its kind; every outcome is
    assessed by a component other than the exam (the nearest colloquium by week, else the first component). A colloquium
    assesses the outcomes taught since the previous one's week; the lab report (``practical``) by the practice component,
    never by a colloquium's span, an independent work or the exam (by the nearest component when the scheme has none)."""
    ids = [o["id"] for o in outcomes]
    theory = [i for i in ids if i not in practical]
    level = {o["id"]: o["bloom"] for o in outcomes}
    taught = {i: [p["week"] for p in plan if i in p["outcomes"]] for i in ids}
    first = {i: min(taught[i], default=99) for i in ids}
    cweek = {p["colloq"]: p["week"] for p in plan if p.get("colloq")}
    out, prev = [], 0
    # the independent works split the outcomes in the order they are taught, k-th work the k-th share, not all the last ones
    works = [x["name"] for x in grading["components"] if re.search("serbest|project|layihe", _fold(x["name"]))]
    by_first = sorted(theory, key=lambda i: (first[i], ids.index(i)))
    for x in grading["components"]:
        name, f = x["name"], _fold(x["name"])
        week = cweek.get(name)
        if x.get("attendance") or "davamiyyet" in f or "attendance" in f:
            got = []
        elif week:
            got = [i for i in theory if any(prev <= w < week for w in taught[i])]    # the previous colloquium's week taught on
            prev = week
        elif "laborator" in f or "mesgele" in f:
            got = [i for i in ids if level[i] in ("apply", "analyze", "evaluate", "create")] if labs else []
        elif "serbest" in f or "project" in f or "layihe" in f:
            k, n = works.index(name), len(works)
            got = by_first[k * len(theory) // n:(k + 1) * len(theory) // n] or theory[-1:]
        else:
            got = [i for i in theory if level[i] in ("remember", "understand", "apply")]
        out.append({"name": name, "kind": "attendance" if x.get("attendance") else "component", "weight": float(x["max"]), "outcomes": got,
                    **({"week": week} if week else {})})
    for i in ids:
        if not any(i in a["outcomes"] for a in out):
            cands = [a for a in out if a["kind"] != "attendance"]
            if cands:
                best = min(cands, key=lambda a: abs(a.get("week", 99) - first[i]))
                best["outcomes"].append(i)
    for a in out:
        a["outcomes"] = [i for i in ids if i in a["outcomes"]]
        a.pop("week", None)
    return out + [{"name": grading["exam"]["name"], "kind": "exam", "weight": float(grading["exam"]["max"]), "outcomes": theory}]


def initial(generated: dict, rules: dict, imported: dict, prerequisites: list) -> dict:
    """A first draft from the syllabus assistant's output (``r_academy.build_syllabus``, or a syllabus saved before
    Task 23 in the same shape): outcomes get codes (a dict keeps the assistant's Bloom level and its lecture), each
    outcome is linked to its lecture's weeks and to the components that assess it, the workload is Forma №3's hours
    (else the assistant's from the timetable). The teacher edits it before the first save."""
    grading = rules["grading"]
    outcomes: list[dict] = []
    lec_of: dict[str, int | str | None] = {}
    for x in generated.get("outcomes", []):
        if isinstance(x, dict):
            text, bloom = x.get("text"), x.get("bloom")
            if not isinstance(text, str) or len(text.strip()) < 8:
                continue
            bloom = bloom if bloom in BLOOM else "understand"
        elif isinstance(x, str) and len(x.strip()) >= 10:
            text, bloom = x, "understand" if not outcomes else "apply"
        else:
            continue
        oid = f"N{len(outcomes) + 1}"
        outcomes.append({"id": oid, "text": text[:500], "bloom": bloom})
        lec = x.get("lec") if isinstance(x, dict) else None
        lec_of[oid] = lec if (isinstance(lec, int) and not isinstance(lec, bool)) or lec == "lab" else None
        if len(outcomes) == 20:
            break
    plan: list[dict] = [{"week": int(p["week"]), "topic": str(p.get("topic") or "")[:300], "outcomes": [], "activity": str(p.get("activity") or "")[:500],
                         "lec": p.get("lec"), "colloq": p.get("colloq"), "lab": bool(p.get("lab"))}
                        for p in generated.get("plan", []) if isinstance(p, dict) and isinstance(p.get("week"), int) and 1 <= p["week"] <= 30][:30]
    plan.sort(key=lambda p: p["week"])
    last = plan[-1]["week"] if plan else 0
    teach = [p["week"] for p in plan if p["week"] != last]      # the last week reviews; a colloquium's week teaches (C13)
    if not any("lec" in p for p in generated.get("plan", []) if isinstance(p, dict)):
        teach = [p["week"] for p in plan]       # a syllabus saved before Task 23: its outcomes spread over its weeks
    _links(outcomes, plan, lec_of, teach)
    hours = (generated.get("workload") or {}).get("hours") or {}
    # a "Laboratoriya / məşğələ" component assesses practice: lab or seminar hours, not only labs
    labs = bool(any((imported or {}).get(k) or hours.get(k) for k in ("lab", "seminar")))
    assessment = _assess(grading, outcomes, plan, labs, frozenset(i for i, x in lec_of.items() if x == "lab"))
    for p in plan:
        for k in ("lec", "colloq", "lab"):
            p.pop(k, None)
    for p in plan:       # a week with no topic in the data is kept and says so, never a hole in the 15 weeks
        if len(p["topic"].strip()) < 3:
            p["topic"], p["outcomes"] = NO_TOPIC, []
    literature =[{"title": str(m)[:500], "kind": "extra"} for m in generated.get("materials", [])
                  if len(str(m)) >= 3 and not str(m).startswith("[")][:50]
    w = generated.get("workload") or {}
    contact = dict(imported) if imported else {k: float(v) for k, v in hours.items() if k in UNIT_WORKLOAD.values()}
    total, given = float(w.get("total") or 0), sum(contact.values())
    return {"aim": "", "description": str(generated.get("description") or "")[:4000], "outcomes": outcomes, "plan": plan, "assessment": assessment,
            "rules": {"attendance_limit": float(rules["attendance"]["limit_percent"]),
                      "ai_policy": rules.get("ai_policy") if rules.get("ai_policy") in AI_POLICIES else "limited", "late_policy": "", "ai_note": ""},
            "prerequisites": [p if isinstance(p, dict) else p[:200] for p in prerequisites if p][:20], "literature": literature,
            "workload": {**{k: 0.0 for k in WORKLOAD}, **contact, "independent": max(total - given, 0.0)}}


# ---------------------------------------------------------------- approval and publication (Task 25)
# action: (the status it starts from, the status it leads to, the role that takes it). Only the next role moves a
# version on; a return goes back to the teacher with a comment and the teacher saves a new version.
# A new submission withdraws the course's earlier submitted or approved version (``withdrawn``, step ``withdraw``): only
# the current version is decided on (the latest submitted, approved or published one).
STEPS = {
    "submit": (("draft",), "submitted", "teacher"),
    "approve": (("submitted",), "approved", "dept_head"),
    "publish": (("approved",), "published", "academic_office"),
    "return": (("submitted", "approved"), "returned", None),          # dept_head from submitted, academic_office from approved
}
RETURNS_BY = {"submitted": "dept_head", "approved": "academic_office"}
TUTOR = {"allowed": (("socratic", "explain", "practice"), 0), "limited": (("socratic", "practice"), 0), "forbidden": (("socratic",), 1)}


def step(status: str, action: str, role: str) -> str | None:
    """The status ``action`` by ``role`` leads to from ``status``, or None when it is not that role's step."""
    found = STEPS.get(action)
    if not found or status not in found[0]:
        return None
    who = RETURNS_BY.get(status) if action == "return" else found[2]
    return found[1] if who == role else None


# the statuses a version is in once a role's step on it was taken (by this role or a later one): a second click, or a
# page read before another reviewer acted, is told that the version moved on (409), not that the step is not theirs
DONE = {"submit": ("submitted", "approved", "published"), "approve": ("approved", "published", "returned"),
        "publish": ("published", "returned"), "return": ("returned",)}


def moved_on(status: str, action: str, role: str) -> bool:
    """The version already passed ``role``'s ``action``: it is no longer this role's to take (409)."""
    takers = set(RETURNS_BY.values()) if action == "return" else {STEPS[action][2]} if action in STEPS else set()
    return role in takers and status in DONE.get(action, ())


def course_grading(data: dict, grading: dict) -> dict:
    """The course's grading scheme from a syllabus, in the university's format (``tenant.grading``): its components and
    exam; the pass mark, the letter scale and the exam minimum stay the university's."""
    comps = [{"name": a["name"], "max": a["weight"], **({"attendance": True} if a["kind"] == "attendance" else {})}
             for a in data["assessment"] if a["kind"] != "exam"]
    exam = next(a for a in data["assessment"] if a["kind"] == "exam")
    return {"components": comps, "exam": {"name": exam["name"], "max": exam["weight"], "min": grading["exam"]["min"]}}


def answered_return(decided: list[dict], version: int) -> dict | None:
    """The latest returned version before ``version``: what a resubmission answers. A return that an approval or a
    publication has answered since is not (F3), the approval of a version withdrawn later included. ``decided``: the
    course's decided versions ({version, status, approved}); a withdrawn version is never a return."""
    floor = max((d["version"] for d in decided if d["version"] < version and (d["status"] in ("approved", "published")
                                                                             or (d["status"] == "withdrawn" and d.get("approved")))), default=0)
    back = [d for d in decided if d["status"] == "returned" and floor < d["version"] < version]
    return max(back, key=lambda d: d["version"]) if back else None


def tutor_modes(ai_policy: str) -> tuple[tuple[str, ...], int]:
    """The tutor's modes and lock from the syllabus's AI policy: forbidden leaves only the Socratic mode, which never
    gives a final answer, and locks it; limited drops the explaining mode."""
    return TUTOR.get(ai_policy, TUTOR["limited"])


def diff(a: dict, b: dict) -> list[dict]:
    """What changed from version ``a`` to version ``b``, section by section: [{section, change, key, before, after}]. A
    version saved before the aim field has none: an empty aim is no change."""
    out: list[dict] = []
    if (a.get("aim") or "") != (b.get("aim") or ""):
        out.append({"section": "aim", "change": "changed", "key": "aim", "before": a.get("aim") or "", "after": b.get("aim") or ""})

    def keyed(section, key):
        xs = {str(x[key]): x for x in a.get(section, [])}
        ys = {str(y[key]): y for y in b.get(section, [])}
        for k in xs.keys() | ys.keys():
            if xs.get(k) != ys.get(k):
                out.append({"section": section, "change": "added" if k not in xs else "removed" if k not in ys else "changed",
                            "key": k, "before": xs.get(k), "after": ys.get(k)})
    keyed("outcomes", "id")
    keyed("plan", "week")
    keyed("assessment", "name")
    keyed("literature", "title")
    for section in ("description", "rules", "prerequisites", "workload"):
        if a.get(section) != b.get(section):
            out.append({"section": section, "change": "changed", "key": section, "before": a.get(section), "after": b.get(section)})
    order = {s: i for i, s in enumerate(SECTIONS)}
    # week 2 before 10; isdecimal, not isdigit: int() refuses superscript digits such as «²³⁴» (audit SYL-D1)
    return sorted(out, key=lambda x: (order[x["section"]], (0, int(x["key"]), "") if str(x["key"]).isdecimal() else (1, 0, str(x["key"]))))


def _lower(s: str) -> str:
    return str(s).replace("İ", "i").replace("I", "ı").lower()


def _words(text: str, phrases) -> list[str]:
    """The phrases found in ``text`` as whole words, letter case aside."""
    t = _lower(text)
    return [w for w in phrases if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t)]


def verbs_of(text: str) -> dict[str, str]:
    """{verb: its Bloom level} of the measurable verbs an outcome uses."""
    return {v: level for level, vs in VERBS.items() for v in _words(text, vs)}


def unmeasurable(text: str) -> list[str]:
    """The verbs of ``UNMEASURABLE`` an outcome uses; «hesablaya bilir» (is able to compute) is not «bilir» (knows)."""
    return _words(re.sub(r"(\w[aə]) bilir(?!\w)", r"\1", _lower(text)), UNMEASURABLE)


KIND_LABEL = {"lecture": S_("Mühazirə"), "seminar": S_("Məşğələ"), "lab": S_("Laboratoriya")}


def _n(x) -> str:
    return f"{float(x):g}"


def checks(data: dict, tags: dict[str, list[dict]], credits=None, rules: dict | None = None, imported: dict | None = None) -> dict:
    """What the author fixes and the reviewer reads: ``items`` [{id, level, where, text}], one per finding, its level from
    ``CHECK_LEVELS`` (a block stops the submission and the publication, C2; a warning never does), and ``blocked``.
    The older keys stay for the screens that read them: the outcomes no week teaches (``untaught``), those no component
    assesses (``unassessed``), the outcomes whose Bloom level differs from a Bloom tag on them (``bloom``) and ``notes``.
    ``tags``: {outcome: [{key, code}, ...]}; ``credits`` and ``rules`` (tenant.load): the hours and weeks expected;
    ``imported``: Forma №3's hours. The university rule a saved version breaks today is the service's gate (``rule``)."""
    outcomes, plan, assessment = data.get("outcomes", []), data.get("plan", []), data.get("assessment", [])
    ids = [o["id"] for o in outcomes]
    taught = {x for p in plan for x in p.get("outcomes", [])}
    assessed = {x for a in assessment for x in a.get("outcomes", [])}
    bloom = [{"outcome": o["id"], "level": o["bloom"], "tags": codes} for o in outcomes
             if (codes := [t["code"] for t in tags.get(o["id"], []) if t.get("key") == "bloom" and t.get("code") != o["bloom"]])]
    level = {o["id"]: o["bloom"] for o in outcomes}
    items: list[dict] = []

    def add(kind: str, where: str, text: dict):
        items.append({"id": kind, "level": CHECK_LEVELS[kind], "where": where, "text": text})

    for i, o in enumerate(outcomes):
        oid = Lit(o["id"])
        if o["id"] not in taught:
            add("untaught", f"outcomes.{i}", E("{id}: həftəlik planın heç bir həftəsində tədris olunmur", id=oid))
        if o["id"] not in assessed:
            add("unassessed", f"outcomes.{i}", E("{id}: heç bir qiymətləndirmə komponentində yoxlanmır", id=oid))
        found = verbs_of(o.get("text", ""))
        if bad := unmeasurable(o.get("text", "")):
            add("verb_unmeasurable", f"outcomes.{i}.text", E("{id}: «{verb}» feli ölçülə bilən nəticə vermir", id=oid, verb=Lit(bad[0])))
        if len(found) > 1:
            add("verb_double", f"outcomes.{i}.text", E("{id}: nəticədə bir neçə fel var ({verbs}): bir nəticə bir bacarığı ölçür",
                                                       id=oid, verbs=Lit(", ".join(found))))
        if found and o["bloom"] not in found.values():
            add("verb_level", f"outcomes.{i}.bloom", E("{id}: «{verb}» feli nəticənin Bloom səviyyəsinə uyğun deyil", id=oid,
                                                       verb=Lit(next(iter(found)))))
    for b in bloom:
        add("bloom_tag", f"outcomes.{ids.index(b['outcome'])}.bloom",
            E("{id}: Bloom səviyyəsi ilə Bloom bəndi fərqlidir", id=Lit(b["outcome"])))
    for i, p in enumerate(plan):
        if p.get("topic") in PLACEHOLDERS:
            add("placeholder", f"plan.{i}.topic", E("Həftə {n}: mövzu yazılmayıb", n=p["week"]))

    notes = []
    for i, a in enumerate(assessment):
        if a.get("kind") == "component" and not a.get("outcomes"):
            notes.append(E("«{name}» komponenti heç bir nəticəni qiymətləndirmir", name=Lit(a["name"])))
            add("note", f"assessment.{i}.outcomes", notes[-1])
    quiz = [a for a in assessment if re.search("test|quiz|sinaq|viktorina", _fold(a.get("name", "")))]
    for i, o in enumerate(outcomes):
        by = [a for a in assessment if o["id"] in a.get("outcomes", []) and a.get("kind") != "exam"]
        if level[o["id"]] == "create" and by and all(a in quiz for a in by):
            notes.append(E("{id}: yaratma səviyyəli nəticə yalnız testlə qiymətləndirilir", id=o["id"]))
            add("note", f"outcomes.{i}.bloom", notes[-1])
    if not any(x.get("kind") == "main" for x in data.get("literature", [])):
        notes.append(E("Əsas dərslik göstərilməyib"))
        add("no_main_book", "literature", notes[-1])
    weeks_text = " ".join(_fold(p.get("topic", "") + " " + p.get("activity", "")) for p in plan)     # C13: an activity of its week
    for i, a in enumerate(assessment):
        if re.search("kollokvium|colloq", _fold(a["name"])) and _fold(a["name"]) not in weeks_text:
            notes.append(E("«{name}»: həftəni müəllim seçir", name=Lit(a["name"])))
            add("note", f"assessment.{i}.name", notes[-1])

    w = data.get("workload") or {}
    per = float(((rules or {}).get("syllabus") or {}).get("hours_per_credit") or 0)
    if credits and per:
        total, expected = round(sum(float(w.get(k) or 0) for k in WORKLOAD), 2), round(float(credits) * per, 2)
        if total != expected:
            add("hours_credit", "workload", E("İş yükü {total} saatdır: {credits} kredit üçün {expected} saat gözlənilir",
                                              total=_n(total), credits=_n(credits), expected=_n(expected)))
    n = int(((rules or {}).get("timetable") or {}).get("weeks_expected") or 0)
    if n and plan:
        weeks = {p["week"] for p in plan}
        if missing := [w_ for w_ in range(1, n + 1) if w_ not in weeks]:
            add("weeks_cover", "plan", E("Həftəlik planda bu həftələr yoxdur: {weeks} (semestr {n} həftədir)",
                                         weeks=Lit(", ".join(map(str, missing))), n=n))
        if extra := sorted(x for x in weeks if x > n):
            add("weeks_cover", "plan", E("Həftəlik planda semestrin {n} həftəsindən sonrakı həftələr var: {weeks}",
                                         weeks=Lit(", ".join(map(str, extra))), n=n))
    for d in workload_diff(w, imported or {}):
        add("forma3", f"workload.{d['kind']}", E("{kind}: sillabusda {syllabus} saat, Forma №3-də {imported} saat",
                                                 kind=KIND_LABEL[d["kind"]], syllabus=_n(d["syllabus"]), imported=_n(d["imported"])))
    return {"untaught": [i for i in ids if i not in taught], "unassessed": [i for i in ids if i not in assessed], "bloom": bloom,
            "notes": notes, "items": items, "blocked": any(x["level"] == "block" for x in items)}
