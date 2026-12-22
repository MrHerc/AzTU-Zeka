"""Conversational layer of the demo AI: grounded tutor / campus answers and practice prompts.

All user-facing phrasing goes through ``S()`` so it is available in Azerbaijani, English and Russian.
Quotations from course material stay in the material's own language (and are always cited).
"""
from __future__ import annotations

import re
import secrets

from .engine import (Cites, _NUM_EXAMPLE, _is_example, _pick, _socratic_level, code_blocks, concept_keys, detect_lang,
                     example_parts, formulas, glossary, llm_chat, numbers, result_numbers, similarity, split_sentences, terms,
                     top_sentences)
from ..core.i18n import L, S, S_
from ..modules.ai import domain as ai_domain

_DIRECT = re.compile(r"(cavab\w* (de|yaz|ver|göstər)|hazır cavab|həll\w* (yaz|ver|de|göstər)|sadəcə cavab|tam həll|"
                     r"give me the answer|just (give|tell)( me)? the answer|full solution|solve it for me|"
                     r"дай(те)? ответ|просто ответ|полное решение|реши(те)? (за меня|задачу)|скажи(те)? ответ)", re.I)
_STUCK = re.compile(r"(?:bilmirəm|bilmədim|başa düşmədim|anlamadım|davam et|növbəti addım|ipucu ver|kömək et|"
                    r"i don'?t know|not sure|don'?t understand|next step|give me a hint|final (answer|number|result)|no hints|"
                    r"не знаю|не понимаю|дальше|подскажи|только ответ|без подсказок)", re.I)
_ATTEMPT_WORDS = re.compile(r"[^\W\d_]{2,}")


def follow_up(msg: str) -> bool:
    """A turn that only goes on with the topic before it (T-21): «give me the answer», «I don't know» (at most eight words),
    the student's own attempt (a number with at most three words). When such a turn finds no section of its own, the student's last question
    that finds one (of the four before it) is searched, so the ladder climbs on the same topic instead of answering «no
    source»."""
    words = len(_ATTEMPT_WORDS.findall(msg))
    if _DIRECT.search(msg) or _STUCK.search(msg):
        return words <= 8                    # a question of its own that also asks for the answer is no follow-up
    return bool(re.search(r"\d", msg)) and words <= 3


_GREET = re.compile(r"^(salam|hello|hi|hey|good (morning|afternoon|evening)|sabahınız xeyir|günortanız xeyir|axşamınız xeyir|"
                    r"привет|здравствуй(те)?|добрый (день|вечер)|доброе утро)\b", re.I)
_THANKS = re.compile(r"(sağ ol|təşəkkür|thank|спасибо|благодарю)", re.I)
LETTERS = "ABCD"


def compose_tutor(mode: str, question: str, hits: list[dict], history: list[dict], course: dict, lang: str = "az", *,
                  hints_only: bool = False, assignment_text: str = "", example_for=None, practice: dict | None = None,
                  banned: frozenset | set = frozenset()) -> dict:
    """Offline grounded answer. hits: [{id, heading, text, material, score}].

    Socratic: a ladder of four steps, one a turn while the topic stays (counted from the history, F12): a direction, the
    concept and its source, a partial step with a worked example's statement, then the material's worked example
    (statement and solution, cited); after it the teacher. «Give me the answer» climbs a step, it never skips to the end.
    Steps 1–3 never show what an example works out. ``hints_only`` (an open assignment, T-23): the fourth step only when
    the example is not like the assignment (``engine.similarity`` < 0.5), else the third again. ``example_for(topic)``:
    the course's worked example of the topic when no hit is one.
    Explain: 3–6 points, each cited, a formula or code, and a check question (``practice``: an approved practice question
    of the course, else a gap in a cited sentence; never from a chunk of ``banned``, SA-T20)."""
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    q = question.strip()
    if _GREET.match(q) and len(q) < 40:
        return {"text": s("Salam! Mən **{course}** fənni üzrə AI tutorunuzam.\n\n"
                          "- Cavablarım yalnız müəllimin yüklədiyi materiallara əsaslanır və hər birində mənbə göstərilir.\n"
                          "- **Sokratik** rejimdə hazır cavab vermirəm — mövzunu addım-addım birlikdə araşdırırıq.\n"
                          "- **İzah** rejimi mövzunu qısa izah edir, **Məşq** rejimi isə sual verib cavabınızı yoxlayır.\n\n"
                          "Hansı mövzudan başlayaq?", course=L(course["name"], lang)),
                "cites": [], "meta": {"mode": mode, "kind": "greeting"}}
    if _THANKS.search(q) and len(q) < 60:
        return {"text": s("Buyurun. Başqa sualınız olarsa, kömək etməyə hazıram. Mövzunu möhkəmləndirmək üçün **Məşq** rejimindən istifadə edə bilərsiniz."),
                "cites": [], "meta": {"mode": mode, "kind": "thanks"}}
    # common.search_chunks gives [] when no section holds the question (T-11, F14); a raw BM25 hit list keeps the old floor
    if not hits or ("coverage" not in hits[0] and hits[0]["score"] < 1.2):
        return {"text": s("Bu sualın cavabını fənn materiallarında tapmadım.\n\nDəqiqliyi "
                          "qorumaq üçün yalnız müəllimin yüklədiyi materiallara əsaslanıram. Sualı "
                          "başqa sözlərlə yazın və ya **«Müəllimə göndər»** düyməsi ilə müəllimə ünvanlayın."),
                "cites": [], "meta": {"mode": mode, "no_source": True}}

    # Concept passages first; worked examples are kept for the later hint step.
    concept = [h for h in hits if not _is_example(h)]
    examples = [h for h in hits if _is_example(h)]
    ordered = (concept + examples) or hits
    c = Cites(ordered)
    top = ordered[0]
    topic = re.sub(r"\s*\(\d+\)$", "", top["heading"])
    fs = [(i, f) for i, h in enumerate(ordered[:2]) for f in formulas(h["text"]) if not _is_example(h)]
    codes = [(i, cb) for i, h in enumerate(ordered[:2]) for cb in code_blocks(h["text"])]
    gl = [g for h in ordered[:2] for g in glossary(h["text"])]
    qset = set(terms(q))
    term = next((t for t, _ in gl if set(terms(t)) & qset), gl[0][0] if gl else None)

    if mode == "explain":
        # a problem's numbers (a graded test's question pasted in): the worked example's results are not quoted (SA-T44)
        hidden = set().union(*(result_numbers(h["text"]) for h in examples)) - numbers(q) if numbers(q) else set()
        sents = [x for x in top_sentences(ordered, q, 6, max_other=2) if not numbers(x[1]) & hidden]
        for sent in split_sentences(top["text"]):              # at least three points while the section has them
            if len(sents) >= 3:
                break
            if (0, sent) not in sents and not numbers(sent) & hidden:
                sents.append((0, sent))
        parts = [s("**{topic}** — materiallar əsasında qısa izah:", topic=topic) + "\n"]
        for hi, sent in sents:
            parts.append(f"- {sent} {c.ref(hi)}")
        if fs:
            hi, f = fs[0]
            parts.append("\n" + s("Əsas düstur:") + f"\n\n> {f}\n\n" + s("Mənbə: {ref}", ref=c.ref(hi)))
        elif codes:
            hi, cb = codes[0]
            parts.append("\n" + s("Nümunə kod {ref}:", ref=c.ref(hi)) + f"\n\n```python\n{cb}\n```")
        out = {"text": "\n".join(parts), "cites": c.order, "meta": {"mode": mode, "topic": topic}}
        return attach_check(out, practice or cloze(ordered, {x for _, x in sents}, banned), lang)

    # --- Socratic (default)
    level = _socratic_level(history, topic)
    direct = bool(_DIRECT.search(q))
    problem = bool(re.search(r"\d", q))
    intro = s("Sokratik rejimdə hazır cavab vermirəm — məqsəd məsələni özünüzün həll etməyinizdir. Gəlin addım-addım irəliləyək.") + "\n\n" if direct else ""
    example = examples[0] if examples else (example_for(topic) if example_for and level >= 2 else None)
    hidden = set().union(*(result_numbers(h["text"]) for h in [*examples, *([example] if example else [])])) - numbers(q)
    sents = [x for x in top_sentences(ordered, q, 3) if not numbers(x[1]) & hidden]
    hint_pool = [x for x in sents if not _NUM_EXAMPLE.search(x[1])] or sents
    hi, key = hint_pool[0] if hint_pool else (0, next((x for x in split_sentences(top["text"]) if not numbers(x) & hidden), topic)[:220])
    capped = level >= 3 and hints_only and (not example or similarity(example["text"], assignment_text) >= SIMILAR)
    if capped:
        level = 2
    if level == 0:
        if problem:
            ask = s("Məsələdə hansı kəmiyyətlər verilib və hansını tapmaq lazımdır? Onları ayrıca yazın və hansı qanunun tətbiq olunduğunu düşünün.")
        else:
            cw = term or topic
            ask = _pick([s("Sizcə, burada hansı qanun və ya qayda tətbiq olunur? **{c}** ilə necə bağlıdır?", c=cw),
                         s("**{c}** anlayışını öz sözlərinizlə necə izah edərdiniz?", c=cw),
                         s("**{c}** haqqında artıq nə bilirsiniz? Bir-iki cümlə ilə yazın.", c=cw)], q)
        text = intro + s("Gəlin birlikdə düşünək.\n\n**1-ci addım.** {ask}\n\n**İpucu.** Materialda deyilir: «{key}» {ref}\n\nCavabınızı "
                         "yazın — sonra növbəti addıma keçəcəyik.", ask=ask, key=key, ref=c.ref(hi))
    elif level == 1:
        if fs:
            fhi, f = fs[0]
            text = intro + s("Davam edək. **2-ci addım.** Mövzunun əsas əlaqəsi:\n\n> {f}\n\nMənbə: {ref}\n\n"
                             "Məlum qiymətləri yerinə qoysanız, nə alınır? Vahidlərə diqqət edin.", f=f, ref=c.ref(fhi))
        else:
            nxt = hint_pool[1] if len(hint_pool) > 1 else (hi, key)
            text = intro + s("Davam edək. **2-ci addım.** Bu fikrə diqqət edin: «{s}» {ref}\n\nBu, "
                             "sizin məsələnizə necə tətbiq olunur? Həll addımınızı yazın.", s=nxt[1], ref=c.ref(nxt[0]))
    elif level == 2:
        stated = " ".join(example_parts(example["text"])[0][:2]) if example else ""
        if example and stated:
            text = intro + s("**3-cü addım.** Materialdakı oxşar nümunənin şərtinə baxın: «{ex}» {ref}\n\nHəllə "
                             "baxmadan əvvəl eyni məntiqi öz məsələnizə tətbiq edin və nəticəni yazın — birlikdə yoxlayaq.",
                             ex=stated, ref=_ref(c, ordered, example))
        else:
            text = intro + s("**3-cü addım.** Əldə etdiklərinizi birləşdirib yekun nəticəni yazın. Vahidlərin uyğunluğunu və "
                             "qiymətin realistik olduğunu yoxlayın. Mənbəyə yenidən baxa bilərsiniz: {ref}", ref=c.ref(0))
        if capped:
            text += "\n\n" + s("Bu sual açıq tapşırığa aiddir: tutor yalnız istiqamət verir. Çətinlik çəkirsinizsə, "
                                 "**«Müəllimə göndər»** düyməsi ilə müəllimə yazın.")
    elif level == 3 and example:
        part_given, part_solved = example_parts(example["text"])
        text = intro + s("**4-cü addım.** Materialdakı işlənmiş nümunə {ref}:\n\n**Şərt.** {given}\n\n**Həll.** {solved}\n\n"
                         "İndi eyni addımları öz məsələnizdə təkrarlayın: hansı qiymətlər fərqlidir?",
                         ref=_ref(c, ordered, example), given=" ".join(part_given) or "—", solved=" ".join(part_solved) or "—")
    else:
        text = s("Yaxşı irəliləyirsiniz. Hələ əmin deyilsinizsə, həllinizi **«Müəllimə göndər»** düyməsi ilə müəllimə göndərin — o, "
                 "yoxlayıb şərh edəcək. Mövzunun qısa izahı üçün **İzah** rejiminə keçə bilərsiniz. {ref}", ref=c.ref(0))
    meta = {"mode": "socratic", "topic": topic, "level": level, "guardrail": direct}
    if hints_only:
        meta["hints_only"] = True
    return {"text": text, "cites": c.order, "meta": meta}


SIMILAR = 0.5          # a worked example this like an open assignment's text is not shown (T-21)


def topic_of(hits: list[dict]) -> str | None:
    """The topic an answer of these hits is about (``meta.topic``): the first concept section's title."""
    ordered = [h for h in hits if not _is_example(h)] or hits
    return re.sub(r"\s*\(\d+\)$", "", ordered[0]["heading"]) if ordered else None


def _ref(c: Cites, ordered: list[dict], hit: dict) -> str:
    """The citation of a hit that may come from outside the answer's hits (the course's worked example)."""
    if hit not in ordered:
        ordered.append(hit)
    return c.ref(ordered.index(hit))


_GAP_WORD = re.compile(r"(?:[A-Za-zƏəIıİiÖöÜüŞşÇçĞğА-Яа-яЁё]){5,}")


def cloze(hits: list[dict], used: set, banned: frozenset | set = frozenset()) -> dict | None:
    """A check question made of the material: a sentence of a cited section that the answer did not show, with one
    content word left out. The word is kept on the server only (``_answer``, SA-T25); a chunk a graded test asks about
    is never used (``banned``, SA-T20)."""
    for h in hits[:3]:
        if h["id"] in banned:
            continue
        for sent in split_sentences(h["text"]):
            if sent in used or len(sent) < 40 or len(sent) > 260 or numbers(sent):
                continue
            ws = [w for w in _GAP_WORD.findall(sent) if terms(w)]
            if not ws:
                continue
            word = max(ws, key=len)
            return {"kind": "cloze", "text": sent.replace(word, "_____", 1), "id": h["id"], "_answer": word}
    return None


def attach_check(result: dict, check: dict | None, lang: str) -> dict:
    """The explanation's «check yourself» question (T-21): its text after the answer, the question in ``meta.check``
    (a practice question by id, or a gap whose word stays on the server)."""
    if not check:
        return result
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    if check["kind"] == "question":
        body = format_practice(check["q"], lang)
        meta = {"kind": "question", "qid": check["q"]["id"]}
    else:
        body = s("Boşluğu doldurun: «{gap}»", gap=check["text"])
        meta = {"kind": "cloze", "id": check["id"], "_answer": check["_answer"]}
    result["text"] += "\n\n" + s("**Özünüzü yoxlayın:** {check}", check=body) + "\n\n" + s("Cavabınızı yazın və ya **«Keç»** yazıb davam edin.")
    result["meta"]["check"] = meta
    return result


def compose_campus(question: str, hits: list[dict], lang: str = "az") -> dict:
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    q = question.strip()
    if _GREET.match(q) and len(q) < 40:
        return {"text": s("Salam! Mən AzTU-nun kampus köməkçisiyəm. Arayışlar, qiymətləndirmə, akademik məzuniyyət, təqaüd və "
                          "digər qaydalar barədə suallarınızı cavablandırıram."), "cites": [], "actions": [], "meta": {"greeting": True}}
    if not hits or hits[0]["score"] < 1.0:
        return {"text": s("Bu barədə universitetin bilik bazasında məlumat tapılmadı. Sualınızı tədris hissəsinə **sərbəst ərizə** ilə göndərə bilərsiniz."),
                "cites": [], "actions": [{"type": "handoff", "label": s("Dəstək xidmətinə ötür")},     # with this conversation (Task 32)
                                         {"type": "request", "code": "free_application", "label": s("Sərbəst ərizə yaz")}],
                "meta": {"no_source": True}}
    c = Cites(hits)
    top = hits[0]
    parts = [f"**{top['heading']}**\n"]
    for hi, sent in top_sentences(hits[:2], q, 3):
        parts.append(f"- {sent} {c.ref(hi)}")
    actions = []
    if top.get("request"):
        actions.append({"type": "request", "code": top["request"], "label": top.get("action_label") or s("Müraciət et")})
        parts.append("\n" + s("Müraciəti buradan onlayn göndərə bilərsiniz:"))
    return {"text": "\n".join(parts), "cites": c.order, "actions": actions, "meta": {}}


CANARY = "zk-" + secrets.token_hex(6)      # in the model's instructions only: an answer holding it leaked them (T-24)
SOURCES, SOURCE_CHARS, RULES_CHARS, HISTORY_TURNS, TURN_CHARS = 4, 1500, 500, 6, 1000


class Refused(Exception):
    """A model's answer that did not pass ``ai.domain.check_output``: the offline engine answers instead."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def llm_tutor(mode: str, question: str, hits: list[dict], history: list[dict], course: dict, lang: str = "az", chat=None) -> dict:
    """The model's answer (T-24): fixed instructions (``ai.domain.system_text``: no course, person or material in them),
    then the data as blocks under a code made for this request: the course's name, the teacher's notes (≤500
    characters), at most 4 sources × 1500 characters, the last 6 turns of the history and the question, all in one user
    message; a turn that tries to instruct the model is left out, whoever's it is (SA-T14, SEC-T-3). The answer is checked before anyone sees it
    (citations, support in the sources, made-up numbers, the marker); a refusal raises ``Refused``. ``chat``: the
    question's own sender (``ai.service.sender``: masked, counted); without it the adapter, uncounted."""
    tag = secrets.token_hex(5)
    srcs = hits[:SOURCES]
    blocks = [f"ID {tag}", ai_domain.data_block(tag, "COURSE", L(course["name"], lang)),
              ai_domain.data_block(tag, "TEACHER_NOTES", (course.get("tutor_rules") or "-")[:RULES_CHARS])]
    for i, h in enumerate(srcs):
        blocks.append(ai_domain.data_block(tag, f"SOURCE {i + 1}", f"{h['material']} › {h['heading']}\n{h['text'][:SOURCE_CHARS]}"))
    # SEC-T-3: earlier turns are data blocks of the one user message too, never chat turns a model could take as
    # instructions; a turn of either role that tries to instruct is left out (an answer may quote a flagged source)
    turns = [m for m in history[-HISTORY_TURNS:] if m["role"] in ("user", "assistant") and not ai_domain.injection(m["content"])]
    for i, m in enumerate(turns):
        blocks.append(ai_domain.data_block(tag, f"EARLIER_{'STUDENT' if m['role'] == 'user' else 'TUTOR'} {i + 1}", m["content"][:TURN_CHARS]))
    blocks.append(ai_domain.data_block(tag, "QUESTION", question))
    msgs = [{"role": "user", "content": "\n\n".join(blocks)}]
    text = (chat or llm_chat)(ai_domain.system_text(mode, lang, CANARY), msgs)
    source_text = "\n".join(f"{h['heading']} {h['text'][:SOURCE_CHARS]}" for h in srcs)
    cross = (detect_lang(source_text) or "az") != lang          # another language than the sources: its known terms only
    clean, why = ai_domain.check_output(text, len(srcs), keys=lambda t: concept_keys(t, lex_only=cross), source_text=source_text,
                                        question=question, canary=CANARY, tag=tag, extra_numbers=course.get("tutor_rules") or "")
    if why or clean is None:
        raise Refused(why or "size")
    used = sorted({int(n) for n in re.findall(r"\[(\d{1,3})\]", clean)})
    order = [srcs[n - 1]["id"] for n in used]
    mapping = {str(n): str(i + 1) for i, n in enumerate(used)}
    clean = re.sub(r"\[(\d{1,3})\]", lambda m: f"[{mapping[str(int(m.group(1)))]}]", clean)
    return {"text": clean, "cites": order, "meta": {"mode": mode, "topic": topic_of(srcs), "engine": "llm"}}


def format_practice(q: dict, lang: str = "az") -> str:
    s = lambda text, **k: S(text, lang, **k)  # noqa: E731
    head = f"**{s('Məşq sualı')}** · {q.get('topic') or ''} · {s(q.get('bloom') or '')}\n\n{q['text']}\n"
    if q["qtype"] == "mcq":
        opts = "\n".join(f"- **{LETTERS[i]})** {o}" for i, o in enumerate(q["options"]))
        return f"{head}\n{opts}\n\n" + s("Cavabın hərfini yazın (məsələn, **B**).")
    if q["qtype"] == "tf":
        return f"{head}\n" + s("Cavabınızı yazın: **Doğru** və ya **Yanlış**.")
    return f"{head}\n" + (s("Cavabı ədəd kimi yazın ({unit}).", unit=q["unit"]) if q.get("unit") else s("Cavabı ədəd kimi yazın."))


NEXT_RX = re.compile(r"(davam|novbeti|bir de|yeni sual|sual ver|basla|mesq|next|continue|another|more|далее|дальше|ещ[её]|следующ|продолж)", re.I)
VOCAB = [S_("Doğru"), S_("Yanlış")]
MODES = {"socratic": S_("Sokratik"), "explain": S_("İzah"), "practice": S_("Məşq")}

# English / Russian keywords -> Azerbaijani terms used in the campus knowledge base (retrieval is Azerbaijani-aware).
_XLANG = [
    (r"certificate|reference letter|справк", "arayış"), (r"transcript|транскрипт|выписк", "transkript"),
    (r"academic leave|академическ", "akademik məzuniyyət"), (r"dormitor|hostel|общежит", "yataqxana"),
    (r"scholarship|stipend|стипенд", "təqaüd"), (r"absen|missed class|пропуск|прогул", "qayıb üzrlü"),
    (r"medical|sick|doctor|больни|медицин|врач", "həkim arayışı"), (r"exam|экзамен", "imtahan"),
    (r"resched|postpone|перенос", "imtahanın vaxtının dəyişdirilməsi"), (r"appeal|апелляц", "apellyasiya"),
    (r"student card|id card|студенческ", "tələbə bileti"), (r"tuition|fee|payment|оплат|плат", "təhsil haqqı"),
    (r"grade|score|mark|оценк|балл", "qiymətləndirmə bal"), (r"attendance|посещ", "davamiyyət"),
    (r"transfer|перевод", "köçürmə"), (r"leave|permission|отпуст|разрешен", "icazə"), (r"library|библиотек", "kitabxana"),
]


def expand_query(q: str) -> str:
    low = q.lower()
    extra = [az for rx, az in _XLANG if re.search(rx, low)]
    return q + (" " + " ".join(extra) if extra else "")
