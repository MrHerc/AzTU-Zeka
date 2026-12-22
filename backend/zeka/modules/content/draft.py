"""A teaching document drafted from the course's own materials (Task 53, batch B: C-10, C-11, C-13).

- The source set (D-8, F6, SA-C29): the course's current, uploaded materials; never another course's, the FAQ (its
  sections are students' questions), a replaced version or a material a document published. A section of it is read
  again from the database at every use (the panel's «Əlavə et», a model's passages); the search runs inside it.
- The offline draft (D-13): sentences of the material as they are written (``engine.retrieve`` +
  ``engine.top_sentences``), one paragraph per material section with its citation, the material's formulas and term
  lines; a section the material says nothing about is a gap («materialda yoxdur: müəllim yazmalıdır», D-12). The safety
  section takes only a passage whose heading names safety (D-17, SA-C14). A block the teacher wrote, edited or confirmed
  stays; the new blocks go below it.
- The model (D-14..D-19, SA-C25..SA-C32): one section a call, only through ``ai.service`` (``gate``, ``reserve``,
  ``compose``: masking, the budget, the fixed instructions, ``check_output``), then this module's stricter check
  (``domain.strict``); a passage that tries to instruct the model or names a student of the course never goes (D-16,
  SA-C27). The call holds no write lock: the document's one open call is a claimed row (``assist_until``), and the result
  is written in a short transaction after it, the reach read again (SA-C05). A refused answer, a failed call or a closed
  model: the offline result and the reason. Each call: one ``ai_usage`` count, one ``ai_events`` row (kind ``content``)
  and one ``audit`` row ``content_ai`` (no text in any of them).
"""
from __future__ import annotations

import re
from datetime import timedelta

from ...core.i18n import E, S_, T3
from ...core.web import HTTPError
from ...legacy import engine
from ...legacy.store import J, audit, iso, now
from ..ai import service as ai
from ..qa import service as qa
from . import domain, repo, service

PER_HIT = 5                       # sentences of one material section in a paragraph
HITS = 4                          # material sections a section's draft quotes
FORMULAS = 2                      # formulas of one material section
ITEMS = 10                        # control questions
QUERY_MAX = 200
ASSIST_HOLD = timedelta(seconds=60)      # the open call's claim: the provider's own limit is 15 s
_HEADS = {                        # the material headings that fill a section of these modes (letters folded)
    "safety": domain.SAFETY_WORDS,
    "equipment": ("avadanliq", "cihaz", "qurgu", "levazimat", "proqram teminati", "equipment", "apparatus", "instrument",
                  "оборудован", "прибор"),
    "procedure": ("isin gedisi", "yerine yetirilme", "ardicillig", "prosedur", "procedure", "steps", "порядок", "ход работы"),
    "questions": ("sual", "ozunuyoxlama", "question", "вопрос"),
    "glossary": ("anlayis", "luget", "glossary", "concepts", "vocabulary", "понят", "термин"),
}
_EXAMPLE = re.compile(r"numune|misal|example|пример")
_QUESTION = {"az": "{t} nədir?", "en": "What is {t}?", "ru": "Что такое {t}?"}
# ---------------------------------------------------------------- the source set (C-10)
def allowed(c, cid: int) -> set[int]:
    return repo.source_materials(c, cid, qa.FAQ_FILE)


def search(cid: int, query: str, ids: set[int], k: int = HITS) -> list[dict]:
    """The source set's sections that answer ``query``: the course and the set are a filter inside the search, so no
    stage of it sees another section."""
    return engine.retrieve(engine.INDEX["chunks"], query, k, where=lambda m: m["course_id"] == cid and m["material_id"] in ids,
                           extra=engine.INDEX["tutor_terms"].docs.get(cid))


def _clean(text: str) -> str:
    return " ".join(ai.HIDDEN.sub("", text or "").split())


def cite_of(h: dict) -> dict:
    """The citation a block keeps (written by the server only, D-10)."""
    return {"chunk_id": h["id"], "material": h["material"], "section": h.get("section") or h.get("heading"),
            "page": h.get("page"), "anchor": h.get("anchor")}


class People:
    """SA-C27: the full names and student numbers of the course's students, read once per request."""

    def __init__(self, c, cid: int):
        words = set()
        for p in repo.enrolled_people(c, cid):
            parts = (p["full_name"] or "").split()
            if len(parts) >= 2:
                words |= {" ".join(parts), " ".join(parts[::-1])}
            if p["student_no"] and len(p["student_no"].strip()) >= 4:
                words.add(p["student_no"].strip())
        self.rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?!\w)",
                             re.I) if words else None

    def named(self, text: str) -> bool:
        return bool(self.rx and self.rx.search(text or ""))


def flag_of(h: dict, people: People) -> str | None:
    """Why a section never reaches a model: it tries to instruct it (D-16), or it names a student (SA-C27)."""
    if ai.injection(f"{h['material']}\n{h.get('heading') or ''}\n{h['text']}"):
        return "injection"
    return "personal" if people.named(h["text"]) else None


def _flag_out(h: dict, why: str) -> dict:
    return {"chunk_id": h["id"], "material": h["material"], "heading": h.get("heading"), "why": why}


def sources(c, user, did: int, q: str) -> dict:
    """The editor's source panel (2.3.5): the source set's sections for a search, with the flag of each one a model is
    never given."""
    ctx = service.reach(c, user, did)
    if ctx["role"] != "teacher":
        raise service._gone()
    q = " ".join((q or "").split())
    if not 2 <= len(q) <= QUERY_MAX or ai.HIDDEN.search(q):
        raise domain.Refused(E("Axtarış sözü 2–{n} simvol olmalıdır", n=QUERY_MAX), "q")
    cid = ctx["course"]["id"]
    people = People(c, cid)
    out = []
    for h in search(cid, q, allowed(c, cid), k=8):
        out.append({**cite_of(h), "heading": h.get("heading"), "text": _clean(engine.plain(h["text"]))[:600], "flag": flag_of(h, people)})
    return {"items": out}


def quote(c, user, did: int, sid: str, body) -> dict:
    """«Əlavə et»: a material section's sentences as a block of the section, with its citation (marked until the teacher
    confirms or edits it). The section is read again from the source set (SA-C29)."""
    ctx = service.reach(c, user, did, work=True)
    service._editor(ctx)
    rev = service._rev(body)
    chunk_id = body.integer("chunk_id", None, lo=1)
    cid = ctx["course"]["id"]
    h = repo.source_chunk(c, cid, chunk_id, qa.FAQ_FILE) if chunk_id else None
    work = J(ctx["doc"]["work"], {"sections": []})
    section = next((s for s in work["sections"] if s["id"] == sid), None)
    if h is None or section is None:
        raise service._gone()
    taken = domain.taken_ids(work)
    blocks = _paragraph(taken, h, engine.split_sentences(h["text"])) + _formulas(taken, h)
    if not blocks:
        raise HTTPError(409, "Bu hissədə köçürüləcək mətn yoxdur", code="empty")
    service._stale(ctx, rev)
    service._limit("content_save", user)
    ctx = service._locked(c, user, did, work=True)
    work = J(ctx["doc"]["work"], {"sections": []})
    for s in work["sections"]:
        if s["id"] == sid:
            s["blocks"] += blocks
    _fit(work)
    repo.mark_drafted(c, did, False)
    out = service._write(c, user, ctx, rev, work)
    audit(c, user["id"], "content_quote", "content_doc", f"#{did} · chunk #{h['id']}")
    return out


# ---------------------------------------------------------------- the offline draft (C-11)
def _join(sentences: list[str], sep: str) -> str:
    """Sentences as the material writes them, one after the other; one without a closing mark starts the next on a
    new line (a sentence is then never read as running into the next)."""
    out = ""
    for s in (x for x in (_clean(y) for y in sentences) if len(x) > 3):
        out += (sep if out and out[-1] in ".!?…" else "\n" if out else "") + s
    return out


def _paragraph(taken: set[str], h: dict, sentences: list[str], sep: str = " ") -> list[dict]:
    text = _join(sentences, sep)
    if not text:
        return []
    b = domain.block(taken, "text", "material", cite_of(h), text=text[:domain.TEXT_MAX])
    return [b] if domain.fits(b, ai.HIDDEN, ai.LATEX_OK) else []


def _braced(tex: str) -> str:
    """A material's plain «e^(−t/τ)» as TeX: a power or an index in round brackets is one group, written with braces."""
    out, ends, i = [], [], 0
    while i < len(tex):
        ch = tex[i]
        if ch in "^_" and tex[i + 1:i + 2] == "(" and _closes(tex, i + 1):
            out.append(ch + "{")
            ends.append("}")
            i += 2
            continue
        if ch == "(":
            ends.append(")")
        elif ch == ")" and ends:
            ch = ends.pop()
        out.append(ch)
        i += 1
    return "".join(out)


def _closes(tex: str, i: int) -> bool:
    """The bracket opened at ``i`` is closed further on."""
    depth = 0
    for ch in tex[i:]:
        depth += (ch == "(") - (ch == ")")
        if not depth:
            return True
    return False


def _formulas(taken: set[str], h: dict) -> list[dict]:
    out = []
    for f in engine.formulas(h["text"])[:FORMULAS]:
        b = domain.block(taken, "formula", "material", cite_of(h), tex=_braced(_clean(f)), caption="")
        if b["tex"] and domain.fits(b, ai.HIDDEN, ai.LATEX_OK):
            out.append(b)
    return out


def _heads(h: dict, mode: str) -> bool:
    """``section`` is the path from the material's title: for the terms only the section's own heading counts, or every
    section of a material called «… anlayışlar» would be a list of terms."""
    where = domain.fold(h.get("heading") or "" if mode == "glossary" else f"{h.get('heading') or ''} {h.get('section') or ''}")
    return any(w in where for w in _HEADS[mode])


class Plan:
    """What a draft of one document reads: the syllabus's topics and outcomes, the source set, the course's people; each
    week's search once."""

    def __init__(self, c, ctx: dict):
        self.c, self.cid = c, ctx["course"]["id"]
        pub = service._current_syllabus(c, self.cid)
        if pub is None:
            raise HTTPError(409, "Fənnin dərc olunmuş sillabusu yoxdur: sənəd sillabus əsasında hazırlanır", code="no_syllabus")
        self.syllabus = pub["data"]
        self.topics = domain.week_topics(self.syllabus)
        self.weeks = J(ctx["doc"]["weeks"], [])
        self.ids = allowed(c, self.cid)
        self.people = People(c, self.cid)
        self.flagged: dict[int, dict] = {}
        self._hits: dict[str, list[dict]] = {}
        self._all: list[dict] | None = None

    def topic(self, weeks: list[int]) -> str:
        return "; ".join(self.topics[w] for w in weeks if self.topics.get(w))

    def outcomes(self, weeks: list[int]) -> list[str]:
        return [o["text"] for o in domain.outcomes_of(self.syllabus, weeks)]

    def safe(self, hits: list[dict]) -> list[dict]:
        out = []
        for h in hits:
            why = flag_of(h, self.people)
            if why:
                self.flagged.setdefault(h["id"], _flag_out(h, why))
            else:
                out.append(h)
        return out

    def hits(self, query: str) -> list[dict]:
        query = " ".join(query.split())[:QUERY_MAX]
        if query not in self._hits:
            self._hits[query] = self.safe(search(self.cid, query, self.ids)) if query else []
        return self._hits[query]

    def topic_hits(self, w: int) -> list[dict]:
        """A week's sections: its topic's; when a term of the topic is in no material (a course's area named in the
        title: «Kinematika: …»), the part after the colon's; else its outcomes'. None of them found: none (a gap)."""
        topic = self.topics.get(w) or ""
        found = self.hits(topic)
        if not found and ":" in topic:
            found = self.hits(topic.split(":", 1)[1])
        if not found:
            served = {o for p in self.syllabus.get("plan", []) if p.get("week") == w for o in p.get("outcomes", [])}
            found = [h for o in self.syllabus.get("outcomes", []) if o["id"] in served for h in self.hits(o["text"])]
        return found

    def week_hits(self, weeks: list[int], every: bool = False) -> list[dict]:
        """The weeks' sections in their order; ``every``: each week's, however many weeks (a glossary's)."""
        seen, out = set(), []
        for w in weeks:
            for h in self.topic_hits(w):
                if h["id"] not in seen:
                    seen.add(h["id"])
                    out.append(h)
        return out if every else out[:HITS * max(1, min(len(weeks), 3))]

    def related(self, near: list[dict], keep) -> list[dict]:
        """The sections of the materials ``near`` names (the topic's own materials) that ``keep`` takes, in their order."""
        if self._all is None:
            self._all = repo.source_chunks(self.c, self.cid, qa.FAQ_FILE)
        mats = [h["material_id"] for h in near]
        found = [h for h in self._all if h["material_id"] in mats and keep(h)]
        return self.safe(sorted(found, key=lambda h: mats.index(h["material_id"])))

    def headed(self, mode: str, near: list[dict]) -> list[dict]:
        """The sections whose heading fits the mode: for safety any of the source set's (SA-C14), else only of the
        topic's own materials (a section the topic finds in no material is a gap)."""
        if mode == "safety":
            if self._all is None:
                self._all = repo.source_chunks(self.c, self.cid, qa.FAQ_FILE)
            return self.safe([h for h in self._all if _heads(h, mode)][:2])
        found = self.related(near, lambda h: _heads(h, mode))
        return found if mode == "glossary" else found[:2]


def fill(plan: Plan, section: dict, mode: str, taken: set[str]) -> tuple[list[dict], list[dict]]:
    """A section's new blocks from the material, and the material sections they quote. A gap when there is nothing."""
    weeks = domain.section_weeks(section, plan.weeks)
    topic = plan.topic(weeks)
    focus = " ".join([topic, *plan.outcomes(weeks)])
    blocks: list[dict] = []
    used: list[dict] = []
    if mode in ("text", "custom", "summary"):
        hits = plan.hits(section["title"]) if mode == "custom" else plan.week_hits(weeks)
        if mode == "summary":
            picked = engine.top_sentences(hits, focus, n=3, max_other=2)
            for i, h in enumerate(hits[:3]):
                blocks += _paragraph(taken, h, [s for hi, s in picked if hi == i])
        else:
            for h in hits[:HITS]:
                blocks += _paragraph(taken, h, engine.split_sentences(h["text"])[:PER_HIT])      # in order: a law stays with its statement
                blocks += _formulas(taken, h)
        used = hits
    elif mode in ("safety", "equipment", "procedure"):
        near = plan.week_hits(weeks) if mode != "safety" else []
        for h in plan.headed(mode, near):
            blocks += _paragraph(taken, h, engine.split_sentences(h["text"])[:8])
            used.append(h)
    elif mode == "calculations":
        hits = plan.week_hits(weeks)
        for h in plan.related(hits, lambda x: bool(engine.formulas(x["text"])) or bool(_EXAMPLE.search(domain.fold(x.get("heading") or "")))):
            got = _formulas(taken, h)
            if _EXAMPLE.search(domain.fold(h.get("heading") or "")):
                got = _paragraph(taken, h, engine.split_sentences(h["text"])[:6]) + got
            if got:
                blocks += got
                used.append(h)
            if len(used) >= HITS:
                break
    elif mode in ("concepts", "glossary"):
        hits = plan.week_hits(weeks, every=True)
        pool = hits + [h for h in plan.headed("glossary", hits) if h["id"] not in {x["id"] for x in hits}]
        seen: set[str] = set()
        for h in pool:
            pairs = [(t, d) for t, d in engine.glossary(h["text"]) if domain.fold(t) not in seen]
            seen |= {domain.fold(t) for t, _ in pairs}
            if pairs:
                blocks += _paragraph(taken, h, [f"{t} — {d}" for t, d in pairs], "\n")   # a term a line, as the material writes it
                used.append(h)
    elif mode == "questions":
        hits = plan.week_hits(weeks)
        for h in plan.headed("questions", hits):
            items = [{"text": q, "answer": ""} for q in (_clean(s) for s in engine.split_sentences(h["text"])) if q.endswith("?")][:ITEMS]
            if items:
                blocks.append(domain.block(taken, "questions", "material", cite_of(h), items=items))
                used.append(h)
        if not blocks:
            for h in hits + [h for h in plan.headed("glossary", hits) if h["id"] not in {x["id"] for x in hits}]:
                pairs = engine.glossary(h["text"])[:ITEMS]
                if pairs:
                    form = _QUESTION.get(engine.detect_lang(h["text"]) or "az", _QUESTION["az"])
                    items = [{"text": form.format(t=_clean(t)), "answer": _clean(d)} for t, d in pairs]
                    blocks.append(domain.block(taken, "questions", "material", cite_of(h), items=items))
                    used.append(h)
                if len(blocks) >= 2:
                    break
        blocks = [b for b in blocks if domain.fits(b, ai.HIDDEN, ai.LATEX_OK)]
    blocks = blocks[:max(domain.DRAFT_BLOCKS, 5 * len(weeks)) if mode == "glossary" else domain.DRAFT_BLOCKS]     # a guide's: each week's terms
    return (blocks or [domain.gap(taken)]), used


def _fit(work: dict):
    if sum(len(s["blocks"]) for s in work["sections"]) > domain.MAX_BLOCKS or domain.size(work) > domain.MAX_BYTES:
        raise HTTPError(409, E("Sənəd çox böyükdür (maks. {n} blok, {kb} KB)", n=domain.MAX_BLOCKS, kb=domain.MAX_BYTES // 1024),
                        code="too_big")


def _section(work: dict, sid) -> dict:
    s = next((x for x in work["sections"] if x["id"] == sid), None) if isinstance(sid, str) else None
    if s is None:
        raise service._gone()
    return s


def _report(section: dict, blocks: list[dict]) -> dict:
    return {"section": section["id"], "blocks": len(blocks), "gap": any(b["type"] == "gap" for b in blocks)}


def draft(c, user, did: int, body) -> dict:
    """«Materialdan qaralama»: the whole document, or one section (``section``: its id). The working copy is kept as a
    version first (reason generate); a block the teacher wrote, edited or confirmed stays, the new ones go below it."""
    ctx = service.reach(c, user, did, work=True)
    service._editor(ctx)
    rev = service._rev(body)
    sid = body.get("section")
    work = J(ctx["doc"]["work"], {"sections": []})
    targets = [_section(work, sid)] if sid is not None else work["sections"]
    if sid is not None and domain.draft_mode(targets[0]) is None:
        raise HTTPError(409, "Bu bölmə materialdan doldurulmur: onu sillabus, şablon və ya müəllif yazır", code="not_drafted")
    service._stale(ctx, rev)
    service._limit("content_draft", user)
    plan = Plan(c, ctx)
    taken = domain.taken_ids(work)
    new: dict[str, list[dict]] = {}
    for s in targets:
        mode = domain.draft_mode(s)
        if mode:
            new[s["id"]], _ = fill(plan, s, mode, taken)
    ctx = service._locked(c, user, did, work=True)
    service._stale(ctx, rev)
    old = J(ctx["doc"]["work"], {"sections": []})
    service._version(c, ctx["doc"], old, "generate", user["id"], iso(now()))
    for s_id, blocks in new.items():
        old, _ = domain.put_section(old, s_id, blocks)
    _fit(old)
    repo.mark_drafted(c, did, False)
    ctx["doc"]["assisted"] = 1
    out = service._write(c, user, ctx, rev, old)
    audit(c, user["id"], "content_draft", "content_doc", f"#{did} · {len(new)} section(s)")
    sections = {s["id"]: s for s in old["sections"]}
    return out | {"engine": "offline", "report": [_report(sections[k], v) for k, v in new.items()],
                  "flagged": list(plan.flagged.values())}


# ---------------------------------------------------------------- the model (C-13)
NOTES = {
    "closed": S_("AI modeli indi əlçatan deyil: bölmə materialdan oflayn dolduruldu."),
    "refused": S_("Modelin cavabı yoxlamadan keçmədi: bölmə materialdan oflayn dolduruldu."),
    "no_source": S_("Materialda bu bölmə üçün modelə göndərilə bilən hissə yoxdur: bölmə materialdan oflayn dolduruldu."),
}


def _ai_blocks(taken: set[str], parts: list[tuple[str, int]], hits: list[dict]) -> list[dict]:
    """A checked answer's sentences, consecutive ones citing the same passage as one paragraph with its citation."""
    out: list[dict] = []
    group: list[str] = []
    last = 0
    for sent, n in [*parts, ("", 0)]:
        if group and n != last:
            b = domain.block(taken, "text", "ai", cite_of(hits[last - 1]), text=" ".join(group)[:domain.TEXT_MAX])
            if not domain.fits(b, ai.HIDDEN, ai.LATEX_OK):
                return []
            out.append(b)
            group = []
        if sent:
            group.append(sent)
            last = n
    return out[:domain.DRAFT_BLOCKS]


def assist(c, user, did: int, sid: str, body) -> dict:
    """«AI ilə yaz»: one section, one model call (C-13). The body holds ``rev`` and, for an external model, ``ack`` (the
    teacher's confirmation that the material may leave, once a document, SA-C31): no instruction of the client's."""
    ctx = service.reach(c, user, did, work=True)
    service._editor(ctx)
    rev = service._rev(body)
    ack = body.get("ack") is True
    work = J(ctx["doc"]["work"], {"sections": []})
    section = _section(work, sid)
    if domain.is_safety(section):
        raise HTTPError(409, "Təhlükəsizlik qaydalarını model yazmır: bu bölməni yalnız material və ya müəllim doldurur", code="safety")
    mode = domain.draft_mode(section)
    if mode is None:
        raise HTTPError(409, "Bu bölmə materialdan doldurulmur: onu sillabus, şablon və ya müəllif yazır", code="not_drafted")
    service._stale(ctx, rev)
    service._limit("content_assist", user)
    service._limit("content_assist_hour", user)
    did, cid = ctx["doc"]["id"], ctx["course"]["id"]
    use, note = ai.gate(c, user)
    if use and ai.external() and not repo.acked(c, user["id"], did):
        if not ack:
            raise HTTPError(409, "Kurs materialının hissələri universitetin qoşduğu xarici AI xidmətinə göndəriləcək: təsdiq edin",
                            code="ack_required")
        with repo.own() as k:                        # the confirmation stands whatever the call does
            audit(k, user["id"], "content_ai_ack", "content_doc", f"#{did}")
    plan = Plan(c, ctx)
    taken = domain.taken_ids(work)
    if not use:
        return _finish(c, user, did, rev, sid, fill(plan, section, mode, taken)[0], plan, "offline", note or T3(NOTES["closed"]))
    at = now()
    with repo.own() as k:
        claimed = repo.claim_assist(k, did, iso(at + ASSIST_HOLD), iso(at))
    if not claimed:
        raise HTTPError(409, "Bu sənəd üçün model artıq işləyir: bir az gözləyin", code="busy")
    done = False
    try:
        ai.reserve(c, user, cid, "content")
        weeks = domain.section_weeks(section, plan.weeks)
        hits = plan.hits(section["title"]) if mode == "custom" else plan.week_hits(weeks)
        fresh = [repo.source_chunk(c, cid, h["id"], qa.FAQ_FILE) for h in hits]      # read again (SA-C29)
        srcs = plan.safe([h for h in fresh if h])[:ai.CONTENT_SOURCES]
        blocks: list[dict] = []
        call: dict | None = None
        if srcs:
            call = {"why": None, "sources": len(srcs), "model": None, "sha256": None}
            try:
                got = ai.compose(c, user, cid, section=domain.template_name(section), topic=plan.topic(weeks) or "-",
                                 outcomes=plan.outcomes(weeks),
                                 sources=[{"name": f"{h['material']} › {h['heading']}", "text": h["text"]} for h in srcs])
                text = got.pop("text")
                call |= got
                if text is not None:
                    sent = srcs[:got["sources"]]
                    parts, call["why"] = domain.strict(text, [f"{h['heading']} {h['text'][:ai.CONTENT_SOURCE]}" for h in sent],
                                                       engine.concept_keys)
                    blocks = _ai_blocks(taken, parts, sent) if parts else []
                    if parts and not blocks:
                        call["why"] = "size"
            except Exception as ex:  # noqa: BLE001  network, address, size, format: the offline engine writes the section
                call["why"], blocks = "failed", []
                note = T3("LLM əlçatan olmadı ({err}); bölmə materialdan oflayn dolduruldu.", err=ai.failure(ex))
        if call is not None:
            _called(user, did, cid, section, call, "ok" if blocks and not call["why"] else call["why"] or "refused")
        if blocks and call and not call["why"]:
            engine_used = "llm"
        else:
            blocks, _ = fill(plan, section, mode, taken)
            engine_used = "offline"
            if not srcs:
                note = T3(NOTES["no_source"])
            elif call and call["why"] != "failed":
                note = T3(NOTES["refused"])
        out = _finish(c, user, did, rev, sid, blocks, plan, engine_used, note, release=True)
        done = True
        return out
    finally:
        if not done:                                 # the request's own write (if any) goes first: it holds the lock
            c.rollback()
            with repo.own() as k:
                repo.release_assist(k, did)


def _called(user, did: int, cid: int, section: dict, call: dict, flag: str):
    """The model's event and audit row (SA-C32) in their own short transaction as soon as it answered or failed: a
    result that is then not written (the reach ended, the text changed meanwhile) was still a call."""
    key = section.get("key") or "custom"
    with repo.own() as k:
        ai.content_event(k, user, cid, f"{did}:{key}", flag)
        audit(k, user["id"], "content_ai", "content_doc",
              f"#{did} · {key} · {flag} · {call.get('model') or '-'} · sources {call.get('sources', 0)} · sha256 {call.get('sha256') or '-'}")


def _finish(c, user, did: int, rev: int, sid: str, blocks: list[dict], plan: Plan, engine_used: str, note, release: bool = False) -> dict:
    """The section written in one short transaction after the call, the reach and the revision read again (SA-C05): the
    working copy kept as a version first."""
    ctx = service._locked(c, user, did, work=True)
    service._stale(ctx, rev)
    work = J(ctx["doc"]["work"], {"sections": []})
    section = _section(work, sid)
    service._version(c, ctx["doc"], work, "generate", user["id"], iso(now()))
    work, _ = domain.put_section(work, sid, blocks)
    _fit(work)
    llm = engine_used == "llm"
    repo.mark_drafted(c, did, llm)
    ctx["doc"]["assisted"], ctx["doc"]["llm"] = 1, max(int(ctx["doc"]["llm"]), int(llm))
    if release:
        repo.release_assist(c, did)
    out = service._write(c, user, ctx, rev, work)
    return out | {"engine": engine_used, "note": note, "report": [_report(section, blocks)], "flagged": list(plan.flagged.values())}
