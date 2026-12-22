"""AI engine for the demo.

* Azerbaijani-aware tokenisation (I/İ casing, diacritic folding, light suffix
  stripping + 5-character truncation stemming) and an in-memory BM25 index.
* Offline "demo engine": composes grounded answers (Socratic / explain /
  practice) from retrieved course passages, always with citations.
* Optional LLM provider (OpenAI-compatible, Azure OpenAI, Anthropic) through the adapter of modules/ai (Task 51);
  on any failure the demo engine is used instead.
* Rule-based quiz generation from course material (glossary + parametric
  engineering/programming/maths templates).
"""
from __future__ import annotations

import functools
import io
import json
import math
import random
import re
import threading
import zipfile
from collections import Counter
from pathlib import Path
# bandit B405: see _xml(): DTDs are refused before parsing
from xml.etree import ElementTree as ET  # nosec B405

from ..core.i18n import S_


ROOT = Path(__file__).resolve().parents[3]  # backend/zeka/legacy/ -> repo
CONTENT = ROOT / "content"                  # the product's own content (the tests move ROOT, never this)

# ---------------------------------------------------------------- text utils
_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans({"ə": "e", "ı": "i", "ö": "o", "ü": "u", "ş": "s", "ç": "c", "ğ": "g"})
_WORD = re.compile(r"[0-9a-zəıöüşçğа-яё]+")
STOP = set("""
və ilə bu bir da də ki üçün olan olur edir nə necə hansı nədir nədi mən sən o biz siz onlar çox daha
isə amma lakin ya yaxud kimi görə qədər sonra əvvəl hər bütün belə elə artıq yalnız deyil var yox
olaraq edilir olunur etmək olmaq izah et edin elə mənə sənə ona bunu onu bunun onun niyə harada
zəhmət xahiş salam edək edim bilərəm bilər bilərsən lazımdır lazım ver verin de deyin göstər
haqqında barədə arasında arasındakı nədən nəyə nəyi nəyin olmasa bilərsənmi bilərsinizmi edə edərsən edərsiniz edirəm
anlat başa düşmürəm hansılardır hansılar nələrdir nələr işləyir işləyirlər vaxt verir
mənim adım soyadım qrupu qrupum qrupdan nömrəm poçtum telefonum tel email
the a an is of to in and or what how why are was were be been do does did can could would should will on at for from
by with about into which who when where this that these those it its me my you your we our they their please explain
define describe tell give show between difference mean meaning
что такое как какой какая какие каков почему зачем где когда это этот эта эти в во на по с со из к о об от для и или а
но не ли же бы мне меня ты вы он она они объясни объясните расскажи расскажите скажи скажите пожалуйста между разница
чем является означает при
sadəcə cavab cavabı cavabını just answer only final просто дай дайте ответ ответь чему равна равно равен равны найди найдите
""".split())      # the last line: words that ask for an answer, never its topic (T-50)
_CASE = ("ndan", "nden", "dan", "den", "tan", "ten", "nda", "nde", "da", "de", "ta", "te", "nin", "nun")


def az_lower(s: str) -> str:
    return s.translate(_LOWER).lower()


def fold(s: str) -> str:
    return az_lower(s).translate(_FOLD)


_UNIT_NAMES = {"ω": "om", "v": "volt", "vt": "vatt", "w": "vatt", "hz": "hers", "hs": "hers", "a": "amper", "f": "farad"}
_UNIT = re.compile(r"(?<=\d)(?:\s?[kmµ]?(ω|v|vt|w|hz|hs)|\s[kmµ]?(a|f))(?![0-9a-zəıöüşçğ])")


def tokens(s: str) -> list[str]:
    """Words and numbers; a unit after a number is its name ("4 Ω" -> 4, om), so a problem's units find their topic."""
    low = _UNIT.sub(lambda m: " " + _UNIT_NAMES[m.group(1) or m.group(2)] + " ", az_lower(s))
    return _WORD.findall(low.replace("ω", " om "))


_RU_END = re.compile(r"(?:ами|ями|ого|его|ому|ему|ов|ев|ей|ой|ий|ый|ая|яя|ое|ее|ые|ие|ом|ем|ам|ям|ах|ях|[аяуюыиеоьйё])$")


@functools.lru_cache(maxsize=1 << 16)          # pure and called for every word of every search and answer (SA-T41)
def stem(tok: str) -> str:
    t = tok.translate(_FOLD)
    if t.isdigit():
        return t
    if len(t) >= 4 and "а" <= t[0] <= "я":
        t = _RU_END.sub("", t) or t                    # a Russian ending: «тока» and «ток» are one word (Task 51)
    if len(t) >= 6:
        for suf in _CASE:
            if t.endswith(suf) and len(t) - len(suf) >= 4:
                t = t[: -len(suf)]
                break
        for suf in ("lar", "ler"):
            if t.endswith(suf) and len(t) - 3 >= 3:
                t = t[:-3]
                break
    return t[:5] if len(t) > 5 else t


def words(s: str, drop_stop: bool = True) -> list[tuple[str, str]]:
    """(stem, folded word) of each content word."""
    out = []
    for t in tokens(s):
        if drop_stop and t in STOP:
            continue
        if len(t) < 2 and not t.isdigit():
            continue
        out.append((stem(t), t.translate(_FOLD)))
    return out


def terms(s: str, drop_stop: bool = True) -> list[str]:
    return [st for st, _ in words(s, drop_stop)]


_AZ_LETTERS = re.compile(r"[əğıƏĞ]")
_AZ_WORDS = set("nədir nədi necə niyə nə hansı haqqında üçün və ilə edir olur bu mənə izah nədən hesablanır".split())
_EN_WORDS = set("what how why is are the of does do explain define which when where can difference between".split())


def detect_lang(text: str) -> str | None:
    """The language a question is written in: 'ru' (mostly Cyrillic), 'az' (its letters or words), 'en' (its function
    words); None when the text does not say (the caller keeps the interface language). F22."""
    low = az_lower(text or "")
    cyr, lat = len(re.findall(r"[а-яё]", low)), len(re.findall(r"[a-zəıöüşçğ]", low))
    if cyr > lat:
        return "ru"
    words = set(re.findall(r"[a-zəıöüşçğ]+", low))
    if _AZ_LETTERS.search(text or "") or words & _AZ_WORDS:
        return "az"
    if words & _EN_WORDS:
        return "en"
    return None


def plain(md: str) -> str:
    """Strip light markdown for sentence processing."""
    s = re.sub(r"```.*?```", " ", md, flags=re.S)
    s = re.sub(r"^#+\s*", "", s, flags=re.M)
    s = re.sub(r"^>\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*[-*]\s+", "", s, flags=re.M)
    s = s.replace("**", "").replace("`", "")
    return s


def split_sentences(md: str) -> list[str]:
    text = re.sub(r"```.*?```", "\n", md, flags=re.S)
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith(">"):
            continue
        line = re.sub(r"^\s*[-*]\s+", "", line).replace("**", "").replace("`", "")
        for s in re.split(r"(?<=[.!?])\s+(?=[A-ZƏÖÜŞÇĞIİ0-9“«\"(])", line):
            s = s.strip()
            if len(s) > 3:
                out.append(s)
    return out


def formulas(md: str) -> list[str]:
    return [ln[1:].strip() for ln in md.splitlines() if ln.strip().startswith(">")]


def code_blocks(md: str) -> list[str]:
    return [m.strip("\n") for m in re.findall(r"```(?:\w+)?\n(.*?)```", md, flags=re.S)]


# ---------------------------------------------------------------- BM25 index
class BM25:
    """BM25 over stems, with postings: a search scores only the documents that hold one of its terms (Task 51: a search
    over 10 000 sections stays a few milliseconds)."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs: dict = {}
        self.df: Counter = Counter()
        self.post: dict[str, set] = {}
        self.total_len = 0
        self.lock = threading.Lock()

    def add(self, doc_id, text: str, meta: dict | None = None, boost: str = ""):
        tf = Counter(terms(text) + terms(boost) * 2)
        with self.lock:
            if doc_id in self.docs:
                self._remove(doc_id)
            self.docs[doc_id] = (tf, sum(tf.values()), meta or {})
            self.df.update(tf.keys())
            for t in tf:
                self.post.setdefault(t, set()).add(doc_id)
            self.total_len += sum(tf.values())

    def _remove(self, doc_id):
        tf, ln, _ = self.docs.pop(doc_id)
        self.df.subtract(tf.keys())
        for t in tf:
            ids = self.post.get(t)
            if ids is not None:
                ids.discard(doc_id)
                if not ids:
                    del self.post[t]
        self.total_len -= ln

    def remove(self, doc_id):
        with self.lock:
            if doc_id in self.docs:
                self._remove(doc_id)

    def idf(self, t: str) -> float:
        n, df = len(self.docs), self.df.get(t, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def search(self, query: str, k: int = 5, where=None) -> list[dict]:
        return self.search_weighted(dict.fromkeys(terms(query), 1.0), k, where)

    def search_weighted(self, q: dict[str, float], k: int = 5, where=None) -> list[dict]:
        """``q``: stem -> weight. The ``where`` filter runs on every candidate before it is scored."""
        if not q or not self.docs:
            return []
        with self.lock:                                         # a consistent view while another thread adds
            n = len(self.docs)
            avg = self.total_len / n if n else 1
            cands = set().union(*(self.post.get(t, ()) for t in q))
            docs = [(d, self.docs[d]) for d in cands]
            idf = {t: self.idf(t) for t in q}
        scores = []
        for doc_id, (tf, ln, meta) in docs:
            if where and not where(meta):
                continue
            s = 0.0
            for t, w in q.items():
                f = tf.get(t)
                if f:
                    s += w * idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / avg))
            if s > 0:
                scores.append((s, doc_id, meta))
        scores.sort(key=lambda x: (-x[0], x[1]))
        return [{"id": d, "score": round(s, 3), **m} for s, d, m in scores[:k]]


def coverage(index: BM25, query: str, doc_id) -> tuple[int, float]:
    """(how many distinct query terms the document has, their share of the query's idf weight)."""
    q = set(terms(query))
    doc = index.docs.get(doc_id)
    if not q or not doc:
        return 0, 0.0
    matched = [t for t in q if t in doc[0]]
    return len(matched), sum(index.idf(t) for t in matched) / sum(index.idf(t) for t in q)


# ---------------------------------------------------------------- hybrid retrieval (Task 51, T-11)
_PLACEHOLDER = re.compile(r"\[(?:E-POÇT|TELEFON|KART|FİN|AD)\]")
MAX_QUERY_TERMS = 64          # a question with its synonyms and translations searches at most this many stems (SA-T13)
COVER = 0.5                   # the share of the question's weight the best section must hold, or the answer is "no source" (F14)
COVER_MORE = 0.34             # ... and every further section
SAME_MATERIAL = 2             # sections of one material among the hits
_EXAMPLE_HEAD = re.compile(r"(?:nümunə|misal|example|worked example|пример)\b")
_GLOSSARY_HEAD = re.compile(r"(?:əsas anlayışlar|əsas lüğət|key vocabulary|key concepts|glossary|основные понятия)\b")
_DEFINE = re.compile(r"(nədir|nə deməkdir|nəyə deyilir|nə adlanır|what (is|are|does .* mean)|define|meaning of|что (такое|означает)|"
                     r"дайте определение)", re.I)
LEX_WEIGHT = 2.0              # a known technical term is the question's topic: it weighs twice its words
EXPANSION = 0.6               # a synonym's or a translation's weight beside the question's own words


class Groups:
    """Phrases that mean the same, matched on their stems: a synonym group, a technical term in az/en/ru, a course's own
    line. Every phrase is taken as written (never a pattern)."""

    def __init__(self, groups=()):
        self.alts: list[list[tuple]] = []
        self.by: dict[tuple, list[tuple[int, tuple]]] = {}
        self.hard: set[int] = set()            # technical terms: one no section holds means the material lacks the topic
        self.maxn = 1
        for g in groups:
            self.add(g)

    def add(self, phrases, hard: bool = False):
        alts: list[tuple] = []
        forms: list[tuple[tuple, tuple]] = []
        for p in phrases:
            ws = words(str(p))
            t = tuple(st for st, _ in ws)
            if t:
                forms.append((t, tuple(w for _, w in ws)))
                if t not in alts:
                    alts.append(t)
        if len(alts) < 2:
            return
        gi = len(self.alts)
        self.alts.append(alts)
        if hard:
            self.hard.add(gi)
        for t, w in forms:
            self.by.setdefault(t, []).append((gi, w))
            self.maxn = max(self.maxn, len(t))


def _same(a: tuple, b: tuple) -> bool:
    """Two phrases with the same stems are the same words, not just the same first five letters ("transformator" is no
    "transient"): each pair of words shares at least min(7, their lengths) first letters."""
    for x, y in zip(a, b, strict=True):
        n = 0
        while n < min(len(x), len(y)) and x[n] == y[n]:
            n += 1
        if n < min(7, len(x), len(y)) or (n < 7 and abs(len(x) - len(y)) > 3):     # "state" is no "statement"
            return False
    return True


def _read_json(name: str) -> dict:
    try:
        return json.loads((CONTENT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@functools.cache
def lexicon() -> Groups:
    """The general synonyms (content/synonyms.json) and the az/en/ru term list (content/terms-xl.json), loaded once."""
    g = Groups(x for x in _read_json("synonyms.json").get("groups", []) if isinstance(x, list))
    for t in _read_json("terms-xl.json").get("terms", []):
        g.add([*t.get("az", []), *t.get("en", []), *t.get("ru", [])], hard=t.get("field") != "general")
    return g


@functools.cache
def _term_words() -> dict[str, str]:
    """A stem of the term list's Azerbaijani words -> the word itself (the first one that has it)."""
    out: dict[str, str] = {}
    for t in _read_json("terms-xl.json").get("terms", []):
        for phrase in t.get("az", []):
            for w in phrase.split():
                ts = terms(w)
                if len(ts) == 1:
                    out.setdefault(ts[0], w)
    return out


def term_label(stem: str) -> str:
    """How a stem kept of a question (``ai_events.terms``) reads on the teacher's insights page (T-30): the term list's
    word with that stem, else the stem itself marked as cut."""
    return _term_words().get(stem) or f"{stem}…"


TERM_LINES, TERM_CHARS = 200, 120
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def clean_terms(text: str) -> tuple[str, int | None]:
    """A course head's term lines, «termin = sinonim, sinonim» (T-12, SA-T13): control and direction characters dropped,
    blank lines dropped. Returns (the clean text, None) or ("", the number of the first bad line; 0: too many lines)."""
    lines = [re.sub(r"\s+", " ", _CTRL.sub("", ln)).strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    if len(lines) > TERM_LINES:
        return "", 0
    for n, ln in enumerate(lines, 1):
        head, eq, rest = ln.partition("=")
        if len(ln) > TERM_CHARS or not eq or not head.strip() or not [x for x in rest.split(",") if x.strip()]:
            return "", n
    return "\n".join(lines), None


def parse_terms(text: str) -> list[list[str]]:
    out = []
    for ln in (text or "").splitlines()[:TERM_LINES]:
        head, _, rest = ln[:TERM_CHARS].partition("=")
        out.append([x.strip() for x in [head, *rest.split(",")] if x.strip()])
    return out


class TermIndex:
    """The courses' own term lines (INDEX["tutor_terms"], doc id = course id), kept like a search index: changed through
    store.log_index, so every worker reads the same lines (T-12)."""

    def __init__(self):
        self.docs: dict[int, Groups] = {}
        self.lock = threading.Lock()

    def add(self, doc_id, text: str, meta: dict | None = None, boost: str = ""):
        g = Groups(parse_terms(text))
        with self.lock:
            if g.alts:
                self.docs[doc_id] = g
            else:
                self.docs.pop(doc_id, None)

    def remove(self, doc_id):
        with self.lock:
            self.docs.pop(doc_id, None)


def concepts(qw: list[tuple[str, str]], sources: list[Groups]) -> list[dict]:
    """The question's words (stem, folded word) grouped into concepts: the longest phrase any group knows, with every
    other way to say it."""
    out, i = [], 0
    qt, qf = [st for st, _ in qw], [w for _, w in qw]
    maxn = max((g.maxn for g in sources), default=1)
    while i < len(qt):
        for n in range(min(maxn, len(qt) - i), 0, -1):
            key = tuple(qt[i:i + n])
            found = [(g, gi) for g in sources for gi, w in g.by.get(key, ()) if _same(tuple(qf[i:i + n]), w)]
            if found or n == 1:
                others = sorted({a for g, gi in found for a in g.alts[gi]} - {key})
                out.append({"orig": key, "words": tuple(qf[i:i + n]), "alts": [key, *others],      # the question's own form first
                            "lex": bool(found), "hard": any(gi in g.hard for g, gi in found)})
                i += n
                break
    return out


def _weights(index: BM25, cs: list[dict], foreign: bool) -> list[float]:
    """A concept counts like its words in the question, at the idf of the first way of saying it the corpus holds; a
    number counts nothing (it is a problem's data, not its topic). A word no section holds counts like the question's
    other concepts on average (a question made only of such words has no source), half that in an English or Russian
    question (most often a verb or filler the term list does not translate: "what does … state"); a known term no
    section holds is marked ``absent``: the material does not cover it."""
    known: list[float | None] = []
    for c in cs:
        c["absent"] = False
        alt = next((a for a in c["alts"] if all(index.df.get(t, 0) > 0 for t in a)), None)
        known.append(sum(index.idf(t) for t in alt) / len(alt) * len(c["orig"]) if alt else None)
    present = [w for w, c in zip(known, cs, strict=True) if w is not None and not _digits(c)]
    mean = sum(present) / len(present) if present else 1.0
    most = max(present, default=1.0)
    out = []
    for w, c in zip(known, cs, strict=True):
        if _digits(c):
            w = 0.0
        elif c["lex"] and w is not None:
            w *= LEX_WEIGHT
        elif w is None:
            c["absent"] = True
            w = sum(index.idf(t) for t in c["orig"]) if c["lex"] else (0.5 * mean if foreign else most) * len(c["orig"])
        out.append(w)
    return out


def _digits(c: dict) -> bool:
    return all(t.isdigit() for t in c["orig"])


def _gap(seq: list[str], groups: list[set]) -> int | None:
    """The fewest words between two different matched concepts in a text (phrase proximity)."""
    last: dict[int, int] = {}
    best = None
    for pos, t in enumerate(seq):
        for ci, g in enumerate(groups):
            if t in g:
                for cj, p in last.items():
                    if cj != ci and (best is None or pos - p < best):
                        best = pos - p
                last[ci] = pos
    return best


def retrieve(index: BM25, query: str, k: int = 4, where=None, extra: Groups | None = None) -> list[dict]:
    """Hybrid retrieval: BM25 over the question's stems and their synonyms and translations (``lexicon()`` and the
    course's own ``extra`` lines), re-ranked by coverage, heading match and phrase proximity, at most ``SAME_MATERIAL``
    sections of one material. [] when the best section does not hold ``COVER`` of the question's weight or no content
    word: the honest "no source" (F14). ``where`` runs inside the BM25 search: nothing outside it is ever a candidate."""
    query = _PLACEHOLDER.sub(" ", mask_pii(query)[0])        # a phone, an e-mail or a name is never what is searched
    qw = list({st: (st, w) for st, w in reversed(words(query))}.values())[::-1]     # each stem once, its first word
    if not qw:
        return []
    cs = concepts(qw, [lexicon(), *([extra] if extra else [])])
    weights = dict.fromkeys((t for c in cs for t in c["orig"]), 1.0)
    for t in (t for c in cs for a in c["alts"] for t in a):
        if len(weights) >= MAX_QUERY_TERMS:
            break
        weights.setdefault(t, EXPANSION)
    cands = index.search_weighted(dict(list(weights.items())[:MAX_QUERY_TERMS]), max(24, k * 6), where)
    if not cands:
        return []
    foreign, numeric, define = detect_lang(query) in ("en", "ru"), bool(re.search(r"\d", query)), bool(_DEFINE.search(query))
    cw = _weights(index, cs, foreign)
    if any(c["absent"] and c["hard"] for c in cs) or not any(cw):
        return []                       # a known term no material has ("sinif" in a course without classes): no source
    total, top = sum(cw) or 1.0, cands[0]["score"] or 1.0
    for h in cands:
        doc = index.docs.get(h["id"])
        tf = doc[0] if doc else {}
        hit = [any(all(t in tf for t in a) for a in c["alts"]) for c in cs]
        head = set(terms(f"{h.get('heading') or ''} {h.get('section') or ''}"))
        h["bm25"], h["coverage"] = h["score"], round(sum(w for w, m in zip(cw, hit, strict=True) if m) / total, 3)
        h["content"] = any(m and (c["lex"] or any(len(t) >= 3 and not t.isdigit() for t in c["orig"])) for c, m in zip(cs, hit, strict=True))
        h["_hit"] = hit
        h["_rank"] = h["score"] / top + h["coverage"] + 0.3 * sum(w for w, c in zip(cw, cs, strict=True) if any(set(a) <= head for a in c["alts"])) / total
        if not numeric and _EXAMPLE_HEAD.match(az_lower(h.get("heading") or "")):
            h["_rank"] -= 0.3                                 # a question without numbers is answered by the concept first
        if not define and _GLOSSARY_HEAD.match(az_lower(h.get("heading") or "")):
            h["_rank"] -= 0.3                                 # «how», «why», «which»: the section of the rule, not the term list
    cands.sort(key=lambda h: (-h["_rank"], h["id"]))
    for h in cands[:8]:                                       # proximity only where it can change the order
        matched = [{t for a in c["alts"] for t in a} for c, m in zip(cs, h["_hit"], strict=True) if m]
        gap = _gap(terms(h.get("text") or ""), matched) if len(matched) >= 2 else None
        if gap is not None:
            h["_rank"] += 0.2 / (1 + max(0, gap - 1) / 3)
    cands.sort(key=lambda h: (-h["_rank"], h["id"]))
    out: list[dict] = []
    per: Counter = Counter()
    for h in cands:
        if len(out) >= k:
            break
        src = h.get("material_id", h["id"])
        if per[src] >= SAME_MATERIAL or not h["content"] or h["coverage"] < (COVER if not out else COVER_MORE):
            continue                                          # no section holding COVER of the question: "no source"
        per[src] += 1
        h["score"] = round(h.pop("_rank"), 3)
        h.pop("_hit")
        out.append(h)
    for h in cands:
        h.pop("_rank", None)
        h.pop("_hit", None)
    return out


INDEX: dict = {"chunks": BM25(), "campus": BM25(), "questions": BM25(), "tutor_terms": TermIndex()}
INDEX_SEQ = [0]                 # last index_changes.seq applied in this process (store.sync_indexes)
INDEX_SYNC = threading.Lock()

# ---------------------------------------------------------------- chunking
# Task 51 (T-10): a section knows where it is. A "## Slayd N: …" (pptx) or "## Səhifə N" (pdf) heading gives its page;
# the heading path is its section; its anchor is made here, never taken from the file as written (SA-T11).
PDF_PAGE = "Səhifə"            # a PDF page's section heading in the material's text, like a deck's "Slayd N: …"
PAGE_HEAD = re.compile(r"^(?:Slayd|Səhifə)\s+(\d{1,5})\b")
_SENT_END = re.compile(r"(?<=[.!?…])\s+(?=[A-ZƏÖÜŞÇĞIİА-ЯЁ0-9“«\"(])")
_PART = re.compile(r"\s*\(\d+\)$")
_SUB = re.compile(r"### (.+)")
_SUBS = re.compile(r"^### (.+)$", re.M)
SEP = " › "


def anchor_for(text: str, taken: set) -> str:
    """A slug of ``text`` ([a-z0-9-], at most 80 characters) not yet in ``taken``; it is added there."""
    base = re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")[:72].strip("-") or "s"
    a, n = base, 1
    while a in taken:
        n += 1
        a = f"{base}-{n}"
    taken.add(a)
    return a


def locate(title: str | None, heading: str, sub: str | None, taken: set) -> dict:
    """The page, section path and anchor of a section with this heading (and the ### heading it starts under)."""
    m = PAGE_HEAD.match(heading)
    head = _PART.sub("", heading)
    path = [p for p in (title, head if head != "Giriş" or not title else None, sub) if p]
    return {"page": int(m.group(1)) if m else None, "section": SEP.join(path)[:300] or head, "anchor": anchor_for(heading, taken)}


def _pieces(body: str, max_chars: int) -> list[tuple[str, str]]:
    """(text, separator before it): paragraphs, and a paragraph longer than ``max_chars`` cut at its sentence ends."""
    out: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", body):
        if not para.strip():
            continue
        if len(para) <= max_chars or para.lstrip().startswith(("```", ">")):
            out.append((para.strip(), "\n\n"))
            continue
        cur, sep = "", "\n\n"
        for s in _SENT_END.split(para.strip()):
            if cur and len(cur) + 1 + len(s) > max_chars:
                out.append((cur, sep))
                cur, sep = s, " "
            else:
                cur = f"{cur} {s}" if cur else s
        if cur:
            out.append((cur, sep))
    return out


def _last_sentence(text: str) -> str:
    tail = _SENT_END.split(text.strip())[-1].strip()
    return tail if 20 <= len(tail) <= 300 and "\n" not in tail and "```" not in tail and not tail.startswith((">", "#", "|")) else ""


def chunk_doc(md: str, max_chars: int = 1100, overlap: int = 1) -> list[dict]:
    """The sections of a material: [{heading, text, page, section, anchor}] in order. A section split at ## headings;
    a long one cut at paragraph, then sentence ends, each part ("Heading (2)") opening with the last sentence of the part
    before it when ``overlap`` (a question about the joint still finds one part that holds both sides)."""
    sections: list[tuple[str, str]] = []
    heading = "Giriş"
    buf: list[str] = []
    title = None
    for line in md.splitlines():
        if line.startswith("# ") and title is None:
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    out: list[dict] = []
    taken: set = set()

    def emit(h: str, text: str, sub: str | None):
        out.append({"heading": h, "text": text, **locate(title, h, sub, taken)})

    for h, body in sections:
        if len(body) <= max_chars:
            emit(h, body, m0.group(1).strip() if (m0 := _SUB.match(body)) else None)
            continue
        parts: list[str] = []
        cur = ""
        for piece, sep in _pieces(body, max_chars):
            if cur and len(cur) + len(piece) > max_chars and not _SUBS.fullmatch(cur.strip()):   # a ### line stays with its text
                parts.append(cur)
                tail = _last_sentence(cur) if overlap else ""
                cur = tail
                sep = " " if tail else ""
            cur = f"{cur}{sep if cur else ''}{piece}"
        if cur.strip():
            parts.append(cur)
        sub = None
        for i, text in enumerate(parts, 1):
            text = text.strip()
            m = _SUB.match(text)
            emit(f"{h} ({i})" if len(parts) > 1 else h, text, m.group(1).strip() if m else sub)
            subs = _SUBS.findall(text)
            sub = subs[-1].strip() if subs else sub          # the next part starts under the last ### of this one
    return out


def chunk_markdown(md: str, max_chars: int = 1100) -> list[tuple[str, str]]:
    """(heading, text) of each section, without the overlap: the shape callers before Task 51 read."""
    return [(p["heading"], p["text"]) for p in chunk_doc(md, max_chars, overlap=0)]


def glossary(md: str) -> list[tuple[str, str]]:
    pairs = []
    for line in md.splitlines():
        m = re.match(r"^\s*[-*]?\s*\*\*(.{2,60}?)\*\*\s*[—–-]\s+(.{12,})$", line)
        if not m:
            m = re.match(r"^\s*[-*]?\s*([A-ZƏÖÜŞÇĞİ][^—–\n]{1,50}?)\s+[—–]\s+(.{15,})$", line)
        if m:
            term = m.group(1).strip().strip("*")
            definition = m.group(2).strip()
            pairs.append((term, definition))
    return pairs


# ---------------------------------------------------------------- extraction
# Office files are untrusted ZIP archives: members are read with a size cap (zip bombs) and XML with a DTD is refused
# (entity expansion). ElementTree never resolves external entities, so with no DTD there is nothing to expand.
MAX_MEMBER = 20 * 1024 * 1024
MAX_ARCHIVE = 60 * 1024 * 1024
MAX_SLIDES = 400
_BAD_OFFICE = "Fayldan mətn çıxarmaq mümkün olmadı"


def _zip_read(z: zipfile.ZipFile, name: str, budget: list) -> bytes:
    info = z.getinfo(name)
    if info.file_size > MAX_MEMBER:
        raise ValueError(_BAD_OFFICE)
    with z.open(info) as f:
        data = f.read(MAX_MEMBER + 1)
    budget[0] -= len(data)
    if len(data) > MAX_MEMBER or budget[0] < 0:
        raise ValueError(_BAD_OFFICE)
    return data


def _xml(data: bytes):
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError(_BAD_OFFICE)
    # bandit B314: DTDs rejected above; ElementTree does not fetch external entities
    return ET.fromstring(data)  # nosec B314


def _xml_text(data: bytes, para_tag: str, text_tag: str) -> list[str]:
    root = _xml(data)
    paras = []
    for p in root.iter():
        if p.tag.endswith("}" + para_tag):
            txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}" + text_tag))
            if txt.strip():
                paras.append(txt.strip())
    return paras


def extract_text(filename: str, data: bytes) -> str:
    """Return markdown-ish text from .md/.txt/.docx/.pptx/.pdf."""
    ext = Path(filename).suffix.lower()
    if ext in (".md", ".txt"):
        for enc in ("utf-8-sig", "cp1254", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = _zip_read(z, "word/document.xml", [MAX_ARCHIVE])
        root = _xml(xml)
        lines: list[str] = []
        for p in root.iter():
            if not p.tag.endswith("}p"):
                continue
            style = ""
            for s in p.iter():
                if s.tag.endswith("}pStyle"):
                    style = next((v for k, v in s.attrib.items() if k.endswith("}val")), "")
            txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")).strip()
            if not txt:
                continue
            if style.lower().startswith(("heading1", "title")):
                lines.append(f"# {txt}" if not lines else f"## {txt}")
            elif style.lower().startswith("heading"):
                lines.append(f"## {txt}")
            else:
                lines.append(txt)
            lines.append("")
        return "\n".join(lines)
    if ext == ".pptx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = sorted(
                (n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                key=lambda n: int(re.findall(r"\d+", n)[-1]),
            )[:MAX_SLIDES]
            out, budget = [], [MAX_ARCHIVE]
            for i, n in enumerate(names, 1):
                paras = _xml_text(_zip_read(z, n, budget), "p", "t")
                if not paras:
                    continue
                out.append(f"## Slayd {i}: {paras[0]}")
                out.extend(paras[1:])
                out.append("")
        return "\n".join(out)
    if ext == ".pdf":
        return _pdf_text(data)
    raise ValueError("Dəstəklənməyən fayl növü. Material faylı: .docx, .pptx, .pdf, .txt, .md")


_PDF_REFUSED = {"encrypted": S_("PDF şifrələnib: şifrəsiz nüsxəsini yükləyin"),
                "pages": S_("PDF-də səhifə həddən çoxdur: faylı hissələrə bölüb yükləyin"),
                "unreadable": S_("Fayldan mətn çıxarılmadı")}


def _pdf_text(data: bytes) -> str:
    """A PDF material read in the limited child process (T-13, SA-T12): a "## Səhifə N" section per page with text, so
    each section carries its page. A scan (no text), an encrypted file or a hostile one is a ValueError with the reason."""
    from . import pdftext
    pages, why = pdftext.material_pages(data)
    if pages is None:
        raise ValueError(_PDF_REFUSED[why])
    out = []
    for n, text in enumerate(pages, 1):
        body = "\n".join(re.sub(r"^\s*#+", "", ln) for ln in text.splitlines()).strip()   # a page's "#" is not a heading
        if body:
            out += [f"## {PDF_PAGE} {n}", "", body, ""]
    return "\n".join(out)


# ---------------------------------------------------------------- privacy
_PII = [
    ("E-POÇT", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
    ("TELEFON", re.compile(r"(?:\+?994|0)[\s-]?(?:10|12|50|51|55|60|70|77|99)[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}")),
    ("KART", re.compile(r"\b(?:\d[ -]?){15,18}\d\b")),
    ("FİN", re.compile(r"\b(?=[0-9A-Z]{7}\b)(?=[0-9A-Z]*\d)(?=[0-9A-Z]*[A-Z])[0-9A-Z]{7}\b")),
]


def mask_pii(text: str) -> tuple[str, list[str]]:
    found = []
    for label, rx in _PII:
        if rx.search(text):
            found.append(label)
            text = rx.sub(f"[{label}]", text)
    return text, found


# ---------------------------------------------------------------- LLM client
# The provider adapter, its limits and its accounting are the AI module's (Task 51, modules/ai); these names stay.
def llm_config() -> dict:
    from ..modules.ai import service as ai          # here: the AI module reads this module's ROOT and masking
    return ai.config()


def external_allowed() -> bool:
    """Task 49 (I-32, SA-36): in prod no text leaves for an external AI unless the operator opened it with ZEKA_EXTERNAL_LLM=1."""
    from ..modules.ai import provider
    return provider.external_allowed()


def engine_info(c=None) -> dict:
    from ..modules.ai import service as ai
    return ai.engine_info(c)


def llm_chat(system: str, messages: list[dict], max_tokens: int = 900) -> str:
    """One call through the adapter, uncounted: a question of a person goes through ``ai.service.sender`` instead."""
    from ..modules.ai import provider
    c = llm_config()
    if not c["enabled"]:
        raise RuntimeError("LLM konfiqurasiya edilməyib")
    return provider.chat(c, system, messages, max_tokens)["text"]


# ---------------------------------------------------------------- answer helpers (used by tutor.py)


def _pick(options, seed):
    return options[sum(map(ord, seed)) % len(options)]


_EXAMPLE_WORD = re.compile(r"(?:nümunə|misal|example|пример)")


def _is_example(h) -> bool:
    """A worked example's section, by its heading in any of the three languages (F13)."""
    return bool(_EXAMPLE_WORD.search(az_lower(h.get("heading") or "")))


_NUM_EXAMPLE = re.compile(r"\d\s*(?:kΩ|Ω|V|A|Vt|µF|F|s)\b")
_SOLVING = re.compile(r"=|≈|(?<![\wəıöüşçğ])(?:olur|alınır|olar|tapırıq|cavab\w*|is|equals|gives|равн\w*|получаем|получается)(?![\wəıöüşçğ])", re.I)
NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")


def example_parts(text: str) -> tuple[list[str], list[str]]:
    """A worked example's statement (its first sentences, before the first one that works something out: an «=», «olur»,
    «alınır» ...) and its solution (the rest). The Socratic steps 1–3 show the statement only (T-21)."""
    sents = split_sentences(text)
    cut = next((i for i, s in enumerate(sents) if _SOLVING.search(s)), len(sents))
    return sents[:cut], sents[cut:]


def numbers(text: str) -> set[str]:
    """The numbers of a text, «1,5» and «1.5» alike."""
    return {n.replace(",", ".") for n in NUMBER.findall(text or "")}


def result_numbers(text: str) -> set[str]:
    """What a worked example works out: the numbers of its solution that its statement does not give."""
    given, solved = example_parts(text)
    return numbers(" ".join(solved)) - numbers(" ".join(given))


@functools.lru_cache(maxsize=4096)    # an open assignment's text is compared at every question (SA-T41); ``extra`` by identity
def concept_atoms(text: str, extra: Groups | None = None) -> tuple[frozenset[str], ...]:
    """The content concepts of a text, each as the stems of every way the term list and the course's lines say it
    (numbers left out): two texts share a concept when its sets meet, whatever language and phrasing each uses ("the
    capacitor's charging" and «kondensatorun dolması»; an English or Russian rewording of an assignment, SA-T23)."""
    qw = list({st: (st, w) for st, w in reversed(words(_PLACEHOLDER.sub(" ", text or "")))}.values())[::-1]
    return tuple(frozenset(t for a in c["alts"] for t in a if not t.isdigit()) for c in concepts(qw, [lexicon(), *([extra] if extra else [])])
                 if not _digits(c))


def concept_keys(text: str, extra: Groups | None = None, lex_only: bool = False) -> set[str]:
    """The content concepts of a text, each as one key the same in every language the term list knows (an English or
    Russian rewording of an Azerbaijani assignment has the same keys, SA-T23); numbers left out. ``lex_only``: the known
    terms only (a text in another language than its sources is compared on those)."""
    qw = list({st: (st, w) for st, w in reversed(words(_PLACEHOLDER.sub(" ", text or "")))}.values())[::-1]
    out = set()
    for c in concepts(qw, [lexicon(), *([extra] if extra else [])]):
        if _digits(c) or (lex_only and not c["lex"]):
            continue
        out.add(" ".join(min(c["alts"])) if c["lex"] else " ".join(c["orig"]))
    return out


def top_sentences(hits, query, n=3, max_other=1):
    """Pick the most relevant sentences, mostly from the best passage.

    Worked-example sentences (concrete numbers) are demoted unless the question
    itself contains numbers, so explanations stay conceptual and Socratic hints
    never leak a ready solution.
    """
    q = set(terms(query))
    has_num = bool(re.search(r"\d", query))
    cands = []
    for hi, h in enumerate(hits[:3]):
        ex = _is_example(h)
        for si, s in enumerate(split_sentences(h["text"])):
            overlap = len(set(terms(s)) & q)
            if overlap == 0 and not (hi == 0 and si == 0):
                continue
            score = overlap * 2.0 - hi * 2.2 - si * 0.05
            if " — " in s or "adlanır" in s or "deyilir" in s or "ifadə edir" in s or "bərabərdir" in s:
                score += 1.2
            if "=" in s:
                score += 0.6
            if len(s) < 25:
                score -= 2
            if ex:
                score -= 1.2
            if not has_num and _NUM_EXAMPLE.search(s):
                score -= 1.5
            cands.append((score, hi, si, s))
    cands.sort(key=lambda c: -c[0])
    picked, other = [], 0
    for cand in cands:
        if cand[1] != 0:
            if other >= max_other:
                continue
            other += 1
        picked.append(cand)
        if len(picked) >= n:
            break
    picked.sort(key=lambda c: (c[1], c[2]))
    return [(c[1], c[3]) for c in picked]


class Cites:
    def __init__(self, hits):
        self.hits, self.order = hits, []

    def ref(self, hit_index):
        cid = self.hits[hit_index]["id"]
        if cid not in self.order:
            self.order.append(cid)
        return f"[{self.order.index(cid) + 1}]"


def _socratic_level(history, topic):
    level = 0
    for m in reversed(history):
        if m["role"] != "assistant":
            continue
        meta = m.get("meta") or {}
        if meta.get("mode") == "socratic" and meta.get("topic") == topic:
            level += 1
        else:
            break
    return level


# ---------------------------------------------------------------- practice
LETTERS = "ABCD"


def parse_number(s: str):
    m = re.search(r"-?\d+(?:[.,]\d+)?", s)
    return float(m.group(0).replace(",", ".")) if m else None


def grade(q: dict, value) -> tuple[bool | None, str]:
    """Return (correct, normalized display of given answer). correct None = cannot parse."""
    qt = q["qtype"]
    if qt == "mcq":
        idx: int | None
        if isinstance(value, int):
            idx = value
        else:
            s = str(value).strip()
            m = re.search(r"\b([A-Da-d])\b", s) or re.match(r"^([A-Da-d])[).]?$", s)
            idx = LETTERS.index(m.group(1).upper()) if m else None
            if idx is None:
                for i, o in enumerate(q["options"]):
                    if fold(o) == fold(s):
                        idx = i
        if idx is None or not 0 <= idx < len(q["options"]):     # a negative index would silently pick the last option
            return None, str(value)
        return idx == int(q["answer"]), LETTERS[idx]
    if qt == "tf":
        if isinstance(value, bool):
            v = value
        else:
            f = fold(str(value))
            # the RU and EN pages ask for «Верно / Неверно» and "True / False", so those words count too
            pos = re.search(r"(dogru|duz|beli|true|\bhe\b|\bcorrect\b|\bверно\b|\bправда\b)", f)
            neg = re.search(r"(yanlis|sehv|xeyr|false|\bincorrect\b|\bневерно\b|\bложь\b)", f)
            negated = re.search(r"\b(deyil|not|не)\b", f)     # "doğru deyil" = false, "yanlış deyil" = true
            if pos and not neg:
                v = not negated
            elif neg and not pos:
                v = bool(negated)
            elif negated:
                v = False
            else:
                return None, str(value)
        return v == bool(q["answer"]), "Doğru" if v else "Yanlış"
    num = value if isinstance(value, (int, float)) else parse_number(str(value))
    if num is None:
        return None, str(value)
    ans = float(q["answer"])
    ok = abs(num - ans) <= max(0.02 * abs(ans), 0.011)
    return ok, f"{num:g}"


def answer_display(q: dict) -> str:
    if q["qtype"] == "mcq":
        return f"{LETTERS[int(q['answer'])]}) {q['options'][int(q['answer'])]}"
    if q["qtype"] == "tf":
        return "Doğru" if q["answer"] else "Yanlış"
    return f"{float(q['answer']):g}" + (f" {q['unit']}" if q.get("unit") else "")


# ---------------------------------------------------------------- quiz generation
def _first_sentence(s: str, limit: int = 150) -> str:
    s = re.split(r"(?<=[.!?])\s", s.strip())[0].rstrip(".")
    return s if len(s) <= limit else s[: limit - 1].rsplit(" ", 1)[0] + "…"


def _fmt(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def _numeric_templates(rng: random.Random):
    """(trigger, builder) -> builder returns (text, answer, unit, explanation, topic)."""

    def ohm():
        R = rng.choice([2, 4, 5, 8, 10, 12, 20, 25]); I = rng.choice([0.5, 1, 1.5, 2, 2.5, 3]); U = I * R
        return (f"Müqaviməti {_fmt(R)} Ω olan rezistora {_fmt(U)} V gərginlik verilib. Dövrədən keçən cərəyan şiddətini tapın.",
                I, "A", f"Om qanununa görə I = U / R = {_fmt(U)} / {_fmt(R)} = {_fmt(I)} A.", "Om qanunu")

    def power():
        U = rng.choice([12, 24, 110, 220]); I = rng.choice([0.5, 1, 2, 5]); P = U * I
        return (f"Gərginliyi {U} V, cərəyan şiddəti {_fmt(I)} A olan qurğunun gücünü tapın.",
                P, "Vt", f"P = U · I = {U} · {_fmt(I)} = {_fmt(P)} Vt.", "Elektrik gücü")

    def series():
        a, b = rng.sample([10, 20, 30, 40, 50, 60, 80, 100], 2)
        return (f"{a} Ω və {b} Ω müqavimətli iki rezistor ardıcıl birləşdirilib. Ekvivalent müqaviməti tapın.",
                a + b, "Ω", f"Ardıcıl birləşmədə R = R₁ + R₂ = {a} + {b} = {a + b} Ω.", "Ardıcıl birləşmə")

    def parallel():
        a, b = rng.choice([(6, 3), (12, 6), (20, 30), (10, 10), (40, 60), (12, 4)])
        r = a * b / (a + b)
        return (f"{a} Ω və {b} Ω müqavimətli iki rezistor paralel birləşdirilib. Ekvivalent müqaviməti tapın.",
                r, "Ω", f"R = R₁·R₂ / (R₁ + R₂) = {a}·{b} / ({a} + {b}) = {_fmt(r)} Ω.", "Paralel birləşmə")

    def kcl():
        i1, i2 = rng.randint(2, 6), rng.randint(1, 5); i3 = rng.randint(1, i1 + i2 - 1)
        return (f"Düyünə {i1} A və {i2} A cərəyanlar daxil olur, düyündən çıxan budaqlardan birində cərəyan {i3} A-dir. "
                "İkinci çıxan budaqdakı cərəyanı tapın.",
                i1 + i2 - i3, "A", f"Kirxhofun birinci qanununa görə {i1} + {i2} = {i3} + I₄, deməli I₄ = {i1 + i2 - i3} A.",
                "Kirxhofun birinci qanunu")

    def rc():
        R = rng.choice([1, 2, 5, 10, 20]); C = rng.choice([10, 47, 100, 220]); t = R * 1e3 * C * 1e-6
        return (f"R = {R} kΩ və C = {C} µF olan RC dövrəsinin zaman sabitini (τ) saniyə ilə tapın.",
                round(t, 4), "s", f"τ = R · C = {R}·10³ Ω · {C}·10⁻⁶ F = {_fmt(round(t, 4))} s.", "RC zaman sabiti")

    def py_loop():
        a, b = rng.randint(1, 5), rng.randint(7, 12)
        return (f"Aşağıdakı kod ekrana hansı ədədi çıxarar?\n\n```python\ns = 0\nfor i in range({a}, {b}):\n    s += i\nprint(s)\n```",
                sum(range(a, b)), "", f"range({a}, {b}) {a}-dən {b - 1}-ə qədər ədədləri verir; onların cəmi {sum(range(a, b))}-dir.",
                "for dövrü və range()")

    def py_list():
        lst = rng.sample(range(2, 20), 4); idx = rng.choice([0, 1, 2, 3, -1])
        return (f"Aşağıdakı kodun nəticəsi nədir?\n\n```python\na = {lst}\nprint(len(a) + a[{idx}])\n```",
                len(lst) + lst[idx], "", f"len(a) = 4, a[{idx}] = {lst[idx]}; nəticə 4 + {lst[idx]} = {4 + lst[idx]}.",
                "Siyahılar və indekslər")

    def py_if():
        x = rng.randint(5, 21); r = x // 2 if x % 2 == 0 else 3 * x + 1
        return (f"Aşağıdakı kod ekrana nə çıxarar?\n\n```python\nx = {x}\nif x % 2 == 0:\n    print(x // 2)\nelse:\n    print(3 * x + 1)\n```",
                r, "", f"{x} {'cüt' if x % 2 == 0 else 'tək'} ədəddir, ona görə nəticə {r}-dir.", "Şərt operatoru")

    def deriv():
        a, b, cc, x0 = rng.randint(1, 4), rng.randint(1, 5), rng.randint(1, 9), rng.randint(1, 3)
        v = 3 * a * x0 ** 2 + 2 * b * x0 - cc
        return (f"f(x) = {a}x³ + {b}x² − {cc}x funksiyasının x = {x0} nöqtəsində törəməsini tapın.",
                v, "", f"f′(x) = {3 * a}x² + {2 * b}x − {cc}; f′({x0}) = {v}.", "Törəmənin hesablanması")

    def limit():
        k = rng.randint(2, 7)
        return (f"lim (x→0) sin({k}x) / x limitini hesablayın.", k, "",
                f"sin({k}x)/x = {k} · sin({k}x)/({k}x) → {k} · 1 = {k}.", "Əlamətdar limitlər")

    def rms():
        um = rng.choice([141, 170, 283, 311, 424, 566])
        u = round(um / math.sqrt(2))
        return (f"Amplitudası {um} V olan sinusoidal gərginliyin effektiv qiymətini tapın (tam ədədə qədər).",
                u, "V", f"U = Uₘ / √2 = {um} / 1,414 ≈ {u} V.", "Effektiv qiymət")

    def reactance():
        f, L = 50, rng.choice([0.05, 0.1, 0.2, 0.3])
        x = round(2 * math.pi * f * L, 1)
        return (f"İnduktivliyi {_fmt(L)} H olan sarğacın 50 Hs tezlikdə induktiv müqavimətini tapın (onda bir dəqiqliklə).",
                x, "Ω", f"X_L = 2πf · L = 2 · 3,14 · 50 · {_fmt(L)} ≈ {_fmt(x)} Ω.", "Reaktiv müqavimətlər")

    def accel():
        v0, a, t = rng.choice([0, 2, 5]), rng.choice([1, 2, 3, 4]), rng.choice([3, 4, 5, 6])
        return (f"Başlanğıc sürəti {v0} m/s olan cisim {a} m/s² təcillə {t} s hərəkət edir. Son sürəti tapın.",
                v0 + a * t, "m/s", f"v = v₀ + a · t = {v0} + {a} · {t} = {v0 + a * t} m/s.", "Bərabərtəcilli hərəkət")

    def newton():
        m, a = rng.choice([2, 4, 5, 8, 10]), rng.choice([0.5, 1.5, 2, 3])
        return (f"Kütləsi {m} kq olan cismə {_fmt(m * a)} N əvəzləyici qüvvə təsir edir. Cismin təcilini tapın.",
                a, "m/s²", f"a = F / m = {_fmt(m * a)} / {m} = {_fmt(a)} m/s².", "Nyutonun ikinci qanunu")

    def friction():
        m, mu = rng.choice([4, 5, 8, 10, 20]), rng.choice([0.1, 0.2, 0.25, 0.3, 0.5])
        return (f"Kütləsi {m} kq olan qutu üfüqi səthdə sürüşür, sürtünmə əmsalı {_fmt(mu)}-dir. Sürtünmə qüvvəsini tapın (g = 10 m/s²).",
                round(mu * m * 10, 2), "N", f"F = μ · m · g = {_fmt(mu)} · {m} · 10 = {_fmt(round(mu * m * 10, 2))} N.", "Sürtünmə qüvvəsi")

    def integral():
        k, b = rng.choice([2, 4, 6]), rng.choice([1, 2, 3])
        return (f"∫₀^{b} {k}x dx müəyyən inteqralını hesablayın.", k * b * b / 2, "",
                f"İbtidai funksiya F(x) = {_fmt(k / 2)}x²; F({b}) − F(0) = {_fmt(k * b * b / 2)}.", "Nyuton–Leybnis düsturu")

    def scale():
        m, length = rng.choice([2, 5, 10, 20, 50]), rng.choice([12, 15, 24, 40, 60])
        return (f"1:{m} miqyasında çəkilmiş çertyojda xəttin uzunluğu {length} mm-dir. Həqiqi uzunluğu millimetrlə tapın.",
                length * m, "mm", f"Həqiqi ölçü = {length} × {m} = {length * m} mm.", "Miqyas")

    def py_dict():
        keys = rng.sample(["ad", "qrup", "bal", "kurs", "fakultə"], 3)
        extra = rng.choice([keys[0], "email"])
        n = 3 + (extra not in keys)
        return (f"Aşağıdakı kod ekrana hansı ədədi çıxarar?\n\n```python\nd = {{\"{keys[0]}\": 1, \"{keys[1]}\": 2, \"{keys[2]}\": 3}}\nd[\"{extra}\"] = 9\nprint(len(d))\n```",
                n, "", "Mövcud açara mənimsətmə qiyməti dəyişir, yeni açar isə yeni cüt əlavə edir.", "Lüğətlər")

    return [("om qanun", ohm), ("elektrik gucu", power), ("ardicil birlesme", series), ("paralel birlesme", parallel), ("kirxhof", kcl),
            ("zaman sabiti", rc), ("range(", py_loop), ("siyahi", py_list), ("elif", py_if), ("diferensiallama", deriv),
            ("elametdar limit", limit), ("effektiv qiymet", rms), ("reaktiv muqavimet", reactance),
            ("tecil", accel), ("nyutonun ikinci", newton), ("surtunme", friction), ("nyuton–leybnis", integral),
            ("miqyas", scale), ("luget", py_dict)]


def generate_questions(chunks: list[dict], course_glossary: list[tuple[str, str]], count: int = 6,
                       types=("mcq", "tf", "numeric"), seed: int | None = None) -> list[dict]:
    """chunks: [{id, heading, text}] from ONE material (or a course)."""
    rng = random.Random(seed)
    pool: dict[str, list] = {"mcq": [], "tf": [], "numeric": []}
    gl = []
    for ch in chunks:
        for term, d in glossary(ch["text"]):
            gl.append((term, d, ch))
    all_terms = list({t: d for t, d in course_glossary}.items()) or [(t, d) for t, d, _ in gl]
    for term, d, ch in gl:
        others = [t for t, _ in all_terms if fold(t) != fold(term)]
        other_defs = [od for t, od in all_terms if fold(t) != fold(term)]
        topic = re.sub(r"\s*\(\d+\)$", "", ch["heading"])
        if len(others) >= 3:
            opts = rng.sample(others, 3) + [term]
            rng.shuffle(opts)
            pool["mcq"].append({"qtype": "mcq", "text": f"Aşağıdakı tərif hansı anlayışa aiddir?\n\n«{_first_sentence(d, 220)}»",
                                "options": opts, "answer": opts.index(term), "bloom": "Xatırlama", "difficulty": "Asan",
                                "explanation": f"**{term}** — {d}", "topic": topic, "chunk_id": ch["id"]})
            dopts = [_first_sentence(x, 120) for x in rng.sample(other_defs, 3)] + [_first_sentence(d, 120)]
            correct = dopts[-1]
            rng.shuffle(dopts)
            pool["mcq"].append({"qtype": "mcq", "text": f"«{term}» anlayışının düzgün tərifi hansıdır?",
                                "options": dopts, "answer": dopts.index(correct), "bloom": "Anlama", "difficulty": "Orta",
                                "explanation": f"**{term}** — {d}", "topic": topic, "chunk_id": ch["id"]})
        if other_defs:
            truth = rng.random() < 0.5
            stmt_def = d if truth else rng.choice(other_defs)
            pool["tf"].append({"qtype": "tf", "text": f"Doğrudurmu: «{term} — {_first_sentence(stmt_def, 160)}».",
                               "options": [], "answer": truth, "bloom": "Anlama", "difficulty": "Asan",
                               "explanation": f"Düzgün tərif: **{term}** — {d}", "topic": topic, "chunk_id": ch["id"]})
    for trigger, build in _numeric_templates(rng):
        src = next((ch for ch in chunks if trigger in fold(ch["text"]) or trigger in fold(ch["heading"])), None)
        if not src:
            continue
        for _ in range(2):
            text, ans, unit, expl, topic = build()
            pool["numeric"].append({"qtype": "numeric", "text": text, "options": [], "answer": ans, "unit": unit,
                                    "bloom": "Tətbiq", "difficulty": "Orta", "explanation": expl, "topic": topic,
                                    "chunk_id": src["id"]})
    for k in pool:
        rng.shuffle(pool[k])
    out: list[dict] = []
    seen: set[str] = set()
    order = [t for t in ("numeric", "mcq", "tf") if t in types]
    while len(out) < count and any(pool[t] for t in order):
        for t in order:
            while pool[t]:
                cand = pool[t].pop()
                key = fold(cand["text"])[:80]
                if key in seen:
                    continue
                seen.add(key)
                out.append(cand)
                break
            if len(out) >= count:
                break
    return out


def similarity(a: str, b: str) -> float:
    sa, sb = set(terms(a)), set(terms(b))
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


_TR = {"ə": "a", "Ə": "A", "ş": "sh", "Ş": "Sh", "ç": "ch", "Ç": "Ch", "ğ": "gh", "Ğ": "Gh", "ı": "i", "İ": "I",
       "ö": "o", "Ö": "O", "ü": "u", "Ü": "U", "x": "kh", "X": "Kh", "c": "j", "C": "J", "q": "g", "Q": "G"}


def translit(name: str) -> str:
    """Azerbaijani -> English Latin (passport-style), e.g. 'Aysel Məmmədova' -> 'Aysel Mammadova'."""
    return "".join(_TR.get(ch, ch) for ch in name)
